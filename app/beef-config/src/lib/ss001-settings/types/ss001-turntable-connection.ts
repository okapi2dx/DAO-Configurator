import { decodeSs001TurntableSettings, encodeSs001TurntableSettings, type Ss001TurntableSettings } from './ss001-turntable-settings';
export const ss001TurntableFilter: HIDDeviceFilter = {vendorId: 0x1ccf, productId: 0x8048, usagePage: 0xff00, usage: 1};
const pendingWrites = new WeakSet<HIDDevice>();
const pendingReads = new WeakSet<HIDDevice>();
const pendingConnections = new WeakSet<HIDDevice>();
const unverifiedWrites = new WeakSet<HIDDevice>();
/** Read-only local status. A GET/reopen never clears this session's latch. */
export function hasUnverifiedSs001TurntableWrite(d: HIDDevice): boolean {
  return unverifiedWrites.has(d);
}
/** Identity alone never enables writes. Require full-schema 64-bit Feature. */
export function isSs001TurntableDevice(d: HIDDevice): boolean {
  if (d.vendorId !== 0x1ccf || d.productId !== 0x8048) return false;
  // Read the descriptor root once, so validation and traversal use one value.
  const collections = d.collections;
  if (!Array.isArray(collections) || collections.length > 256) return false;
  const pending = [...collections];
  const visited = new Set<HIDCollectionInfo>();
  let totalReports = 0;
  let matched: {collection: HIDCollectionInfo; report: HIDReportInfo} | null = null;
  while (pending.length) {
    const collection = pending.pop()!;
    if (!collection || typeof collection !== 'object') return false;
    if (visited.has(collection) || visited.size >= 256) return false;
    visited.add(collection);
    const reports = collection.featureReports ?? [];
    if (!Array.isArray(reports) || reports.length > 256 - totalReports) return false;
    totalReports += reports.length;
    for (const report of reports) {
      if (!report || typeof report !== 'object') return false;
      if (report.reportId !== 1) continue;
      if (matched) return false;
      matched = {collection, report};
    }
    const children = collection.children ?? [];
    if (!Array.isArray(children) || children.length > 256 - visited.size - pending.length) return false;
    for (const child of children) pending.push(child);
  }
  if (!matched) return false;
  const {collection, report} = matched;
  const items = report.items ?? [];
  if (collection.usagePage !== 0xff00 || collection.usage !== 1
      || !Array.isArray(items) || items.length === 0 || items.length > 64) return false;
  let bits = 0;
  for (const item of items) {
    if (!item || typeof item !== 'object') return false;
    // Snapshot each dimension once; mutable getters must not change the verdict.
    const size = item.reportSize;
    const count = item.reportCount;
    if (typeof size !== 'number' || typeof count !== 'number'
        || !Number.isSafeInteger(size) || !Number.isSafeInteger(count)
        || size !== 8 || count < 1 || count > 8) return false;
    bits += size * count;
    if (bits > 64) return false;
  }
  return bits === 64;
}
function requireDevice(d: HIDDevice): void {
  if (!d.opened || !isSs001TurntableDevice(d)) throw new Error('全ターンテーブル設定対応のSS001専用ファームへ接続してください。');
}
async function readUnchecked(d: HIDDevice): Promise<Ss001TurntableSettings> {
  requireDevice(d);
  const report = await d.receiveFeatureReport(1);
  requireDevice(d);
  return decodeSs001TurntableSettings(report);
}
function matchesEncodedSettings(encoded: Uint8Array, settings: Ss001TurntableSettings): boolean {
  return encoded[0] === 0x74 && encoded[1] === 1
    && encoded[2] === (Number(settings.reverse) | (Number(settings.digital) << 1))
    && encoded[3] === settings.deadzoneCounts
    && encoded[4] === settings.holdMs
    && encoded[5] === settings.delayMs
    && encoded[6] === (settings.gainMilli & 255)
    && encoded[7] === (settings.gainMilli >> 8);
}
/** Prevent unrelated UI reads from observing a save in progress. */
export async function readSs001TurntableSettings(d: HIDDevice): Promise<Ss001TurntableSettings> {
  if (pendingConnections.has(d)) throw new Error('ターンテーブル設定の接続処理中です。');
  if (pendingWrites.has(d)) throw new Error('ターンテーブル設定の書込み処理中です。');
  if (pendingReads.has(d)) throw new Error('ターンテーブル設定の読取り処理中です。');
  pendingReads.add(d);
  try {
    const loaded = await readUnchecked(d);
    // A valid live snapshot proves neither storage quiescence nor write permission.
    // Keep an uncertain SET latched for this HIDDevice session.
    return loaded;
  }
  finally { pendingReads.delete(d); }
}
/** Prepare a replacement connection before releasing the previous session. */
export async function connectSs001TurntableDevice(selected: HIDDevice, previous: HIDDevice | null): Promise<Ss001TurntableSettings> {
  if (pendingConnections.has(selected) || (previous && pendingConnections.has(previous))) throw new Error('ターンテーブル設定の接続処理中です。');
  if (pendingWrites.has(selected)) throw new Error('ターンテーブル設定の書込み処理中です。');
  if (pendingReads.has(selected)) throw new Error('ターンテーブル設定の読取り処理中です。');
  if (previous && pendingWrites.has(previous)) throw new Error('ターンテーブル設定の書込み処理中です。');
  if (previous && previous !== selected && pendingReads.has(previous)) throw new Error('ターンテーブル設定の読取り処理中です。');
  pendingConnections.add(selected);
  if (previous && previous !== selected) pendingConnections.add(previous);
  try {
  const openedHere = !selected.opened;
  const previousWasOpen = previous !== null && previous !== selected && previous.opened;
  try {
    // Descriptor rejection must pass through rollback too: a previously opened
    // replacement should not remain open alongside the retained old session.
    if (!isSs001TurntableDevice(selected)) throw new Error('SS001専用ファームの設定機能が見つかりません。');
    if (openedHere) await selected.open();
    const settings = await readUnchecked(selected);
    if (previous && pendingWrites.has(previous)) throw new Error('ターンテーブル設定の書込み処理中です。');
    if (previous && previous !== selected && pendingReads.has(previous)) throw new Error('ターンテーブル設定の読取り処理中です。');
    if (previous && previous !== selected && previous.opened) {
      await previous.close();
      if (previous.opened) throw new Error('旧HID接続が終了していません。');
    }
    // The candidate can disconnect while the old HID close is pending.
    requireDevice(selected);
    // Closing the previous session can take time. Revalidate the six fields
    // after handoff so the UI never uses a stale pre-handoff snapshot.
    const verified = previous && previous !== selected ? await readUnchecked(selected) : settings;
    // Reopening a HID handle and GET can confirm current fields, but cannot
    // prove that an interrupted save stopped or that firmware released its lock.
    // The same HIDDevice retains its uncertain-write latch through a handoff.
    return verified;
  } catch (error) {
    const recoveryErrors: unknown[] = [error];
    // Release the candidate before reopening the old HID: both handles must
    // never be open during rollback after a failed handoff.
    // Even a candidate already open before selection must be released if the
    // previous session was closed: otherwise rollback reopens two HID handles.
    const needsOldReopen = previousWasOpen && previous && !previous.opened;
    // A preopened replacement must also be released if handoff fails while
    // the old session remains open (e.g. its close() rejects).
    // An already-open candidate selected without a prior session is also
    // unowned by the UI until the handoff succeeds; release it on failure.
    if ((openedHere || needsOldReopen || previous !== selected) && selected.opened) {
      try { await selected.close(); }
      catch (closeError) {
        recoveryErrors.push(closeError);
        throw new AggregateError(recoveryErrors, '候補HID接続の終了に失敗しました。');
      }
      if (selected.opened) {
        throw new AggregateError(recoveryErrors, '候補HID接続が終了していません。');
      }
    }
    if (previousWasOpen && previous && !previous.opened) {
      try {
        await previous.open();
        if (!previous.opened) throw new Error('旧HID接続が復旧していません。');
      } catch (reopenError) { recoveryErrors.push(reopenError); }
    }
    if (recoveryErrors.length > 1) throw new AggregateError(recoveryErrors, '旧HID接続の復旧に失敗しました。');
    throw error;
  }
  } finally {
    pendingConnections.delete(selected);
    if (previous && previous !== selected) pendingConnections.delete(previous);
  }
}
/** Explicit save only. Readback verifies live settings, not physical power-loss safety. */
export async function writeSs001TurntableSettings(d: HIDDevice, s: Ss001TurntableSettings, expected?: Ss001TurntableSettings): Promise<'unchanged' | 'written'> {
  if (pendingConnections.has(d)) throw new Error('ターンテーブル設定の接続処理中です。');
  if (pendingWrites.has(d)) throw new Error('ターンテーブル設定の書込み処理中です。');
  if (pendingReads.has(d)) throw new Error('ターンテーブル設定の読取り処理中です。');
  if (unverifiedWrites.has(d)) throw new Error('前回の保存結果は未確認です。設定の読取りはできますが、この接続では再保存できません。');
  pendingWrites.add(d);
  try {
    requireDevice(d);
    // Input validation can invoke user-provided property accessors. Lock first
    // so nested reads/saves/connections cannot interleave with this save.
    const payload = encodeSs001TurntableSettings(s);
    const baseline = expected ? encodeSs001TurntableSettings(expected) : null;
    // A descriptor alone cannot establish the application's report schema.
    // Fail closed before SET unless a valid full-settings GET succeeds.
    const current = await readUnchecked(d);
    if (baseline && !matchesEncodedSettings(baseline, current)) {
      throw new Error('読み込み後に本体設定が変更されました。設定を再読み込みしてから保存してください。');
    }
    // Compare against the validated live GET even when no baseline was supplied.
    // An unchanged setting must not consume a possible EEPROM write cycle.
    if (matchesEncodedSettings(payload, current)) return 'unchanged';
    requireDevice(d);
    try {
      await d.sendFeatureReport(1, payload);
    } catch (cause) {
      // A rejected host transfer does not prove the device ignored the SET.
      // Do not encourage automatic retries that could repeat an EEPROM write.
      unverifiedWrites.add(d);
      throw new Error('設定送信が失敗しました。保存結果は不明です。設定を読み取って確認できますが、この接続では再保存できません。', {cause});
    }
    let actual: Ss001TurntableSettings;
    try {
      actual = await readUnchecked(d);
    } catch (cause) {
      // SET completed, but the readback failed: the device may have changed.
      // Never report success or imply that another write is safe to retry.
      unverifiedWrites.add(d);
      throw new Error('設定送信後の読戻しに失敗しました。保存結果は不明です。設定を読み取って確認できますが、この接続では再保存できません。', {cause});
    }
    if (!matchesEncodedSettings(payload, actual)) {
      // The device returned a valid snapshot, but it differs from the SET.
      // A second SET could unnecessarily consume a nonvolatile write cycle.
      unverifiedWrites.add(d);
      throw new Error('ターンテーブル設定の読戻しが一致しません。現在値は要求値と異なります。設定を再読み込みして確認してください。この接続では再保存できません。');
    }
    return 'written';
  } finally { pendingWrites.delete(d); }
}
