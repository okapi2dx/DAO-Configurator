import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import ts from 'typescript';
const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'beef-usb-mode-'));
after(() => { for (const file of fs.readdirSync(dir)) fs.unlinkSync(path.join(dir, file)); fs.rmdirSync(dir); });
for (const name of ['feature-report', 'usb-mode']) {
  const source = fs.readFileSync(`src/lib/types/${name}.ts`, 'utf8');
  const code = ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ES2022 } }).outputText
    .replace("'./feature-report'", "'./feature-report.mjs'");
  fs.writeFileSync(path.join(dir, `${name}.mjs`), code);
}
const m = await import(pathToFileURL(path.join(dir, 'usb-mode.mjs')));
function status(current = 0, saved = 0) {
  const bytes = m.usbModeRequest(current); bytes[10] = saved; bytes[11] = 255;
  bytes[15] = bytes.slice(0, 15).reduce((a, b) => (a + b) & 255, 0);
  return new DataView(bytes.buffer);
}
function board(response = status()) {
  const writes = [];
  return { vendorId: 0x1ccf, productId: 0x8048, opened: false,
    collections: [{ usagePage: 0xffeb, usage: 2, featureReports: [{ reportId: 0, items: [{ reportSize: 8, reportCount: 16 }] }] }],
    async open() { this.opened = true; }, async receiveFeatureReport(id) { assert.equal(id, 0); return response; },
    async sendFeatureReport(id, data) { writes.push({ id, bytes: [...new Uint8Array(data)] }); }, writes };
}
test('recognize MI04 feature separately from normal config and native controller', () => {
  assert.ok(m.hasUsbModeFeature(board()));
  assert.ok(m.hasUsbModeFeature({...board(),vendorId:0xfeed,productId:3}));
  assert.equal(m.hasUsbModeFeature({ ...board(), vendorId: 0x1234 }), false);
  assert.equal(m.hasUsbModeFeature({ ...board(), collections: [{ usagePage: 0xffeb, usage: 1 }] }), false);
  assert.equal(m.hasUsbModeFeature({ ...board(), collections: [{ usagePage: 0xffeb, usage: 2 }] }), false);
});
test('parse both USB personalities and optional unnumbered report prefix', () => {
  for (const current of [0, 1]) for (const saved of [0, 1]) {
    assert.deepEqual(m.parseUsbMode(status(current, saved)), { current, saved, pending: 255, status: 0 });
    const padded = new Uint8Array(17); padded.set(new Uint8Array(status(current, saved).buffer), 1);
    assert.equal(m.parseUsbMode(new DataView(padded.buffer)).current, current);
  }
});
test('validate protocol before any write; reads do not save settings', async () => {
  const b = board(); await m.readUsbMode(b); assert.equal(b.writes.length, 0);
  await m.setUsbMode(b, 1); assert.deepEqual(b.writes[0], { id: 0, bytes: [...m.usbModeRequest(1)] });
  const bad = board(new DataView(new ArrayBuffer(16)));
  await assert.rejects(() => m.setUsbMode(bad, 1)); assert.equal(bad.writes.length, 0);
  const corrupt = status(); corrupt.setUint8(15, corrupt.getUint8(15) ^ 1); assert.throws(() => m.parseUsbMode(corrupt));
  assert.throws(() => m.usbModeRequest(2));
});

test('automatic discovery reuses the single connected board without writes or a picker', async () => {
  const b = board(); let grants = 0;
  Object.defineProperty(globalThis, 'navigator', { configurable: true, value: { hid: { getDevices: async () => [b] } } });
  globalThis.window = { beefNative: { authorizeUsbMode: async () => { grants++; } } };
  const found = await m.discoverUsbMode(true); assert.equal(found.device, b); assert.equal(grants, 0); assert.equal(b.writes.length, 0);
  navigator.hid.getDevices = async () => [b, board()];
  await assert.rejects(() => m.discoverUsbMode(), /複数/);
});
test('native mode permission is requested only when needed, then validated', async () => {
  const b = board(status(1, 1)); let granted = false;
  navigator.hid.getDevices = async () => granted ? [b] : [];
  window.beefNative.authorizeUsbMode = async () => { granted = true; return 1; };
  assert.equal((await m.discoverUsbMode(true)).info.current, 1); assert.equal(b.writes.length, 0);
});
test('reconnect waits through an absent/stale identity and verifies current and saved mode', async () => {
  const next = board(status(1, 1)); let reads = 0;
  navigator.hid.getDevices = async () => ++reads < 2 ? [] : [next];
  const found = await m.waitForUsbMode(1, undefined, 1500); assert.equal(found.device, next);
  const wrongSaved = board(status(1, 0)); navigator.hid.getDevices = async () => [wrongSaved];
  await assert.rejects(() => m.waitForUsbMode(1, undefined, 1), /再接続/);
  const abort = new AbortController(); abort.abort();
  await assert.rejects(() => m.waitForUsbMode(1, abort.signal, 100), /再接続/);
  assert.equal(next.writes.length, 0);
});
