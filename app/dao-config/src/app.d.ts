declare global {
  interface Window {
    daoNative?: {
      getVersion(): Promise<string>;
      selectSS001Firmware(): Promise<{ name: string; bytes: number; version: string; verified: boolean; updaterName: string } | null>;
      launchSS001Updater(): Promise<{ success: boolean }>;
      monitorSS001Phases?: (callback: (sample: number | null) => void) => () => void;
      readSS001Deadzone?: () => Promise<DaoSettingsReadback>;
      setSS001Deadzone?: (pulses: number) => Promise<DaoSettingsReadback>;
      setSS001Gain?: (gain: number) => Promise<DaoSettingsReadback>;
      setSS001Reverse?: (reverse: boolean) => Promise<DaoSettingsReadback>;
      setSS001Digital?: (digital: boolean) => Promise<DaoSettingsReadback>;
      setSS001Timing?: (field: number, value: number) => Promise<DaoSettingsReadback>;
    };
  }
}

interface DaoSettingsReadback {
  pulses: number;
  gain: number;
  persistent: boolean;
  gainMilli?: number;
  holdMs?: number;
  debounceMs?: number[];
  sensorAB: number | null;
  reverse: boolean | null;
  digital: boolean | null;
}

export {};
