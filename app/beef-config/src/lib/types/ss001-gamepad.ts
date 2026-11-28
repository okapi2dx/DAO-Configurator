/** Read-only fallback for stock SS001 gamepad input when WebHID is blocked. */
export interface Ss001GamepadSnapshot {
  index: number;
  id: string;
  mapping: string;
  buttons: number[];
  axes: number[];
  timestamp: string;
}

/** Chromium on Windows exposes USB VID/PID in the Gamepad API id string. */
export function ss001ActiveIdentity(activeMode?: number): { vendorId: number; productId: number } {
  if (activeMode === 0) return { vendorId: 0xfeed, productId: 0x0000 };
  if (activeMode === 1) return { vendorId: 0x1ccf, productId: 0x1018 };
  return { vendorId: 0x1ccf, productId: 0x8048 };
}

export function isSs001GamepadId(id: string, activeMode?: number): boolean {
  const { vendorId, productId } = ss001ActiveIdentity(activeMode);
  const vendor = /(?:vendor\s*:\s*|vid[_:=\s-]*)(?:0x)?([0-9a-f]{4})\b/i.exec(id);
  const product = /(?:product\s*:\s*|pid[_:=\s-]*)(?:0x)?([0-9a-f]{4})\b/i.exec(id);
  if (!vendor || !product || parseInt(vendor[1], 16) !== vendorId || parseInt(product[1], 16) !== productId) return false;
  // Windows can expose the Entry joystick as PS3Controller through Chromium.
  // The VID/PID above still has to match the verified active firmware mode.
  if (activeMode === undefined) return true;
  if (activeMode === 1 && /^PS3Controller\s*\(/i.test(id)) return true;
  return /^Joystick\s*\(/i.test(id);
}

export function snapshotSs001Gamepad(gamepad: Pick<Gamepad, 'index' | 'id' | 'mapping' | 'buttons' | 'axes'>): Ss001GamepadSnapshot {
  return {
    index: gamepad.index,
    id: gamepad.id,
    mapping: gamepad.mapping,
    buttons: Array.from(gamepad.buttons, button => Number(button.value.toFixed(4))),
    axes: Array.from(gamepad.axes, axis => Number(axis.toFixed(4))),
    timestamp: new Date().toISOString()
  };
}

export function ss001GamepadSignature(snapshot: Ss001GamepadSnapshot): string {
  return `${snapshot.index}:${snapshot.buttons.join(',')}:${snapshot.axes.join(',')}`;
}
