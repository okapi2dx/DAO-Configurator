import type { Ss001TurntableSettings } from './types/ss001-turntable-settings';
import { settingsFromForm } from './settings-form';

/** Compare six meaningful fields, including invalid unfinished form edits. */
export function hasUnsavedSettings(saved: Ss001TurntableSettings | null, form: {
  reverse: boolean; digital: boolean; deadzone: number | undefined;
  hold: number | undefined; delay: number | undefined; gain: number | undefined;
}): boolean {
  if (!saved) return false;
  try {
    const current = settingsFromForm(form);
    return current.reverse !== saved.reverse || current.digital !== saved.digital ||
      current.deadzoneCounts !== saved.deadzoneCounts || current.holdMs !== saved.holdMs ||
      current.delayMs !== saved.delayMs || current.gainMilli !== saved.gainMilli;
  } catch {
    return true;
  }
}
