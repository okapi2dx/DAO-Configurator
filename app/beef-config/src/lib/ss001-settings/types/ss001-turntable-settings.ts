/** Full six-setting TT schema, distinct from the native 48-bit profile. */
export type Ss001TurntableSettings = {
  reverse: boolean;
  digital: boolean;
  deadzoneCounts: number;
  holdMs: number;
  delayMs: number;
  gainMilli: number;
};
export function normalizeSs001TurntableSettings(s: Ss001TurntableSettings): Ss001TurntableSettings {
  // Snapshot once so validation and report encoding use identical values.
  const snapshot: Ss001TurntableSettings = {
    reverse: s.reverse,
    digital: s.digital,
    deadzoneCounts: s.deadzoneCounts,
    holdMs: s.holdMs,
    delayMs: s.delayMs,
    gainMilli: s.gainMilli
  };
  if (typeof snapshot.reverse !== 'boolean' || typeof snapshot.digital !== 'boolean') throw new Error('入力モードを正しく指定してください。');
  for (const [label, value, max] of [
    ['デッドゾーン', snapshot.deadzoneCounts, 50],
    ['保持時間', snapshot.holdMs, 255],
    ['入力ディレイ', snapshot.delayMs, 255],
    ['感度', snapshot.gainMilli, 2000]
  ] as const) {
    if (!Number.isInteger(value) || value < 0 || value > max)
      throw new Error(`${label}は0〜${max}の整数で指定してください。`);
  }
  return snapshot;
}
export function encodeSs001TurntableSettings(s: Ss001TurntableSettings): Uint8Array<ArrayBuffer> {
  const snapshot = normalizeSs001TurntableSettings(s);
  const report = new Uint8Array(new ArrayBuffer(8));
  report[0] = 0x74;
  report[1] = 1;
  report[2] = Number(snapshot.reverse) | (Number(snapshot.digital) << 1);
  report[3] = snapshot.deadzoneCounts;
  report[4] = snapshot.holdMs;
  report[5] = snapshot.delayMs;
  report[6] = snapshot.gainMilli & 255;
  report[7] = snapshot.gainMilli >> 8;
  return report;
}
export function decodeSs001TurntableSettings(data: DataView): Ss001TurntableSettings {
  const offset = data.byteLength === 9 ? 1 : 0;
  if ((data.byteLength !== 8 && data.byteLength !== 9) || (offset && data.getUint8(0) !== 1) || data.getUint8(offset) !== 0x74 || data.getUint8(offset + 1) !== 1) throw new Error('Invalid full turntable report');
  const flags = data.getUint8(offset + 2);
  if (flags & 0xfc) throw new Error('Invalid turntable flags');
  const result = {reverse: !!(flags & 1), digital: !!(flags & 2), deadzoneCounts: data.getUint8(offset + 3), holdMs: data.getUint8(offset + 4), delayMs: data.getUint8(offset + 5), gainMilli: data.getUint16(offset + 6, true)};
  return normalizeSs001TurntableSettings(result);
}
