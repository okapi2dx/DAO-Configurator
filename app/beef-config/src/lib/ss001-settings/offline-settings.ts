import { decodeSs001TurntableSettings, encodeSs001TurntableSettings, type Ss001TurntableSettings } from './types/ss001-turntable-settings';

/** Volatile PC-only transport: no WebHID calls and no claim of device persistence. */
export class OfflineSettingsDevice {
  private report: Uint8Array;

  constructor(initial: Ss001TurntableSettings = {
    reverse: false, digital: false, deadzoneCounts: 0,
    holdMs: 0, delayMs: 0, gainMilli: 1000
  }) {
    this.report = encodeSs001TurntableSettings(initial);
  }

  read(): Ss001TurntableSettings {
    return decodeSs001TurntableSettings(new DataView(this.report.buffer, this.report.byteOffset, this.report.byteLength));
  }

  write(next: Ss001TurntableSettings): Ss001TurntableSettings {
    const report = encodeSs001TurntableSettings(next);
    this.report = report;
    return this.read();
  }
}

