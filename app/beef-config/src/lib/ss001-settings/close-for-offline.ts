/** Wait for the old HID session to close before entering USB-free simulation. */
const pendingCloses = new WeakMap<object, Promise<void>>();
export async function closeForOffline(device: Pick<HIDDevice, 'opened' | 'close'> | null): Promise<void> {
  if (!device) return;
  const existing = pendingCloses.get(device);
  if (existing) return existing;
  // Defer the first close until the in-flight promise has been registered.
  // A synchronous close() callback can otherwise reenter this function and
  // start a second close before pendingCloses.set() runs.
  const closing = Promise.resolve().then(async () => {
    if (device.opened) await device.close();
    if (device.opened) throw new Error('HID接続が終了していません。');
  });
  pendingCloses.set(device, closing);
  try { await closing; }
  finally { pendingCloses.delete(device); }
}
