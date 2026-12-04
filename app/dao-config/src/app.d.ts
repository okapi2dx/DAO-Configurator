declare global {
  interface Window {
    daoNative?: {
      getVersion(): Promise<string>;
      probeSS001UpdateDevice(): Promise<{ matchingDevices: number; inputBytes?: number; outputBytes?: number; featureBytes?: number }>;
      inspectSS001Firmware(language?: 'ja' | 'en'): Promise<{
        name: string; recordedBytes: number; applicationBytes: number;
        reservedBytes: number; applicationSha256: string; transferSha256: string;
      } | null>;
      flashSS001Firmware(sha256: string, onProgress: (bytesSent: number) => void, language: 'ja' | 'en'): Promise<{ bytesSent: number }>;
      monitorSS001Gamepad?: (callback: (sample: { axis: number; buttons: number } | null) => void) => () => void;
      monitorSS001Phases?: (callback: (sample: number | null) => void) => () => void;
      monitorSS001Chatter?: (callback: (sample: number[] | null) => void) => () => void;
      readSS001Deadzone?: () => Promise<DaoSettingsReadback | { updateMode: true } | { stockMode: true } | null>;
      onSS001DevicesChanged?: (callback: () => void) => () => void;
      startSS001Led?: (flags: number) => Promise<void>;
      updateSS001Led?: (flags: number) => Promise<void>;
      stopSS001Led?: () => Promise<void>;
      onSS001LedStopped?: (callback: () => void) => () => void;
      setSS001Deadzone?: (pulses: number) => Promise<DaoSettingsReadback>;
      setSS001Gain?: (gain: number) => Promise<DaoSettingsReadback>;
      setSS001Reverse?: (reverse: boolean) => Promise<DaoSettingsReadback>;
      setSS001UsbMode?: (mode: number) => Promise<void>;
      setSS001Digital?: (digital: boolean) => Promise<DaoSettingsReadback>;
      setSS001Keyboard?: (field: number, value: number) => Promise<DaoSettingsReadback>;
      setSS001Timing?: (field: number, value: number) => Promise<DaoSettingsReadback>;
    };
  }
}

interface DaoSettingsReadback {
  savedUsbMode?: number;
  pulses: number;
  gain: number;
  persistent: boolean;
  gainMilli?: number;
  holdMs?: number;
  delayMs?: number;
  maxDelayMs?: number;
  keyboard?: number[];
  atomicHold?: boolean;
  extendedHold?: boolean;
  defaultIdentity?: boolean;
  boardLed?: boolean;
  turntableLed?: boolean;
  releaseMs?: number[];
  debounceMs?: number[];
  sensorAB: number | null;
  reverse: boolean | null;
  digital: boolean | null;
}

export {};
