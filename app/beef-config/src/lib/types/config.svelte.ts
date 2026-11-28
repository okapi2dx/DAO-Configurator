import { ReportId } from '$lib/types/hid';
import { featureReportPayload } from '$lib/types/feature-report';
import { appState } from '$lib/types/state.svelte';
import { BoardCapability, BoardType, isRp2354bBoard } from '$lib/types/board';
import { TurntableMode, BarMode, ControllerType, InputMode, TurntableCurve, Hsv, numberToTurntableMode, numberToBarMode, numberToControllerType, numberToInputMode, numberToTurntableCurve, turntableModeToNumber, barModeToNumber, controllerTypeToNumber, inputModeToNumber, turntableCurveToNumber } from '$lib/types/types.svelte';
import * as HIDCodes from '$lib/types/hid-codes';

const packetSize = 1024;
let lastConfigPacket: Uint8Array | undefined;
let lastConfigDevice: HIDDevice | null = null;
let writeQueue: Promise<void> = Promise.resolve();
let latestWrite: Promise<void> = writeQueue;
export function flushPendingConfigWrites(): Promise<void> { return latestWrite; }

function withTimeout<T>(promise: Promise<T>, timeoutMs: number, label: string): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(`${label} timed out after ${timeoutMs}ms`)), timeoutMs);
    promise.then(
      value => { clearTimeout(timer); resolve(value); },
      error => { clearTimeout(timer); reject(error); }
    );
  });
}

function samePacket(a: Uint8Array | undefined, b: Uint8Array): boolean {
  if (!a || a.length !== b.length) return false;
  for (let i = 0; i < b.length; i++) if (a[i] !== b[i]) return false;
  return true;
}

export class IIDXKeyMapping {
  public main_buttons = $state<number[]>([]);
  public function_buttons = $state<number[]>([]);
  public tt_ccw = $state(0);
  public tt_cw = $state(0);
  public button_debounce: number[];

  constructor() {
    this.main_buttons = [
      HIDCodes.HID_KEYBOARD_SC_S, // 1
      HIDCodes.HID_KEYBOARD_SC_D, // 2
      HIDCodes.HID_KEYBOARD_SC_F, // 3
      HIDCodes.HID_KEYBOARD_SC_SPACE, // 4
      HIDCodes.HID_KEYBOARD_SC_J, // 5
      HIDCodes.HID_KEYBOARD_SC_K, // 6
      HIDCodes.HID_KEYBOARD_SC_L // 7
    ];
    this.function_buttons = [
      HIDCodes.HID_KEYBOARD_SC_1_AND_EXCLAMATION, // E1/Start
      HIDCodes.HID_KEYBOARD_SC_2_AND_AT, // E2
      HIDCodes.HID_KEYBOARD_SC_3_AND_HASHMARK, // E3
      HIDCodes.HID_KEYBOARD_SC_4_AND_DOLLAR // E4/Select
    ];
    this.tt_ccw = HIDCodes.HID_KEYBOARD_SC_DOWN_ARROW; // TT-
    this.tt_cw = HIDCodes.HID_KEYBOARD_SC_UP_ARROW; // TT+
    this.button_debounce = Array(7).fill(0);
  }
}

export class SDVXKeyMapping {
  public bt_buttons = $state<number[]>([]);
  public fx_buttons = $state<number[]>([]);
  public padding_1: number[];
  public start = $state(0);
  public button_release_debounce = $state<number[]>(Array(7).fill(0));
  public padding_2: number[];

  constructor() {
    this.bt_buttons = [
      HIDCodes.HID_KEYBOARD_SC_D, // BT-A
      HIDCodes.HID_KEYBOARD_SC_F, // BT-B
      HIDCodes.HID_KEYBOARD_SC_J, // BT-C
      HIDCodes.HID_KEYBOARD_SC_K // BT-D
    ];
    this.fx_buttons = [
      HIDCodes.HID_KEYBOARD_SC_C, // FX-L
      HIDCodes.HID_KEYBOARD_SC_M // FX-R
    ];
    this.padding_1 = Array(2).fill(0);
    this.start = HIDCodes.HID_KEYBOARD_SC_ENTER; // Start
    this.padding_2 = Array(4).fill(0);
  }
}

export class Config {
  readonly supports_b8_remapping: boolean;
  readonly supports_bar_led_count: boolean;
  readonly bar_led_count_at_tail: boolean;
  version = $state(0);
  reverse_tt = $state(false);
  tt_effect = $state(TurntableMode.Static);
  tt_deadzone = $state(0);
  get supports_encoder_deadzone(): boolean {
    return this.bar_led_count_at_tail ? this.version >= 43 : this.version >= 45;
  }
  get supports_extended_sensitivity(): boolean {
    return this.bar_led_count_at_tail ? this.version >= 44 : this.version >= 46;
  }
  get supports_angle_deadzone(): boolean {
    return !this.supports_encoder_deadzone && (this.version >= 44 || (this.version >= 33 && (this.bar_led_count_at_tail || isRp2354bBoard(appState.boardInfo))));
  }
  bar_effect = $state(BarMode.KeySpectrumP1);
  disable_leds = $state(false);
  tt_static_hsv = $state(new Hsv(0, 0, 0));
  tt_spin_hsv = $state(new Hsv(0, 0, 0));
  tt_shift_hsv = $state(new Hsv(0, 0, 0));
  tt_rainbow_static_hsv = $state(new Hsv(0, 0, 0));
  tt_rainbow_react_hsv = $state(new Hsv(0, 0, 0));
  tt_rainbow_spin_hsv = $state(new Hsv(0, 0, 0));
  tt_react_hsv = $state(new Hsv(0, 0, 0));
  tt_breathing_hsv = $state(new Hsv(0, 0, 0));
  tt_ratio = $state(6);
  tt_multiplier = $state(1);
  get supports_multiplier(): boolean { return this.bar_led_count_at_tail ? this.version >= 45 : this.version >= 47; }
  controller_type = $state(ControllerType.Default);
  iidx_input_mode = $state(InputMode.Joystick);
  sdvx_input_mode = $state(InputMode.Joystick);
  tt_sustain_ms = $state(0);
  iidx_keys = $state(new IIDXKeyMapping());
  sdvx_keys = $state(new SDVXKeyMapping());
  iidx_buttons_debounce = $state(0);
  iidx_button_debounce = $state<number[]>(Array(7).fill(0));
  iidx_effectors_debounce = $state(0);
  sdvx_buttons_debounce = $state(0);
  led_refresh = $state(0);
  rainbow_spin_speed = $state(3);
  tt_leds = $state(24);
  bar_leds = $state(16);
  legacy_phoenixwan_bar_count = $state(16);
  bar_static_hsv = $state(new Hsv(0, 255, 255));
  link_bar_effect = $state(false);
  legacy_phoenixwan_enabled = $state(false);
  digital_tt = $state(false);
  tt_delay_ms = $state(0);
  button_led_fade_ms = $state(0);
  button_led_brightness = $state(100);
  button_led_invert = $state(false);
  button_led_individual = $state(false);
  button_led_fade = $state<number[]>(Array(11).fill(0));
  button_led_level = $state<number[]>(Array(11).fill(100));
  button_led_inverted = $state<boolean[]>(Array(11).fill(false));
  tt_curve = $state(TurntableCurve.Linear);
  button_mapping = $state<number[]>(Array.from({ length: 11 }, (_, i) => i));

  constructor(configData?: DataView) {
    if (!configData) {
      this.supports_b8_remapping = false;
      this.bar_led_count_at_tail = false;
      this.supports_bar_led_count = false;
      return;
    }
    // RP2354B exposes a 139-byte config report. AT90USB1286 firmware v42+
    // adds B8 remapping without changing its legacy 138-byte report layout.
    // This capability check also survives the shared IIDX Entry/Premium
    // VID/PID where Windows can reject the separate BoardInfo report.
    this.supports_b8_remapping = configData.byteLength === 139 || configData.getUint8(0) >= 42;
    this.version = configData.getUint8(0);
    this.bar_led_count_at_tail = this.version >= 32 && configData.byteLength >= 139;
    this.supports_bar_led_count = this.bar_led_count_at_tail || this.version >= 43;
    if (!this.bar_led_count_at_tail && this.version >= 43) this.bar_leds = configData.getUint8(61);
    this.reverse_tt = configData.getUint8(1) as unknown as boolean;
    this.tt_effect = numberToTurntableMode[configData.getUint8(2)];
    this.tt_deadzone = this.supports_encoder_deadzone ? Math.min(50, configData.getUint8(3)) : configData.getUint8(3);
    this.bar_effect = numberToBarMode[configData.getUint8(4)];
    this.disable_leds = configData.getUint8(5) as unknown as boolean;
    this.tt_static_hsv = new Hsv(
      configData.getUint8(6),
      configData.getUint8(7),
      configData.getUint8(8)
    );
    this.tt_spin_hsv = new Hsv(
      configData.getUint8(9),
      configData.getUint8(10),
      configData.getUint8(11)
    );
    this.tt_shift_hsv = new Hsv(
      configData.getUint8(12),
      configData.getUint8(13),
      configData.getUint8(14)
    );
    this.tt_rainbow_static_hsv = new Hsv(
      configData.getUint8(15),
      configData.getUint8(16),
      configData.getUint8(17)
    );
    this.tt_rainbow_react_hsv = new Hsv(
      configData.getUint8(18),
      configData.getUint8(19),
      configData.getUint8(20)
    );
    this.tt_rainbow_spin_hsv = new Hsv(
      configData.getUint8(21),
      configData.getUint8(22),
      configData.getUint8(23)
    );
    this.tt_react_hsv = new Hsv(
      configData.getUint8(24),
      configData.getUint8(25),
      configData.getUint8(26)
    );
    this.tt_breathing_hsv = new Hsv(
      configData.getUint8(27),
      configData.getUint8(28),
      configData.getUint8(29)
    );
    this.tt_ratio = configData.getUint8(30);
    if (this.supports_multiplier) this.tt_multiplier = configData.getUint16(71, true) / 1000;
    this.controller_type = numberToControllerType[configData.getUint8(31)];
    this.iidx_input_mode = numberToInputMode[configData.getUint8(32)];
    this.sdvx_input_mode = numberToInputMode[configData.getUint8(33)];

    if (this.version >= 12) {
      this.tt_sustain_ms = configData.getUint8(34);
    }

    // Read key mappings if version supports it
    let offset = 35;
    if (this.version >= 13) {
      // Read IIDX key mappings)
      for (let i = 0; i < this.iidx_keys.main_buttons.length; i++) {
        this.iidx_keys.main_buttons[i] = configData.getUint8(offset++);
      }

      for (let i = 0; i < this.iidx_keys.function_buttons.length; i++) {
        this.iidx_keys.function_buttons[i] = configData.getUint8(offset++);
      }

      this.iidx_keys.tt_ccw = configData.getUint8(offset++);
      this.iidx_keys.tt_cw = configData.getUint8(offset++);

      if (this.version >= 34) {
        this.iidx_button_debounce = Array.from({ length: 7 }, () => Math.min(this.version >= 37 ? 160 : 16, configData.getUint8(offset++)));
      } else offset += this.iidx_keys.button_debounce.length;

      // Read SDVX key mappings
      for (let i = 0; i < this.sdvx_keys.bt_buttons.length; i++) {
        this.sdvx_keys.bt_buttons[i] = configData.getUint8(offset++);
      }

      for (let i = 0; i < this.sdvx_keys.fx_buttons.length; i++) {
        this.sdvx_keys.fx_buttons[i] = configData.getUint8(offset++);
      }

      const hasLegacyPhoenixwanBarCount = this.version >= 42 && this.bar_led_count_at_tail;
      if (hasLegacyPhoenixwanBarCount) this.legacy_phoenixwan_bar_count = configData.getUint8(offset++);
      offset += this.sdvx_keys.padding_1.length - (hasLegacyPhoenixwanBarCount ? 1 : 0);

      this.sdvx_keys.start = configData.getUint8(offset++);

      if (this.version >= 36) {
        this.sdvx_keys.button_release_debounce = Array.from({ length: 7 }, () => Math.min(this.version >= 37 ? 160 : 16, configData.getUint8(offset++)));
        offset += this.sdvx_keys.padding_2.length;
      } else {
        this.sdvx_keys.button_release_debounce = [...this.iidx_button_debounce];
        offset += 11;
      }
    }

    if (this.version >= 15) {
      this.iidx_buttons_debounce = configData.getUint8(offset++);
      this.iidx_effectors_debounce = configData.getUint8(offset++);
      this.sdvx_buttons_debounce = configData.getUint8(offset++);
    }
    if (this.version < 34) this.iidx_button_debounce = Array(7).fill(this.iidx_buttons_debounce);

    if (this.version >= 16) {
      this.led_refresh = configData.getUint8(offset++);
      this.rainbow_spin_speed = configData.getUint8(offset++);
      this.tt_leds = configData.getUint8(offset++);
    }
    if (this.version >= 17) {
      this.bar_static_hsv = new Hsv(configData.getUint8(offset++), configData.getUint8(offset++), configData.getUint8(offset++));
    }
    if (this.version >= 19) {
      this.link_bar_effect = Boolean(configData.getUint8(offset++));
    }
    if (this.version >= 20) {
      this.digital_tt = Boolean(configData.getUint8(offset++));
    }
    if (this.version >= 21) this.tt_delay_ms = configData.getUint8(offset++);
    if (this.version >= 23) {
      this.button_led_fade_ms = configData.getUint8(offset++);
      this.button_led_brightness = configData.getUint8(offset++);
      this.button_led_invert = Boolean(configData.getUint8(offset++));
    }
    if (this.version >= 24) {
      this.button_led_individual = Boolean(configData.getUint8(offset++));
      this.button_led_fade = Array.from({ length: 11 }, () => configData.getUint8(offset++));
      this.button_led_level = Array.from({ length: 11 }, () => configData.getUint8(offset++));
      this.button_led_inverted = Array.from({ length: 11 }, () => Boolean(configData.getUint8(offset++)));
      this.tt_curve = numberToTurntableCurve[configData.getUint8(offset++)] ?? TurntableCurve.Linear;
    }
    if (this.version >= 27) {
      this.button_led_fade_ms = configData.getUint16(offset, true);
      offset += 2;
    }
    if (this.version >= 28) {
      this.button_mapping = Array.from({ length: 11 }, () => configData.getUint8(offset++));
    }
    if (this.version >= 32 && offset < configData.byteLength) {
      this.bar_leds = configData.getUint8(offset++);
    }
  }
}

export async function readConfig(): Promise<Config> {
  if (!appState.device) {
    throw new Error('Device not connected');
  }

  try {
    const device = appState.device;
    await writeQueue;
    if (device !== appState.device) throw new Error('Device changed while reading settings');
    const result = await withTimeout(device.receiveFeatureReport(ReportId.Config), 1500, 'Config report');
    if (device !== appState.device) throw new Error('Device changed while reading settings');
    const payload = featureReportPayload(result, ReportId.Config);
    const configBytes = new Uint8Array(payload.buffer, payload.byteOffset, payload.byteLength).slice();
    const configData = new DataView(configBytes.buffer);

    const version = configData.getUint8(0);
    if (version <= 10) {
      throw new Error('Firmware version is too old. Please flash the latest firmware build');
    }

    lastConfigPacket = configBytes;
    lastConfigDevice = device;
    const config = new Config(configData);
    if (appState.boardInfo?.boardType === BoardType.RP2354B &&
        (appState.boardInfo.capabilities & BoardCapability.LegacyPhoenixwan)) {
      config.legacy_phoenixwan_enabled =
        (appState.boardInfo.capabilities & BoardCapability.LegacyPhoenixwanEnabled) !== 0;
    }
    return config;
  } catch (err) {
    throw new Error(`Failed to read config: ${err}`);
  }
}

export async function updateConfig(config: Config): Promise<void> {
  if (!appState.device) {
    throw new Error('Device not connected');
  }



  try {
    const configBuffer = new ArrayBuffer(packetSize);
    const configView = new DataView(configBuffer);

    configView.setUint8(0, config.version);
    configView.setUint8(1, Number(config.reverse_tt));
    configView.setUint8(2, turntableModeToNumber[config.tt_effect]);
    if (config.supports_encoder_deadzone) {
      if (!Number.isInteger(config.tt_deadzone) || config.tt_deadzone < 0 || config.tt_deadzone > 50)
        throw new Error('Turntable deadzone must be 0–50 encoder counts');
    } else if (config.supports_angle_deadzone) {
      if (!Number.isInteger(config.tt_deadzone) || config.tt_deadzone < 0 || config.tt_deadzone > 30)
        throw new Error('Turntable deadzone must be 0–30°');
    } else if (config.version >= 22 && (!Number.isInteger(config.tt_deadzone) || config.tt_deadzone < 0 || config.tt_deadzone > 255)) {
      throw new Error('Turntable deadzone must be 0–255 ms');
    }
    configView.setUint8(3, config.tt_deadzone);
    configView.setUint8(4, barModeToNumber[config.bar_effect]);
    configView.setUint8(5, Number(config.disable_leds));
    let [h, s, v] = config.tt_static_hsv.toHid();
    configView.setUint8(6, h);
    configView.setUint8(7, s);
    configView.setUint8(8, v);
    [h, s, v] = config.tt_spin_hsv.toHid();
    configView.setUint8(9, h);
    configView.setUint8(10, s);
    configView.setUint8(11, v);
    [h, s, v] = config.tt_shift_hsv.toHid();
    configView.setUint8(12, h);
    configView.setUint8(13, s);
    configView.setUint8(14, v);
    [h, s, v] = config.tt_rainbow_static_hsv.toHid();
    configView.setUint8(15, h);
    configView.setUint8(16, s);
    configView.setUint8(17, v);
    [h, s, v] = config.tt_rainbow_react_hsv.toHid();
    configView.setUint8(18, h);
    configView.setUint8(19, s);
    configView.setUint8(20, v);
    [h, s, v] = config.tt_rainbow_spin_hsv.toHid();
    configView.setUint8(21, h);
    configView.setUint8(22, s);
    configView.setUint8(23, v);
    [h, s, v] = config.tt_react_hsv.toHid();
    configView.setUint8(24, h);
    configView.setUint8(25, s);
    configView.setUint8(26, v);
    [h, s, v] = config.tt_breathing_hsv.toHid();
    configView.setUint8(27, h);
    configView.setUint8(28, s);
    configView.setUint8(29, v);
    configView.setUint8(30, config.tt_ratio);
    configView.setUint8(31, controllerTypeToNumber[config.controller_type]);
    configView.setUint8(32, inputModeToNumber[config.iidx_input_mode]);
    configView.setUint8(33, inputModeToNumber[config.sdvx_input_mode]);

    // Write tt_sustain_ms if version supports it
    if (config.version >= 12) {
      configView.setUint8(34, config.tt_sustain_ms);
    }

    // Write key mappings if version supports it
    let offset = 35;
    if (config.version >= 13) {
      // Write IIDX key mappings
      for (let i = 0; i < config.iidx_keys.main_buttons.length; i++) {
        configView.setUint8(offset++, config.iidx_keys.main_buttons[i]);
      }

      for (let i = 0; i < config.iidx_keys.function_buttons.length; i++) {
        configView.setUint8(offset++, config.iidx_keys.function_buttons[i]);
      }

      configView.setUint8(offset++, config.iidx_keys.tt_ccw);
      configView.setUint8(offset++, config.iidx_keys.tt_cw);

      if (config.version >= 34) {
        if (config.iidx_button_debounce.length !== 7 ||
            config.iidx_button_debounce.some((v) => !Number.isInteger(v) || v < 0 || v > (config.version >= 37 ? 160 : 16)))
          throw new Error('B1–B7 debounce values must be within the supported range');
        for (const value of config.iidx_button_debounce) configView.setUint8(offset++, value);
      } else {
        offset += config.iidx_keys.button_debounce.length;
      }

      // Write SDVX key mappings
      for (let i = 0; i < config.sdvx_keys.bt_buttons.length; i++) {
        configView.setUint8(offset++, config.sdvx_keys.bt_buttons[i]);
      }

      for (let i = 0; i < config.sdvx_keys.fx_buttons.length; i++) {
        configView.setUint8(offset++, config.sdvx_keys.fx_buttons[i]);
      }

      // Skip padding
      const hasLegacyPhoenixwanBarCount = config.version >= 42 && config.bar_led_count_at_tail;
      if (hasLegacyPhoenixwanBarCount) {
        const allowedCounts = new Set([0, 2, 4, 6, 8, 10, 12, 14, 16]);
        if (!allowedCounts.has(config.legacy_phoenixwan_bar_count))
          throw new Error('Legacy Phoenixwan center bar count must be off or 2–16 even LEDs');
        configView.setUint8(offset++, config.legacy_phoenixwan_bar_count);
      }
      offset += config.sdvx_keys.padding_1.length - (hasLegacyPhoenixwanBarCount ? 1 : 0);

      configView.setUint8(offset++, config.sdvx_keys.start);

      if (config.version >= 36) {
        if (config.sdvx_keys.button_release_debounce.length !== 7 ||
            config.sdvx_keys.button_release_debounce.some((v) => !Number.isInteger(v) || v < 0 || v > (config.version >= 37 ? 160 : 16)))
          throw new Error('B1–B7 release debounce values must be within the supported range');
        for (const value of config.sdvx_keys.button_release_debounce) configView.setUint8(offset++, value);
        offset += config.sdvx_keys.padding_2.length;
      } else {
        offset += 11;
      }
    }

    if (config.version >= 15) {
      configView.setUint8(offset++, config.iidx_buttons_debounce);
      configView.setUint8(offset++, config.iidx_effectors_debounce);
      configView.setUint8(offset++, config.sdvx_buttons_debounce);
    }

    if (config.version >= 16) {
      if (!Number.isInteger(config.tt_leds) || config.tt_leds < 0 || config.tt_leds > 255)
        throw new Error('Turntable LED count must be 0–255');
      configView.setUint8(offset++, config.led_refresh);
      configView.setUint8(offset++, config.rainbow_spin_speed);
      configView.setUint8(offset++, config.tt_leds);
    }
    if (config.version >= 17) {
      for (const component of config.bar_static_hsv.toHid()) {
        configView.setUint8(offset++, component);
      }
    }
    if (config.version >= 19) {
      configView.setUint8(offset++, Number(config.link_bar_effect));
    }
    if (config.version >= 20) {
      configView.setUint8(offset++, Number(config.digital_tt));
    }
    if (config.version >= 21) {
      if (!Number.isInteger(config.tt_delay_ms) || config.tt_delay_ms < 0 || config.tt_delay_ms > 255)
        throw new Error('Turntable delay must be 0–255 ms');
      configView.setUint8(offset++, config.tt_delay_ms);
    }

    if (config.version >= 23) {
      const fadeMax = config.version >= 27 ? 1000 : 255;
      if (!Number.isInteger(config.button_led_fade_ms) || config.button_led_fade_ms < 0 || config.button_led_fade_ms > fadeMax)
        throw new Error(`Button LED fade must be 0–${fadeMax} ms`);
      if (!Number.isInteger(config.button_led_brightness) || config.button_led_brightness < 0 || config.button_led_brightness > 100)
        throw new Error('Button LED brightness must be 0–100%');
      configView.setUint8(offset++, Math.min(config.button_led_fade_ms, 255));
      configView.setUint8(offset++, config.button_led_brightness);
      configView.setUint8(offset++, Number(config.button_led_invert));
    }
    if (config.version >= 24) {
      if (config.button_led_fade.length !== 11 || config.button_led_level.length !== 11 || config.button_led_inverted.length !== 11)
        throw new Error('Button LED settings must contain 11 entries');
      if (config.button_led_fade.some((v) => !Number.isInteger(v) || v < 0 || v > 255) || config.button_led_level.some((v) => !Number.isInteger(v) || v < 0 || v > 100))
        throw new Error('Invalid per-button LED setting');
      configView.setUint8(offset++, Number(config.button_led_individual));
      for (const value of config.button_led_fade) configView.setUint8(offset++, value);
      for (const value of config.button_led_level) configView.setUint8(offset++, value);
      for (const value of config.button_led_inverted) configView.setUint8(offset++, Number(value));
      configView.setUint8(offset++, turntableCurveToNumber[config.tt_curve]);
    }
    if (config.version >= 27) {
      configView.setUint16(offset, config.button_led_fade_ms, true);
      offset += 2;
    }
    if (config.version >= 28) {
      if (config.button_mapping.length !== 11 ||
          config.button_mapping.some((v) => !Number.isInteger(v) || v < 0 || v > 11))
        throw new Error('Button mapping entries must be valid button indices');
      if (!config.supports_b8_remapping && config.button_mapping.includes(11))
        throw new Error('B8 remapping requires RP2354B or AT90USB1286 firmware v42+');
      for (const value of config.button_mapping) configView.setUint8(offset++, value);
    }
    if (config.supports_bar_led_count) {
      if (!Number.isInteger(config.bar_leds) || config.bar_leds < 0 || config.bar_leds > 255)
        throw new Error('Center bar LED count must be 0–255');
      if (config.bar_led_count_at_tail) configView.setUint8(offset++, config.bar_leds);
      else configView.setUint8(61, config.bar_leds);
    }
    // WebHID feature reports must match the report length advertised by the
    // connected firmware. `configBuffer` is intentionally oversized while we
    // serialize, so only send the bytes that belong to this config version.
    if (config.supports_multiplier) {
      if (!Number.isFinite(config.tt_multiplier) || config.tt_multiplier < 0 || config.tt_multiplier > 2) throw new Error('Turntable multiplier must be 0.000–2.000');
      configView.setUint16(71, Math.round(config.tt_multiplier * 1000), true);
    }
    const data = new Uint8Array(configBuffer, 0, offset);
    const device = appState.device;
    const pending = writeQueue.then(async () => {
      if (device !== appState.device) throw new Error('Device changed while saving settings');
      if (lastConfigDevice === device && samePacket(lastConfigPacket, data)) return;
      await withTimeout(device.sendFeatureReport(ReportId.Config, data), 2000, 'Config write');
      if (device === appState.device) {
        lastConfigPacket = data.slice();
        lastConfigDevice = device;
      }
    });
    latestWrite = pending;
    writeQueue = pending.catch(() => {});
    await pending;
  } catch (err) {
    throw new Error(`Failed to update config: ${err}`);
  }
}
