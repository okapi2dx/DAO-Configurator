/** Experimental SS001 native setting codec, not Beef's 138/139-byte schema.
 * Field names retain the recovered RAM names until their full behavior is proven.
 * No device access or writes; stock SS001 has no matching Feature descriptor. */
export type Ss001NativeSettings = {
  iram86: number;
  iram5e: number;
  iram85: number;
  flags: number;
  iram97: number;
};

const fields = ['iram86', 'iram5e', 'iram85', 'flags', 'iram97'] as const;
const maxima = [2, 1, 3, 7, 1] as const;

function validate(settings: Ss001NativeSettings): void {
  for (let i = 0; i < fields.length; i++) {
    const value = settings[fields[i]];
    if (!Number.isInteger(value) || value < 0 || value > maxima[i]) {
      throw new Error(`Invalid SS001 native setting: ${fields[i]}`);
    }
  }
}

/** Six payload bytes, excluding report ID, as expected by WebHID sendFeatureReport.
 * The corresponding USB DATA stage includes its numbered report ID before these. */
export function encodeSs001NativeSettings(settings: Ss001NativeSettings): Uint8Array {
  validate(settings);
  return new Uint8Array([0x65, ...fields.map(field => settings[field])]);
}

/** Accept only the exact six-byte payload or seven-byte numbered USB representation.
 * Preserve byteOffset and reject invalid raw values instead of normalizing them. */
export function decodeSs001NativeSettings(data: DataView, reportId = 1): Ss001NativeSettings {
  if (!Number.isInteger(reportId) || reportId < 1 || reportId > 255) {
    throw new Error('Invalid SS001 report ID');
  }
  const start = data.byteLength === 7 ? 1 : 0;
  if ((data.byteLength !== 6 && data.byteLength !== 7) ||
      (start && data.getUint8(0) !== reportId) || data.getUint8(start) !== 0x65) {
    throw new Error('Invalid SS001 native setting report');
  }
  const settings: Ss001NativeSettings = {
    iram86: data.getUint8(start + 1), iram5e: data.getUint8(start + 2),
    iram85: data.getUint8(start + 3), flags: data.getUint8(start + 4),
    iram97: data.getUint8(start + 5)
  };
  validate(settings);
  return settings;
}
