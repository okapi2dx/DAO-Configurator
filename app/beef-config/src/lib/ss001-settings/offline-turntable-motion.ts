import type { Ss001TurntableSettings } from './types/ss001-turntable-settings';
import { offlineGamepadPreview } from './offline-gamepad';

/** PC-only immediate-output translation of TT motion; hardware timing remains unverified. */
export class OfflineTurntableMotion {
  private stepping = false;
  private gateAge = 0;
  private fraction = 0;
  private gateDirection = 0;
  private pending = 0;
  private analogDirection = 0;
  private digitalDirection = 0;
  private position = 127;
  private analogAge = 0;
  private digitalAge = 0;
  private holdFraction = 0;
  private lastTime = 0;
  private initialized = false;
  private outputPosition = 127;
  private outputDirection = 1;

  reset(): void {
    if (this.stepping) throw new Error('回転入力の処理中に初期化できません。');
    this.gateAge = this.fraction = this.gateDirection = this.pending = 0;
    this.analogDirection = this.digitalDirection = this.analogAge = this.digitalAge = this.holdFraction = 0;
    this.position = 127; this.lastTime = 0; this.initialized = false;
    this.outputPosition = 127;
    this.outputDirection = 1;
  }

  /** One qualified encoder transition (-1, 0, +1) at monotonic elapsed time. */
  step(settings: Ss001TurntableSettings, transition: number, timeMs: number, fixedLow = 0, fixedHigh = 0): Uint8Array {
    if (this.stepping) throw new Error('回転入力の処理中に再入できません。');
    this.stepping = true;
    try {
    // Capture each user setting once, so validation and emitted HID preview use identical values.
    const snapshot: Ss001TurntableSettings = {
      reverse: settings.reverse,
      digital: settings.digital,
      deadzoneCounts: settings.deadzoneCounts,
      holdMs: settings.holdMs,
      delayMs: settings.delayMs,
      gainMilli: settings.gainMilli
    };
    if (!Number.isInteger(transition) || transition < -1 || transition > 1 ||
        !Number.isSafeInteger(timeMs) || timeMs < 0 || (this.initialized && timeMs < this.lastTime) ||
        !Number.isSafeInteger(snapshot.deadzoneCounts) || snapshot.deadzoneCounts < 0 || snapshot.deadzoneCounts > 50 ||
        !Number.isSafeInteger(snapshot.holdMs) || snapshot.holdMs < 0 || snapshot.holdMs > 255 ||
        !Number.isSafeInteger(snapshot.delayMs) || snapshot.delayMs < 0 || snapshot.delayMs > 255 ||
        !Number.isSafeInteger(snapshot.gainMilli) || snapshot.gainMilli < 0 || snapshot.gainMilli > 2000 ||
        !Number.isInteger(fixedLow) || fixedLow < 0 || fixedLow > 255 ||
        !Number.isInteger(fixedHigh) || fixedHigh < 0 || fixedHigh > 255 ||
        typeof snapshot.reverse !== 'boolean' || typeof snapshot.digital !== 'boolean') {
      throw new Error('入力は-1/0/+1、時刻は単調増加する整数、設定値は有効範囲で指定してください。');
    }
    // Validate every input before changing timing or position.
    const elapsed = timeMs - this.lastTime;
    if (elapsed > 65535) throw new Error('経過時間は1回あたり65535ms以下にしてください。');
    if (!this.initialized) {
      this.initialized = true;
    }
    this.lastTime = timeMs;
    const oldAge = this.analogAge;
    this.analogAge = Math.min(255, oldAge + elapsed);
    this.digitalAge = Math.min(255, this.digitalAge + elapsed);
    this.gateAge = Math.min(1001, this.gateAge + elapsed);
    const step = snapshot.reverse ? -transition : transition;
    let accepted = 0;
    if (step !== 0) {
      if (this.gateAge > 1000) { this.gateDirection = 0; this.pending = 0; }
      this.gateAge = 0;
      if (snapshot.deadzoneCounts === 0) {
        this.gateDirection = step; this.pending = 0; accepted = step;
      } else {
        const pending = this.pending + step;
        if ((this.gateDirection > 0 && pending > 0) || (this.gateDirection < 0 && pending < 0)) {
          this.pending = 0; accepted = pending;
        } else if (Math.abs(pending) > snapshot.deadzoneCounts) {
          this.gateDirection = Math.sign(pending); this.pending = 0; accepted = this.gateDirection;
        } else this.pending = pending;
      }
    }
    if (snapshot.gainMilli === 0) accepted = 0;
    this.fraction += accepted * snapshot.gainMilli;
    const scaled = Math.trunc(this.fraction / 1000);
    this.fraction -= scaled * 1000;
    if (scaled !== 0) {
      this.position = (this.position + scaled + 256) & 255;
      this.analogDirection = Math.sign(scaled); this.analogAge = 0; this.holdFraction = 0;
    } else if ((this.gateDirection > 0 && this.pending < 0) || (this.gateDirection < 0 && this.pending > 0)) {
      this.analogDirection = 0; this.holdFraction = 0;
    }
    if (accepted !== 0) {
      this.digitalDirection = Math.sign(accepted); this.digitalAge = 0;
    } else if (this.digitalAge >= snapshot.holdMs) this.digitalDirection = 0;
    if (scaled === 0 && this.analogDirection !== 0) {
      const hold = this.holdFraction + Math.min(this.analogAge, snapshot.holdMs) - Math.min(oldAge, snapshot.holdMs);
      const extra = Math.floor(hold / 10);
      this.position = (this.position + extra * this.analogDirection + 256) & 255;
      this.holdFraction = hold % 10;
      if (this.analogAge >= snapshot.holdMs) this.analogDirection = 0;
    }
    // The SS001 immediate-output firmware ignores the legacy delay field.
    this.outputPosition = this.position;
    this.outputDirection = this.digitalDirection + 1;
    return offlineGamepadPreview(snapshot, this.outputPosition, fixedLow, fixedHigh,
      this.outputDirection === 2 ? 0x10 : this.outputDirection === 0 ? 0x20 : 0);
    } finally {
      this.stepping = false;
    }
  }
}
