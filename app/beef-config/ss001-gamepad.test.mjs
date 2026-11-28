import assert from 'node:assert/strict';
import { test } from 'node:test';
import { isSs001GamepadId, snapshotSs001Gamepad, ss001GamepadSignature } from './src/lib/types/ss001-gamepad.ts';

test('recognizes stock SS001 gamepad IDs without relying on product names', () => {
  assert.equal(isSs001GamepadId('USB Gamepad (Vendor: 1ccf Product: 8048)'), true);
  assert.equal(isSs001GamepadId('VID_1CCF&PID_8048'), true);
  assert.equal(isSs001GamepadId('USB Gamepad (Vendor: 1ccf Product: 1018)'), false);
  assert.equal(isSs001GamepadId('USB Gamepad (Vendor: 054c Product: 0268)'), false);
  assert.equal(isSs001GamepadId('Gamepad 0'), false);
});

test('verified active REV9669 mode selects the OEM joystick with the matching identity', () => {
  assert.equal(isSs001GamepadId('Joystick (Vendor: feed Product: 0000)', 0), true);
  assert.equal(isSs001GamepadId('Joystick (Vendor: 1ccf Product: 1018)', 1), true);
  assert.equal(isSs001GamepadId('PS3Controller (Vendor: 1ccf Product: 1018)', 1), true);
  assert.equal(isSs001GamepadId('PS3Controller (Vendor: 1ccf Product: 1018)', 0), false);
  assert.equal(isSs001GamepadId('PS3Controller (Vendor: 054c Product: 0268)', 1), false);
  assert.equal(isSs001GamepadId('Joystick (Vendor: 1ccf Product: 1018)', 0), false);
  assert.equal(isSs001GamepadId('BEEF BOARD (Vendor: feed Product: 0000)', 0), false);
  assert.equal(isSs001GamepadId('Joystick (Vendor: feed Product: 0000)'), false);
});

test('captures processed gamepad buttons and axes without HID output', () => {
  const pad = { index: 0, id: 'SS001', mapping: 'standard', buttons: [{ value: 1 }, { value: 0.333333 }], axes: [-0.5, 0.000012] };
  const snapshot = snapshotSs001Gamepad(pad);
  assert.deepEqual(snapshot.buttons, [1, 0.3333]);
  assert.deepEqual(snapshot.axes, [-0.5, 0]);
  assert.equal(ss001GamepadSignature(snapshot), '0:1,0.3333:-0.5,0');
});
