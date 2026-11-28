import assert from 'node:assert/strict';
import { test } from 'node:test';
import { decodeSs001Input, isSs001InputCandidate, ss001HidFilters } from './src/lib/types/ss001-hid.ts';

const collections = [{
  usagePage: 0x01, usage: 0x04,
  inputReports: [{
    reportId: 1,
    items: [
      { reportSize: 8, reportCount: 1, isConstant: true },
      { reportSize: 1, reportCount: 3, usages: [0x90001, 0x90002, 0x90003] },
      { reportSize: 5, reportCount: 1, isConstant: true },
      { reportSize: 8, reportCount: 2, usages: [0x10030, 0x10031], logicalMinimum: 0, logicalMaximum: 255 }
    ]
  }]
}];

test('stock SS001 USB identity must also have a real input collection', () => {
  const candidate = { vendorId: 0x034c, productId: 0x0368, productName: 'Joystick', collections };
  assert.equal(isSs001InputCandidate(candidate), true);
  assert.equal(isSs001InputCandidate({ ...candidate, collections: [] }), false);
  assert.equal(isSs001InputCandidate({ ...candidate, productName: 'Other device' }), true);
  assert.equal(isSs001InputCandidate({ ...candidate, productName: '' }), true);
  assert.equal(isSs001InputCandidate({ ...candidate, vendorId: 0xfeed }), false);
  assert.equal(isSs001InputCandidate({
    ...candidate,
    collections: [...collections, { usagePage: 0xffeb, usage: 1 }]
  }), false);
  assert.equal(isSs001InputCandidate({
    ...candidate, collections: [{ usagePage: 0x01, usage: 0x02, inputReports: collections[0].inputReports }]
  }), false);
});

test('REV966A mode 0 input requires the verified identity and OEM joystick name', () => {
  const candidate = { vendorId: 0xfeed, productId: 0, productName: 'Joystick', collections };
  assert.equal(isSs001InputCandidate(candidate, 0), true);
  assert.equal(isSs001InputCandidate(candidate, 1), false);
  assert.equal(isSs001InputCandidate(candidate), true);
  assert.equal(isSs001InputCandidate({ ...candidate, productName: 'BEEF BOARD' }, 0), false);
  assert.equal(isSs001InputCandidate({ ...candidate, vendorId: 0x1ccf, productId: 0x1018 }, 1), true);
});

test('REV966A PS3Controller input is selectable and requires a joystick collection', () => {
  const candidate = { vendorId: 0xfeed, productId: 0, productName: 'PS3Controller', collections };
  assert.ok(ss001HidFilters.some(filter => filter.vendorId === 0xfeed && filter.productId === 0));
  assert.equal(isSs001InputCandidate(candidate), true);
  assert.equal(isSs001InputCandidate(candidate, 0), true);
  assert.equal(isSs001InputCandidate(candidate, 1), false);
  assert.equal(isSs001InputCandidate({ ...candidate, productName: 'Unknown Controller' }, 0), false);
  assert.equal(isSs001InputCandidate({ ...candidate, collections: [] }), false);
  assert.equal(isSs001InputCandidate({
    ...candidate,
    collections: [...collections, { usagePage: 0xffeb, usage: 1 }]
  }), false);
});

test('HID bitfields decode buttons and X/Y axes with correct offsets and report ID', () => {
  const view = new DataView(new Uint8Array([0xff, 0x05, 0x7f, 0xff]).buffer);
  const report = decodeSs001Input(collections, 1, view, '2026-11-04T00:00:00Z');
  assert.deepEqual(report.bytes, [255, 5, 127, 255]);
  assert.deepEqual(report.fields.map(field => [field.label, field.type, field.value]), [
    ['Button 1', 'button', 1],
    ['Button 2', 'button', 0],
    ['Button 3', 'button', 1],
    ['X', 'axis', 127],
    ['Y', 'axis', 255]
  ]);
  assert.equal(decodeSs001Input(collections, 2, view).fields.length, 0);
});

test('signed axes, pad bytes and DataView offsets are handled', () => {
  const input = [{ inputReports: [{ reportId: 0, items: [
    { reportSize: 8, reportCount: 1, usages: [0x10030], logicalMinimum: -127 },
    { reportSize: 8, reportCount: 1, usages: [0x10031], logicalMinimum: -127 }
  ] }] }];
  const view = new DataView(Uint8Array.from([42, 0xff, 0x80, 99]).buffer, 1, 2);
  const report = decodeSs001Input(input, 0, view);
  assert.deepEqual(report.fields.map(f => f.value), [-1, -128]);
  assert.deepEqual(report.bytes, [255, 128]);
});
