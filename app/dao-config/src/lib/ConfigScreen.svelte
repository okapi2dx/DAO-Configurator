<script lang="ts">
  import { onMount } from 'svelte';
  import HeadingIcon from '$lib/HeadingIcon.svelte';
  import Switch from '$lib/Switch.svelte';
  import SliderInput from '$lib/SliderInput.svelte';
  import * as Select from '$lib/components/ui/select';
  import ToolTipLabel from '$lib/ToolTipLabel.svelte';
  import TurntableTest from '$lib/TurntableTest.svelte';
  import { tr } from '$lib/types/locale.svelte';

  type ConnectionStatus = 'connecting' | 'connected' | 'disconnected' | 'saving' | 'updateMode' | 'stockMode';
  type DaoSettingsReadback = {
    savedUsbMode?: number;
    atomicHold?: boolean;
    extendedHold?: boolean;
    defaultIdentity?: boolean;
    boardLed?: boolean;
    turntableLed?: boolean;
    delayMs?: number;
    maxDelayMs?: number;
    keyboard?: number[];
    pulses: number;
    gain: number;
    persistent: boolean;
    gainMilli?: number;
    holdMs?: number;
    debounceMs?: number[];
    releaseMs?: number[];
    sensorAB: number | null;
    reverse: boolean | null;
    digital: boolean | null;
  };

  let {
    keyboard = $bindable<number[]>([]),
    canReset = $bindable(false),
    defaultIdentity = $bindable(false),
    boardLed = $bindable(false),
    turntableLed = $bindable(false),
    gamepadSample = null,
    turntableDigital = $bindable(false),
    active = true,
    connectionStatus = $bindable<ConnectionStatus>('disconnected'),
    statusMessage = $bindable(''),
    releaseMs = $bindable<number[]>([]),
    debounceMs = $bindable<number[]>([]),
    onFirmwareReconnected
  }: {
    keyboard?: number[];
    canReset?: boolean;
    defaultIdentity?: boolean;
    boardLed?: boolean;
    turntableLed?: boolean;
    gamepadSample?: { axis: number; buttons: number } | null;
    turntableDigital?: boolean;
    active?: boolean;
    connectionStatus?: ConnectionStatus;
    statusMessage?: string;
    debounceMs?: number[];
    releaseMs?: number[];
    onFirmwareReconnected?: () => void;
  } = $props();

  let settings = $state({
    reverse: false,
    digital: false,
    pulses: 0,
    gain: 1,
    gainAvailable: false,
    gainMilliAvailable: false,
    delayMs: 0,
    holdMs: 0,
    holdAvailable: false,
    debounceMs: [] as number[]
  });
  let readback = $state<DaoSettingsReadback | null>(null);
  let error = $state('');
  let readTask: Promise<void> | undefined;
  let waitingForFirmwareReconnect = false;
  let debounceQueue: Promise<void> = Promise.resolve();

  const connected = $derived(connectionStatus === 'connected' || connectionStatus === 'saving');

  // Defaults from the V1.00 firmware boot with erased settings.
  const defaultKeys = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 100, 0, 0, 0, 0];
  function supportsReset(value: DaoSettingsReadback | null): value is DaoSettingsReadback {
    return !!value && value.persistent && value.maxDelayMs === 100 && value.atomicHold === true &&
      value.boardLed === true && value.keyboard?.length === defaultKeys.length &&
      value.debounceMs?.length === 7 && value.releaseMs?.length === 7;
  }

  export async function resetSettings(): Promise<void> {
    if (readTask) await readTask;
    if (connectionStatus !== 'connected' || !supportsReset(readback)) return;
    const native = window.daoNative;
    if (!native?.setSS001Deadzone || !native.setSS001Reverse || !native.setSS001Digital ||
        !native.setSS001Timing || !native.setSS001Keyboard || !native.readSS001Deadzone ||
        (readback.savedUsbMode !== undefined && !native.setSS001UsbMode)) return;

    connectionStatus = 'saving';
    statusMessage = tr('本体の設定を初期化しています…', 'Restoring controller settings…');
    error = '';
    let state = readback;
    try {
      if (state.pulses !== 0) state = await native.setSS001Deadzone(0);
      if (state.reverse !== false) state = await native.setSS001Reverse(false);
      if (state.digital !== false) state = await native.setSS001Digital(false);
      const defaults = [1000, ...Array<number>(15).fill(0)];
      const timings = [state.gainMilli, state.holdMs, ...state.debounceMs!, ...state.releaseMs!];
      for (const [field, value] of defaults.entries()) {
        if (timings[field] !== value) state = await native.setSS001Timing(field, value);
      }
      for (const [field, value] of defaultKeys.entries()) {
        if (state.keyboard?.[field] !== value) state = await native.setSS001Keyboard(field, value);
      }
      if (state.delayMs !== 0) await native.setSS001Keyboard(17, 0);
      const shouldChangeMode = state.savedUsbMode !== undefined &&
        (state.savedUsbMode !== 0 || !state.defaultIdentity);
      if (shouldChangeMode) {
        // Switch last because the firmware disconnects this USB interface.
        await reconnectInMode(0);
      }
      const confirmed = await native.readSS001Deadzone();
      if (!confirmed || !('pulses' in confirmed) || !supportsReset(confirmed) ||
          confirmed.pulses !== 0 || confirmed.reverse !== false || confirmed.digital !== false ||
          confirmed.gainMilli !== 1000 || confirmed.holdMs !== 0 || confirmed.delayMs !== 0 ||
          !confirmed.debounceMs?.every(value => value === 0) || !confirmed.releaseMs?.every(value => value === 0) ||
          !defaultKeys.every((value, field) => confirmed.keyboard?.[field] === value) ||
          (confirmed.savedUsbMode !== undefined && (confirmed.savedUsbMode !== 0 || !confirmed.defaultIdentity))) {
        throw new Error(tr('初期値を読み戻せませんでした。', 'Could not verify the default settings.'));
      }
      applyReadback(confirmed);
      statusMessage = tr('本体の設定を初期値に戻しました。', 'Controller settings restored to defaults.');
    } catch (cause) {
      clearReadback();
      // Recover the actual current settings, including any writes that completed.
      connectionStatus = 'connecting';
      await readDaoSettings(true);
      const detail = cause instanceof Error ? cause.message : String(cause);
      error = tr('初期化を完了できませんでした。一部の設定は変更された可能性があります。', 'Reset did not finish. Some settings may have changed.');
      statusMessage = error + ' ' + detail;
    }
  }

  function clearReadback(): void {
    readback = null;
    canReset = false;
    defaultIdentity = false;
    boardLed = false;
    turntableLed = false;
    keyboard = [];
    debounceMs = [];
    releaseMs = [];
  }

  function applyReadback(value: DaoSettingsReadback): void {
    readback = value;
    canReset = supportsReset(value);
    defaultIdentity = value.defaultIdentity === true;
    boardLed = value.boardLed === true;
    turntableLed = value.turntableLed === true;
    keyboard = value.keyboard ?? [];
    settings.reverse = value.reverse ?? false;
    settings.digital = value.digital ?? false;
    turntableDigital = settings.digital;
    settings.pulses = value.pulses;
    settings.gainAvailable = typeof value.gainMilli === 'number' || value.gain >= 0;
    settings.gainMilliAvailable = typeof value.gainMilli === 'number';
    settings.gain = value.gainMilli !== undefined
      ? value.gainMilli / 1000
      : value.gain >= 0 ? value.gain / 10 : 1;
    settings.holdAvailable = typeof value.holdMs === 'number';
    settings.delayMs = value.delayMs ?? 0;
    settings.holdMs = (value.holdMs ?? 0) + (value.extendedHold && ((value.keyboard?.[14] ?? 0) & 1) === 1 ? 250 : 0);
    settings.debounceMs = value.debounceMs ? [...value.debounceMs] : [];
    debounceMs = [...settings.debounceMs];
    releaseMs = value.releaseMs ?? [];
    connectionStatus = 'connected';
  }

  export async function connectSs001(): Promise<void> {
    await readDaoSettings();
  }

  export async function reconnectAfterFirmware(): Promise<void> {
    if (readTask) await readTask;
    clearReadback();
    waitingForFirmwareReconnect = true;
    void readDaoSettings(true);
  }

  function finishFirmwareReconnect(): void {
    if (!waitingForFirmwareReconnect) return;
    waitingForFirmwareReconnect = false;
    onFirmwareReconnected?.();
  }
  export async function setButtonDebounce(button: number, value: number): Promise<void> {
    debounceQueue = debounceQueue.then(() => saveSetting('debounce', value, button));
    await debounceQueue;
  }

  async function saveHold(ms: number) {
    if (readback?.atomicHold) {
      await saveSetting('holdMs', ms);
      return;
    }
    const extended = readback?.extendedHold === true;
    const extra = extended && ms > 255;
    await saveSetting('holdMs', extra ? ms - 250 : ms);
    if (extended && readback && connectionStatus === 'connected') await setKeyboard(14, ((keyboard[14] ?? 0) & ~1) | Number(extra));
  }

  export async function setKeyboard(field: number, value: number) {
    if (keyboard.length === 17 && keyboard[field] !== value) await saveSetting('keyboard', value, field);
  }

  async function readDaoSettings(background = false): Promise<void> {
    if (connectionStatus === 'saving') return;
    if (readTask) return readTask;
    const read = window.daoNative?.readSS001Deadzone;
    if (!read) {
      error = tr('Windows版アプリで接続してください。', 'Use the Windows desktop application.');
      statusMessage = error;
      connectionStatus = 'disconnected';
      return;
    }

    if (!background) {
      connectionStatus = 'connecting';
      statusMessage = '';
      error = '';
    }
    readTask = (async () => {
      try {
        const result = await read();
        if (result === null) {
          clearReadback();
          connectionStatus = 'disconnected';
          statusMessage = '';
          return;
        }
        if ('updateMode' in result || 'stockMode' in result) {
          clearReadback();
          if ('updateMode' in result) {
            connectionStatus = 'updateMode';
            statusMessage = tr('書き込みモードで接続中', 'Connected in update mode');
          } else {
            connectionStatus = 'stockMode';
            statusMessage = tr('純正ファームウェアで接続中', 'Connected with stock firmware');
            finishFirmwareReconnect();
          }
          return;
        }
        if (!background || waitingForFirmwareReconnect || connectionStatus !== 'connected' || defaultIdentity !== (result.defaultIdentity === true)) {
          applyReadback(result);
          statusMessage = '';
          finishFirmwareReconnect();
        }
      } catch (cause) {
        clearReadback();
        connectionStatus = 'disconnected';
        error = cause instanceof Error ? cause.message : String(cause);
        statusMessage = error;
      }
    })();

    try {
      await readTask;
    } finally {
      readTask = undefined;
    }
  }

  async function changeControllerMode(value: string) {
    if (readTask) await readTask;
    const mode = Number(value);
    const native = window.daoNative;
    if (!native?.setSS001UsbMode || !native.readSS001Deadzone || connectionStatus !== 'connected' ||
        !['0','1'].includes(value) || readback?.savedUsbMode === undefined ||
        (readback.savedUsbMode === mode && defaultIdentity === (mode === 0))) return;
    connectionStatus = 'saving';
    error = '';
    statusMessage = tr('コントローラーの再接続を待っています…', 'Waiting for the controller to reconnect…');
    try {
      applyReadback(await reconnectInMode(mode));
      statusMessage = tr('再接続しました。', 'Controller reconnected.');
    } catch (cause) {
      clearReadback();
      connectionStatus = 'disconnected';
      error = cause instanceof Error ? cause.message : String(cause);
      statusMessage = error;
    }
  }

  async function reconnectInMode(mode: number): Promise<DaoSettingsReadback> {
    const native = window.daoNative;
    if (!native?.setSS001UsbMode || !native.readSS001Deadzone) throw new Error('USB mode unavailable');
    let detail = '';
    // The old HID handle can disappear before its readback completes.
    try { await native.setSS001UsbMode(mode); }
    catch (cause) { detail = cause instanceof Error ? cause.message : String(cause); }
    const deadline = Date.now() + 20000;
    while (Date.now() < deadline) {
      await new Promise(resolve => setTimeout(resolve, 350));
      try {
        const state = await native.readSS001Deadzone();
        if (state && 'savedUsbMode' in state && state.savedUsbMode === mode && state.defaultIdentity === (mode === 0)) {
          return state;
        }
      } catch { /* Windows is still enumerating the device. */ }
    }
    const message = tr('切り替え先のモードで再接続を確認できませんでした。', 'Could not confirm reconnection in the selected mode.');
    throw new Error(detail ? message + ' ' + detail : message);
  }

  async function saveSetting(
    field: 'keyboard' | 'reverse' | 'digital' | 'pulses' | 'gain' | 'gainMilli' | 'holdMs' | 'debounce',
    value: number | boolean,
    button = 0
  ): Promise<void> {
    if (readTask) await readTask;
    if (!readback || connectionStatus !== 'connected') return;

    if (field === 'reverse' && value === readback.reverse) return;
    if (field === 'digital' && value === readback.digital) return;
    if (field === 'pulses' && value === readback.pulses) return;
    if (field === 'gain' && value === readback.gain) return;
    if (field === 'gainMilli' && value === readback.gainMilli) return;
    if (field === 'holdMs' && value === readback.holdMs) return;
    if (field === 'debounce' && value === (button < 7 ? readback.debounceMs?.[button] : readback.releaseMs?.[button-7])) return;

    const native = window.daoNative;
    connectionStatus = 'saving';
    statusMessage = '';
    error = '';

    try {
      const confirmed = field === 'keyboard'
        ? await native?.setSS001Keyboard?.(button, Number(value))
        : field === 'reverse'
        ? await native?.setSS001Reverse?.(Boolean(value))
        : field === 'digital'
          ? await native?.setSS001Digital?.(Boolean(value))
          : field === 'pulses'
            ? await native?.setSS001Deadzone?.(Number(value))
            : field === 'gain'
              ? await native?.setSS001Gain?.(Number(value))
              : await native?.setSS001Timing?.(
                field === 'gainMilli' ? 0 : field === 'holdMs' ? 1 : button + 2,
                Number(value)
              );

      if (!confirmed) throw new Error(tr('設定を書き込めませんでした。', 'Unable to save this setting.'));
      applyReadback(confirmed);
      statusMessage = confirmed.persistent
        ? tr('本体に保存しました。', 'Saved to the controller.')
        : tr('本体への反映を確認しました。', 'Applied to the controller.');
    } catch (cause) {
      clearReadback();
      connectionStatus = 'disconnected';
      error = cause instanceof Error ? cause.message : String(cause);
      statusMessage = error;
    }
  }

  onMount(() => {
    void readDaoSettings(true);
    const unsubscribe = window.daoNative?.onSS001DevicesChanged?.(() => {
      if (connectionStatus !== 'saving') void readDaoSettings(true);
    });
    const retry = setInterval(() => {
      if (waitingForFirmwareReconnect || connectionStatus === 'disconnected') void readDaoSettings(true);
    }, 2500);
    return () => {
      clearInterval(retry);
      unsubscribe?.();
    };
  });
</script>

<div class="settings-screen">
  {#if connectionStatus === 'updateMode'}
    <p class="mb-2 text-sm text-muted-foreground">{tr('ファームウェア画面からHEXを選択できます。', 'Select a HEX file on the Firmware screen.')}</p>
  {:else if connectionStatus === 'stockMode'}
    <p class="mb-2 text-sm text-muted-foreground">{tr('入力設定を変更するには、Configurator対応のファームウェアが必要です。', 'Changing input settings requires Configurator-compatible firmware.')}</p>
  {:else if !connected}
    <p class="mb-2 text-sm text-muted-foreground">{tr('DAOの自動接続を待っています。', 'Waiting for automatic DAO connection.')}</p>
  {/if}
  <section class="settings-group mb-4">
    {#if readback?.savedUsbMode !== undefined}
      <div class="mode-field mode-input"><ToolTipLabel forId="controller-type" label={tr('コントローラーモード', 'Controller Mode')} wrap><p>{tr('接続モードを切り替えます。変更後、自動で再接続します。', 'Changes the controller mode and reconnects automatically.')}</p></ToolTipLabel>
        <Select.Root type="single" value={String(readback.savedUsbMode)} disabled={connectionStatus !== 'connected'} onValueChange={changeControllerMode}>
          <Select.Trigger id="controller-type" class="w-[180px]">{readback.savedUsbMode === 0 ? tr('デフォルト','Default') : 'IIDX Entry'}</Select.Trigger>
          <Select.Content><Select.Group>
            <Select.Item value="0">{tr('デフォルト','Default')}</Select.Item>
            <Select.Item value="1">IIDX Entry</Select.Item>
          </Select.Group></Select.Content>
        </Select.Root>
      </div>
    {/if}
    <div class="mode-field mode-input"><ToolTipLabel forId="input-mode" label={tr('入力モード', 'Input Mode')}><p>{tr('コントローラーをジョイスティックまたはキーボードとして使用します。', 'Use the controller as a joystick or keyboard.')}</p></ToolTipLabel><Select.Root type="single" value={keyboard[0] === 1 ? 'keyboard' : 'joystick'} disabled={keyboard.length !== 17 || connectionStatus !== 'connected'} onValueChange={v => { if (v) void setKeyboard(0, Number(v === 'keyboard')); }}><Select.Trigger class="w-[180px]">{keyboard[0] === 1 ? tr('キーボード', 'Keyboard') : tr('ジョイスティック', 'Joystick')}</Select.Trigger><Select.Content><Select.Group><Select.Item value="joystick">{tr('ジョイスティック', 'Joystick')}</Select.Item><Select.Item value="keyboard">{tr('キーボード', 'Keyboard')}</Select.Item></Select.Group></Select.Content></Select.Root></div>
  </section>


  <section class="settings-group dao-turntable">
    <h3 class="icon-panel-heading mb-2 text-xl font-bold"><HeadingIcon kind="turntable" />{tr('ターンテーブル', 'Turntable')}</h3>

    <Switch
      label={tr('回転方向を反転', 'Reverse Turntable')}
      checked={settings.reverse}
      disabled={!connected || readback?.reverse === null}
      onchange={value => void saveSetting('reverse', value)}
    >
      <p>{tr('ターンテーブルの入力方向を反転します。', 'Reverses the turntable input direction.')}</p>
    </Switch>

    <Switch
      label={settings.digital ? tr('ターンテーブル入力：デジタル', 'Turntable Input: Digital') : tr('ターンテーブル入力：アナログ', 'Turntable Input: Analog')}
      checked={settings.digital}
      disabled={!connected || keyboard[0] === 1 || readback?.digital === null}
      onchange={value => void saveSetting('digital', value)}
      helpWrap
    >
      <p>{tr('アナログは、ターンテーブルの回転をX軸として入力します。', 'Analog sends turntable rotation as X-axis input.')}</p>
      <p>{tr('デジタルは、回転方向に応じてB13またはB14を入力します。', 'Digital sends B13 or B14 depending on the direction of rotation.')}</p>
      <p>{tr('デジタルでは、入力保持時間が100 ms程度必要です。', 'Digital input requires a hold time of approximately 100 ms.')}</p>
    </Switch>

    <div class="setting-field">
      <ToolTipLabel forId="tt-deadzone" label={tr('ターンテーブル デッドゾーン（カウント）', 'Turntable Deadzone (counts)')} wrap>
        <p>{tr('A相・B相の有効な状態変化を1カウントとします。', 'Each valid A/B phase transition counts as one encoder count.')}</p>
        <p>{tr('設定数を超えると回転に追従します。逆回転も同じです。', 'Input follows rotation after the configured count. The same threshold applies in reverse.')}</p>
        <p>{tr('感度設定の影響は受けません。0で無効です。', 'This is independent of sensitivity. Set 0 to disable it.')}</p>
      </ToolTipLabel>
      <SliderInput
        bind:value={settings.pulses}
        min={0}
        max={50}
        id="tt-deadzone"
        disabled={!connected}
        commitOnChange
        onValueChange={value => void saveSetting('pulses', value)}
      />
    </div>

      <div class="setting-field" class:opacity-50={!settings.holdAvailable}>
        <ToolTipLabel forId="tt-hold" label={tr('ターンテーブル保持時間（ms）', 'Turntable Hold Time (ms)')}>
          <p>{tr('回転が止まった後の入力保持時間です。', 'Sets how long input is held after the turntable stops.')}</p>
          <p>{tr('0msでは保持しません。', 'Set 0 ms for no hold time.')}</p>
          <p>{tr('デジタルでは、入力保持時間が100 ms程度必要です。', 'Digital input requires a hold time of approximately 100 ms.')}</p>
        </ToolTipLabel>
        <SliderInput
          bind:value={settings.holdMs}
          min={0}
          max={readback?.extendedHold ? 500 : 255}
          id="tt-hold"
          disabled={!connected || !settings.holdAvailable}
          commitOnChange
          onValueChange={value => void saveHold(value)}
        />
      </div>

    <div class="setting-field" class:opacity-50={readback?.delayMs === undefined}>
      <ToolTipLabel forId="tt-delay-ms" label={tr('ターンテーブル入力ディレイ（ms）', 'Turntable Input Delay (ms)')}><p>{tr('回転してから入力するまでの遅延時間です。', 'Sets the delay before turntable input is sent.')}</p><p>{tr('0msで遅延なしになります。', 'Set 0 ms for no delay.')}</p></ToolTipLabel>
      <SliderInput bind:value={settings.delayMs} min={0} max={readback?.maxDelayMs ?? 50} id="tt-delay-ms"
        disabled={connectionStatus !== 'connected' || readback?.delayMs === undefined} commitOnChange
        onValueChange={value => { if (value !== readback?.delayMs) void saveSetting('keyboard', value, 17); }} />
    </div>

    <div class="setting-field">
      <ToolTipLabel forId="tt-gain" label={tr('ターンテーブル感度', 'Turntable Sensitivity')}>
        <p>{tr('1.000が基準です。0.500で半分、2.000で2倍の入力になります。', '1.000 is the baseline. 0.500 halves the input and 2.000 doubles it.')}</p>
        <p>{tr('0.000で回転入力を無効にします。', 'Set 0.000 to disable turntable input.')}</p>
      </ToolTipLabel>
      <SliderInput
        bind:value={settings.gain}
        min={0}
        max={2}
        step={settings.gainMilliAvailable ? 0.001 : 0.1}
        id="tt-gain"
        disabled={!connected || !settings.gainAvailable}
        commitOnChange
        onValueChange={value => void saveSetting(
          settings.gainMilliAvailable ? 'gainMilli' : 'gain',
          settings.gainMilliAvailable ? Math.round(value * 1000) : Math.round(value * 10)
        )}
      />
    </div>
    <TurntableTest {gamepadSample} active={active && connected} digital={settings.digital} initialSensorAB={readback?.sensorAB ?? null} />
  </section>
</div>

<style>
  .settings-screen { display: block; }
  .settings-group { padding:14px; border:1px solid var(--border); border-radius:8px; background:var(--card); margin-bottom:12px; }
  .mode-input { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px; }
  .mode-input :global([data-slot="select-trigger"]) { max-width: 100%; }
  .icon-panel-heading { display:flex; align-items:center; gap:8px; margin-bottom:6px; font-size:16px; font-weight:650; }
  .setting-field { margin-bottom:4px; }
  @media (max-height: 760px) and (min-width: 681px) {
    .settings-screen .settings-group { padding-top: 8px; padding-bottom: 8px; }
    .dao-turntable :global(.mb-4) { margin-bottom: 8px; }
    .dao-turntable :global(.py-3) { padding-top: 6px; padding-bottom: 6px; }
    .setting-field :global(.mt-2) { margin-top: 0; }
    .setting-field { margin-bottom: 2px; }
    .dao-turntable :global(section.mb-5) { margin-bottom: 0; }
  }
</style>
