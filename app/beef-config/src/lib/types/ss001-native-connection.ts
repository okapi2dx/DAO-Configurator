import { decodeSs001NativeSettings, encodeSs001NativeSettings, type Ss001NativeSettings } from './ss001-native-settings';

/** Dedicated custom-firmware profile. Never infer write support from VID/PID alone. */
export const ss001NativeFilter: HIDDeviceFilter = {
  vendorId: 0x1ccf, productId: 0x8048, usagePage: 0xff00, usage: 1
};

export function isSs001NativeDevice(device: HIDDevice): boolean {
  return device.vendorId === 0x1ccf && device.productId === 0x8048 &&
    device.collections.some(c => c.usagePage === 0xff00 && c.usage === 1 &&
      (c.featureReports ?? []).some(r => r.reportId === 1 && (r.items?.length ?? 0) > 0 &&
        (r.items ?? []).reduce((bits, item) => bits + (item.reportSize ?? 0) * (item.reportCount ?? 0), 0) === 48));
}

function requireDevice(device: HIDDevice): void {
  if (!device.opened || !isSs001NativeDevice(device)) {
    throw new Error('Open a matching SS001 custom-firmware settings device first');
  }
}

export async function readSs001NativeSettings(device: HIDDevice): Promise<Ss001NativeSettings> {
  requireDevice(device);
  return decodeSs001NativeSettings(await device.receiveFeatureReport(1), 1);
}

/** Explicit user save action only. Readback proves current state, not persistence across power loss. */
export async function writeSs001NativeSettings(device: HIDDevice, settings: Ss001NativeSettings): Promise<void> {
  requireDevice(device);
  const payload = encodeSs001NativeSettings(settings);
  await device.sendFeatureReport(1, new Uint8Array(payload));
  const actual = encodeSs001NativeSettings(await readSs001NativeSettings(device));
  if (payload.some((value, index) => value !== actual[index])) {
    throw new Error('SS001 settings readback differs from the requested values');
  }
}

/** Turntable-only action: preserve the other four fields from a fresh device
 * read, then use the validated save/readback path. No open or auto-save. */
export async function writeSs001TurntableMode(device: HIDDevice, mode: number): Promise<Ss001NativeSettings> {
  if (!Number.isInteger(mode) || mode < 0 || mode > 2) {
    throw new Error('Invalid SS001 turntable mode');
  }
  const current = await readSs001NativeSettings(device);
  const next = {...current, iram86: mode};
  await writeSs001NativeSettings(device, next);
  return next;
}
