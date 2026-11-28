import { encodeSs001TurntableSettings, decodeSs001TurntableSettings, type Ss001TurntableSettings } from './types/ss001-turntable-settings';
const format = 'SS001-turntable-profile';
export const maxProfileBytes = 4096;
function snapshot(settings: Ss001TurntableSettings): Ss001TurntableSettings {
  const bytes = encodeSs001TurntableSettings(settings);
  return decodeSs001TurntableSettings(new DataView(bytes.buffer));
}
export function exportSettingsProfile(settings: Ss001TurntableSettings): string {
  return JSON.stringify({format, version: 1, settings: snapshot(settings)}, null, 2) + '\n';
}
export function importSettingsProfile(text: string): Ss001TurntableSettings {
  if (new TextEncoder().encode(text).length > maxProfileBytes) throw new Error('設定ファイルは4KB以下にしてください。');
  const profile = JSON.parse(text);
  if (!profile || Array.isArray(profile) || profile.format !== format || profile.version !== 1
      || Object.keys(profile).sort().join(',') !== 'format,settings,version')
    throw new Error('対応するSS001設定ファイルではありません。');
  const fields = profile.settings;
  if (!fields || typeof fields !== 'object' || Array.isArray(fields)
      || Object.keys(fields).sort().join(',') !== 'deadzoneCounts,delayMs,digital,gainMilli,holdMs,reverse')
    throw new Error('設定ファイルには全6項目が必要です。');
  return snapshot(fields);
}
