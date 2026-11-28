import { featureReportPayload } from './feature-report';

const MAGIC = [66, 69, 69, 70, 85, 83, 66, 49]; // BEEFUSB1
export type UsbMode = 0 | 1;
export type UsbModeStatus = { current: UsbMode; saved: UsbMode; pending: number; status: number };
const checksum = (bytes: Uint8Array) => bytes.slice(0, 15).reduce((n, v) => (n + v) & 255, 0);
export const usbModeFilters: HIDDeviceFilter[] = [
  { vendorId: 0xfeed, productId: 3, usagePage: 0xffeb, usage: 2 },
  { vendorId: 0xfeed, productId: 0, usagePage: 0xffeb, usage: 2 },
  { vendorId: 0x1ccf, productId: 0x1018, usagePage: 0xffeb, usage: 2 },
  { vendorId: 0x1ccf, productId: 0x8048, usagePage: 0xffeb, usage: 2 }
];

export function hasUsbModeFeature(device: HIDDevice): boolean {
  return usbModeFilters.some(f => device.vendorId === f.vendorId && device.productId === f.productId) &&
    device.collections.some(c => c.usagePage === 0xffeb && c.usage === 2 &&
      c.featureReports?.some(r => r.reportId === 0 && (r.items ?? []).reduce((n, i) => n + (i.reportSize ?? 0) * (i.reportCount ?? 0), 0) === 128));
}
export function parseUsbMode(data: DataView): UsbModeStatus {
  const payload = featureReportPayload(data, 0, [16]);
  const b = new Uint8Array(payload.buffer, payload.byteOffset, payload.byteLength);
  if (b.length !== 16 || !MAGIC.every((v, i) => b[i] === v) || b[8] !== 1 ||
      b[9] > 1 || b[10] > 1 || ![0, 1, 255].includes(b[11]) || b[12] > 2 ||
      b[13] || b[14] || b[15] !== checksum(b)) throw new Error('USBモード切替に対応したBeefboardではありません。AT90はP23以降、RP2354BはDXOLLER R1以降の互換ファームが必要です。');
  return { current: b[9] as UsbMode, saved: b[10] as UsbMode, pending: b[11], status: b[12] };
}
export function usbModeRequest(mode: UsbMode): Uint8Array {
  if (mode !== 0 && mode !== 1) throw new Error('Invalid USB mode');
  const b = new Uint8Array(16); b.set(MAGIC); b[8] = 1; b[9] = mode; b[15] = checksum(b); return b;
}
async function timed<T>(p: Promise<T>): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  try { return await Promise.race([p, new Promise<never>((_, reject) => { timer = setTimeout(() => reject(new Error('基板の応答がありません。再接続してください。')), 2500); })]); }
  finally { clearTimeout(timer); }
}
export async function readUsbMode(device: HIDDevice): Promise<UsbModeStatus> {
  if (!hasUsbModeFeature(device)) throw new Error('この基板のファームはUSBモード切替に未対応です。AT90はP23以降、RP2354BはDXOLLER R1以降が必要です。');
  if (!device.opened) await timed(device.open());
  return parseUsbMode(await timed(device.receiveFeatureReport(0)));
}
export async function setUsbMode(device: HIDDevice, mode: UsbMode): Promise<void> {
  const state = await readUsbMode(device); // Verify our magic before sending any write.
  if (state.status === 1) throw new Error('切替処理中です。再接続を待ってください。');
  if (state.current === mode && state.saved === mode && state.status === 0) return;
  await timed(device.sendFeatureReport(0, new Uint8Array(usbModeRequest(mode)).buffer));
}

export type UsbModeConnection = { device: HIDDevice; info: UsbModeStatus };
export async function discoverUsbMode(allowPermission = false): Promise<UsbModeConnection | null> {
  let devices = (await navigator.hid.getDevices()).filter(hasUsbModeFeature);
  if (!devices.length && allowPermission) {
    if (window.beefNative?.authorizeUsbMode) await window.beefNative.authorizeUsbMode();
    else await navigator.hid.requestDevice({ filters: usbModeFilters });
    devices = (await navigator.hid.getDevices()).filter(hasUsbModeFeature);
  }
  if (devices.length > 1) throw new Error('Beefboardが複数検出されました。1台だけ接続してください。');
  if (!devices.length) return null;
  return { device: devices[0], info: await readUsbMode(devices[0]) };
}
export async function waitForUsbMode(target: UsbMode, signal?: AbortSignal, timeoutMs = 15000): Promise<UsbModeConnection> {
  const deadline = Date.now() + timeoutMs;
  let nextPermission = Date.now() + 600;
  while (Date.now() < deadline && !signal?.aborted) {
    try {
      const allow = Date.now() >= nextPermission;
      if (allow) nextPermission = Date.now() + 2000;
      const found = await discoverUsbMode(allow && !!window.beefNative?.authorizeUsbMode);
      if (found?.info.status === 2) throw new Error('起動モードの保存に失敗しました。');
      if (found && found.info.current === target && found.info.saved === target && found.info.status === 0) return found;
    } catch (error) {
      if (String(error).includes('保存に失敗') || String(error).includes('複数検出')) throw error;
      // A removed HID handle is expected while the firmware reboots.
    }
    await new Promise(resolve => setTimeout(resolve, 250));
  }
  throw new Error('Beefboardを再接続してください。');
}
