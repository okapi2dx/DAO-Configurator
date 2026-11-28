import { normalizeSs001TurntableSettings, type Ss001TurntableSettings } from './types/ss001-turntable-settings';

/** Validate the form before any device I/O. Never coerce empty or fractional fields. */
export function settingsFromForm(form: {
  reverse: boolean;
  digital: boolean;
  deadzone: number | undefined;
  hold: number | undefined;
  delay: number | undefined;
  gain: number | undefined;
}): Ss001TurntableSettings {
  // Snapshot once before validation. Accessors must not change values between
  // the range checks and the eventual six-field settings payload.
  const { reverse, digital, deadzone, hold, delay, gain } = {
    reverse: form.reverse, digital: form.digital, deadzone: form.deadzone,
    hold: form.hold, delay: form.delay, gain: form.gain
  };
  if (typeof reverse !== 'boolean' || typeof digital !== 'boolean') throw new Error('入力モードを正しく指定してください。');
  if (deadzone === undefined || hold === undefined || delay === undefined)
    throw new Error('設定値をすべて入力してください。');
  if (gain === undefined || !Number.isFinite(gain) || gain < 0 || gain > 2)
    throw new Error('感度は0.000〜2.000で指定してください。');
  const gainMilli = Math.round(gain * 1000);
  if (Math.abs(gain * 1000 - gainMilli) > 1e-8)
    throw new Error('感度は0.001刻みで指定してください。');
  return normalizeSs001TurntableSettings({
    reverse,
    digital,
    deadzoneCounts: deadzone,
    holdMs: hold,
    delayMs: delay,
    gainMilli
  });
}
