/** A disconnected HID session must not leave previously read settings visible. */
export function shouldClearClosedConnection(
  offlineMode: boolean,
  device: Pick<HIDDevice, 'opened'> | null
): boolean {
  return !offlineMode && device !== null && !device.opened;
}
