const ORIGIN = 'https://beef.local';
function trusted(url) {
  try { return new URL(url).origin === ORIGIN; } catch { return false; }
}
function allowedDevice(type, device) {
  if (!device) return false;
  if (type === 'hid') {
    const names = [device.name, device.productName];
    // Stock SS001 USB product strings vary by firmware/mode and may be
    // missing from Electron's HID chooser. The renderer checks for a real
    // joystick/gamepad INPUT collection before opening the read-only monitor.
    if (device.vendorId === 0x054c && device.productId === 0x0268) {
      return true;
    }
    if (device.vendorId === 0x034c && device.productId === 0x0368) {
      return true;
    }
    if (device.vendorId === 0xfeed && device.productId === 0x0000) return names.some(name => ['BEEF BOARD', 'Joystick', 'PS3Controller'].includes(name));
    if (device.vendorId === 0xfeed && device.productId === 0x0003) return names.some(name => ['BEEF BOARD RP2354B', 'Beef Board RP2354B'].includes(name));
    if (device.vendorId !== 0x1ccf) return false;
    if (device.productId === 0x1018) return names.some(name => ['BEEF BOARD', 'beatmania IIDX controller entry model', 'Joystick'].includes(name));
    if (device.productId === 0x8048) return true;
    return false;
  }
  if (type === 'usb') {
    return device.vendorId === 0x03eb && device.productId === 0x2ffb;
  }
  return false;
}
module.exports = { ORIGIN, trusted, allowedDevice };
