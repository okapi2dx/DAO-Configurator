import type { Ss001TurntableSettings } from './types/ss001-turntable-settings';
import { decodeSs001TurntableSettings, encodeSs001TurntableSettings } from './types/ss001-turntable-settings';

/** Validate user-entered preview fields before evaluating a Svelte derived value. */
export function validGamepadPreviewFields(x: number, fixedLow: number, fixedHigh: number, ttButtons: number): boolean {
  return [x, fixedLow, fixedHigh].every(value => Number.isInteger(value) && value >= 0 && value <= 255) &&
    Number.isInteger(ttButtons) && [0, 0x10, 0x20].includes(ttButtons);
}

/** Mirrors tt_gamepad_report.h; PC-only model, never sent to USB. */
export function offlineGamepadReport(x: number, y: number, fixedLow: number, fixedHigh: number, ttButtons: number): Uint8Array {
  for (const value of [x, y, fixedLow, fixedHigh, ttButtons]) {
    if (!Number.isInteger(value) || value < 0 || value > 255) throw new Error('Gamepad report fields must be bytes');
  }
  if ((ttButtons & ~0x30) !== 0) throw new Error('TT buttons contain unsupported bits');
  return Uint8Array.of(x, y, fixedLow, (fixedHigh & 0xcf) | (ttButtons & 0x30), 0);
}

/** Preview uses the last read-back settings, never unsaved form edits. */
export function offlineGamepadPreview(settings: Ss001TurntableSettings, x: number, fixedLow: number, fixedHigh: number, ttButtons: number): Uint8Array {
  // Reject malformed read-back snapshots before deciding the output mode.
  const encoded = encodeSs001TurntableSettings(settings);
  const snapshot = decodeSs001TurntableSettings(new DataView(encoded.buffer, encoded.byteOffset, encoded.byteLength));
  // Digital mode masks the analog axis, so check its source before masking it.
  if (!Number.isInteger(x) || x < 0 || x > 255) throw new Error('Invalid TT preview axis');
  if (!Number.isInteger(ttButtons) || ![0, 0x10, 0x20].includes(ttButtons)) throw new Error('Invalid TT preview buttons');
  return offlineGamepadReport(snapshot.digital ? 127 : x, 255, fixedLow, fixedHigh, snapshot.digital ? ttButtons : 0);
}
