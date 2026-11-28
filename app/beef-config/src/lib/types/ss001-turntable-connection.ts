import { decodeSs001TurntableSettings, encodeSs001TurntableSettings, type Ss001TurntableSettings } from '../ss001-settings/types/ss001-turntable-settings';
export const ss001TurntableFilter: HIDDeviceFilter = {vendorId: 0x1ccf, productId: 0x8048, usagePage: 0xff00, usage: 1};
const pendingWrites = new WeakSet<HIDDevice>();
/** Identity alone never enables writes. Require full-schema 64-bit Feature. */
export function isSs001TurntableDevice(d: HIDDevice): boolean {
  return d.vendorId === 0x1ccf && d.productId === 0x8048 && d.collections.some(c => c.usagePage === 0xff00 && c.usage === 1 && (c.featureReports ?? []).some(r => r.reportId === 1 && (r.items?.length ?? 0) > 0 && (r.items ?? []).reduce((n, item) => n + (item.reportSize ?? 0) * (item.reportCount ?? 0), 0) === 64));
}
function requireDevice(d: HIDDevice): void {
  if (!d.opened || !isSs001TurntableDevice(d)) throw new Error('全ターンテーブル設定対応のSS001専用ファームへ接続してください。');
}
export async function readSs001TurntableSettings(d: HIDDevice): Promise<Ss001TurntableSettings> {
  requireDevice(d);
  const report = await d.receiveFeatureReport(1);
  requireDevice(d);
  return decodeSs001TurntableSettings(report);
}
/** Explicit save only. Readback verifies live settings, not physical power-loss safety. */
export async function writeSs001TurntableSettings(d: HIDDevice, s: Ss001TurntableSettings): Promise<void> {
  requireDevice(d);const payload = encodeSs001TurntableSettings(s);
  if (pendingWrites.has(d)) throw new Error('ターンテーブル設定の書込み処理中です。');
  pendingWrites.add(d);
  try {
    await d.sendFeatureReport(1, new Uint8Array(payload));
    const actual = encodeSs001TurntableSettings(await readSs001TurntableSettings(d));
    if (payload.some((v, i) => v !== actual[i])) throw new Error('ターンテーブル設定の読戻しが一致しません。');
  } finally { pendingWrites.delete(d); }
}
