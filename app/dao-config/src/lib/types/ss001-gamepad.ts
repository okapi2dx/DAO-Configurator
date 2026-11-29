/** Read-only Gamepad API identity check for the DAO SS001 Entry Model. */
export function isSs001GamepadId(id: string): boolean {
  const vendor = /(?:vendor\s*:\s*|vid[_:=\s-]*)(?:0x)?([0-9a-f]{4})\b/i.exec(id);
  const product = /(?:product\s*:\s*|pid[_:=\s-]*)(?:0x)?([0-9a-f]{4})\b/i.exec(id);
  if (!vendor || !product) return false;
  if (parseInt(vendor[1], 16) !== 0x1ccf || parseInt(product[1], 16) !== 0x1018) return false;
  return /^(?:Joystick|PS3Controller)\s*\(/i.test(id);
}
