/**
 * Read-only USB HID support for stock DJ DAO SS001 V1.23.
 *
 * The firmware contains these USB VID/PID personalities. Shared identities
 * (notably PS3 and KONAMI) are NOT proof of SS001 hardware: a user chooses the
 * device and we inspect only input reports. No control/feature reports are sent.
 */
export const ss001HidFilters: HIDDeviceFilter[] = [
  { vendorId: 0x054c, productId: 0x0268 },
  { vendorId: 0x1ccf, productId: 0x8048 },
  { vendorId: 0x034c, productId: 0x0368 },
  { vendorId: 0xfeed, productId: 0x0000 }
];

const ss001InputIds = new Set(['054c:0268', '1ccf:8048', '034c:0368', 'feed:0000']);

const BEEF_CONFIG_PAGE = 0xffeb;
const axisLabels: Record<number, string> = {
  0x30: 'X', 0x31: 'Y', 0x32: 'Z', 0x33: 'Rx',
  0x34: 'Ry', 0x35: 'Rz', 0x36: 'Slider', 0x37: 'Dial',
  0x38: 'Wheel', 0x39: 'Hat'
};

export interface Ss001InputField {
  key: string;
  label: string;
  value: number;
  type: 'button' | 'axis' | 'hat' | 'other';
}

export interface Ss001InputSnapshot {
  reportId: number;
  bytes: number[];
  fields: Ss001InputField[];
  timestamp: string;
}

function idKey(device: Pick<HIDDevice, 'vendorId' | 'productId'>): string {
  return `${device.vendorId.toString(16).padStart(4, '0')}:${device.productId.toString(16).padStart(4, '0')}`;
}

function hasInputReports(collections: HIDCollectionInfo[]): boolean {
  return collections.some(c =>
    (c.inputReports?.some(r => r.items?.length) ?? false) ||
    hasInputReports(c.children ?? [])
  );
}

function hasJoystickCollection(collections: HIDCollectionInfo[]): boolean {
  return collections.some(c =>
    (c.usagePage === 0x01 && (c.usage === 0x04 || c.usage === 0x05) && hasInputReports([c])) ||
    hasJoystickCollection(c.children ?? [])
  );
}

function hasBeefConfigCollection(collections: HIDCollectionInfo[]): boolean {
  return collections.some(c => c.usagePage === BEEF_CONFIG_PAGE || hasBeefConfigCollection(c.children ?? []));
}

export function isSs001InputCandidate(device: HIDDevice, activeMode?: number): boolean {
  if (activeMode === 0 || activeMode === 1) {
    const expected = activeMode === 0 ? 'feed:0000' : '1ccf:1018';
    const acceptedNames = activeMode === 0 ? ['Joystick', 'PS3Controller'] : ['Joystick'];
    if (idKey(device) !== expected || !acceptedNames.includes(device.productName)) return false;
  } else if (!ss001InputIds.has(idKey(device))) return false;
  if (hasBeefConfigCollection(device.collections)) return false;
  return hasJoystickCollection(device.collections);
}

export function ss001DeviceLabel(device: Pick<HIDDevice, 'vendorId' | 'productId' | 'productName'>): string {
  return `${device.productName || 'HID'} (VID ${device.vendorId.toString(16).padStart(4, '0').toUpperCase()} / PID ${device.productId.toString(16).padStart(4, '0').toUpperCase()})`;
}

function findReportItems(collections: HIDCollectionInfo[], reportId: number): HIDReportItem[] {
  const items: HIDReportItem[] = [];
  const seen = new Set<HIDReportInfo>();
  function visit(collection: HIDCollectionInfo): void {
    for (const report of collection.inputReports ?? []) {
      if ((report.reportId ?? 0) !== reportId || seen.has(report)) continue;
      seen.add(report);
      items.push(...(report.items ?? []));
    }
    for (const child of collection.children ?? []) visit(child);
  }
  for (const collection of collections) visit(collection);
  return items;
}

function readUnsignedBits(bytes: number[], start: number, count: number): number {
  let value = 0;
  for (let bit = 0; bit < count; bit++) {
    const offset = start + bit;
    if (offset >= bytes.length * 8) break;
    if (bytes[offset >> 3] & (1 << (offset & 7))) value += 2 ** bit;
  }
  return value;
}

function decodeUsage(rawUsage: number, item: HIDReportItem): { page: number; id: number } {
  // WebHID uses 32-bit HID usages; high word is Usage Page.
  const page = rawUsage > 0xffff ? Math.floor(rawUsage / 65536) : 0;
  const id = rawUsage & 0xffff;
  const fallbackUsage = item.usages?.find(u => u > 0xffff) ??
    (item.usageMinimum != null && item.usageMinimum > 0xffff ? item.usageMinimum : 0);
  return { page: page || Math.floor(fallbackUsage / 65536), id };
}

export function decodeSs001Input(
  collections: HIDCollectionInfo[],
  reportId: number,
  data: DataView,
  timestamp = new Date().toISOString()
): Ss001InputSnapshot {
  const bytes = Array.from(new Uint8Array(data.buffer, data.byteOffset, data.byteLength));
  const fields: Ss001InputField[] = [];
  let bitOffset = 0;
  for (const item of findReportItems(collections, reportId)) {
    const size = item.reportSize ?? 0;
    const count = item.reportCount ?? 0;
    if (size < 1 || size > 32 || count < 1 || count > 512) continue;
    for (let i = 0; i < count; i++) {
      const offset = bitOffset + size * i;
      if (item.isConstant || offset + size > bytes.length * 8) continue;
      const usage = item.usages?.[i] ?? (item.usageMinimum != null ? item.usageMinimum + i : item.usages?.[0]);
      if (usage == null) continue;
      const { page, id } = decodeUsage(usage, item);
      let value = readUnsignedBits(bytes, offset, size);
      if ((item.logicalMinimum ?? 0) < 0 && value >= 2 ** (size - 1)) value -= 2 ** size;
      let type: Ss001InputField['type'] = 'other';
      let label = `HID 0x${page.toString(16).toUpperCase()}:0x${id.toString(16).toUpperCase()}`;
      if (page === 0x09) {
        type = 'button';
        label = `Button ${id}`;
      } else if (page === 0x01 && axisLabels[id]) {
        type = id === 0x39 ? 'hat' : 'axis';
        label = axisLabels[id];
      } else if (page === 0x07) {
        label = `Key 0x${id.toString(16).toUpperCase()}`;
      }
      fields.push({ key: `${reportId}:${offset}:${page}:${id}`, label, value, type });
    }
    bitOffset += size * count;
  }
  return { reportId, bytes, fields, timestamp };
}
