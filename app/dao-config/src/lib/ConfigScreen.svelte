<script lang="ts">
  import { onMount } from 'svelte';
  import HeadingIcon from '$lib/HeadingIcon.svelte';
  import Switch from '$lib/Switch.svelte';
  import SliderInput from '$lib/SliderInput.svelte';
  import ToolTipLabel from '$lib/ToolTipLabel.svelte';
  import TurntableTest from '$lib/TurntableTest.svelte';
  import { tr } from '$lib/types/locale.svelte';

  type ConnectionStatus = 'connecting' | 'connected' | 'disconnected' | 'saving';
  type DaoSettingsReadback = {
    pulses: number;
    gain: number;
    persistent: boolean;
    gainMilli?: number;
    holdMs?: number;
    debounceMs?: number[];
    sensorAB: number | null;
    reverse: boolean | null;
    digital: boolean | null;
  };

  let {
    active = true,
    connectionStatus = $bindable<ConnectionStatus>('disconnected'),
    statusMessage = $bindable('')
  }: {
    active?: boolean;
    connectionStatus?: ConnectionStatus;
    statusMessage?: string;
  } = $props();

  let settings = $state({
    reverse: false,
    digital: false,
    pulses: 0,
    gain: 1,
    gainAvailable: false,
    gainMilliAvailable: false,
    holdMs: 0,
    holdAvailable: false,
    debounceMs: [] as number[]
  });
  let readback = $state<DaoSettingsReadback | null>(null);
  let error = $state('');
  let readTask: Promise<void> | undefined;

  const connected = $derived(connectionStatus === 'connected' || connectionStatus === 'saving');

  function applyReadback(value: DaoSettingsReadback): void {
    readback = value;
    settings.reverse = value.reverse ?? false;
    settings.digital = value.digital ?? false;
    settings.pulses = value.pulses;
    settings.gainAvailable = typeof value.gainMilli === 'number' || value.gain >= 0;
    settings.gainMilliAvailable = typeof value.gainMilli === 'number';
    settings.gain = value.gainMilli !== undefined
      ? value.gainMilli / 1000
      : value.gain >= 0 ? value.gain / 10 : 1;
    settings.holdAvailable = typeof value.holdMs === 'number';
    settings.holdMs = value.holdMs ?? 0;
    settings.debounceMs = value.debounceMs ? [...value.debounceMs] : [];
    connectionStatus = 'connected';
  }

  export async function connectSs001(): Promise<void> {
    await readDaoSettings();
  }

  async function readDaoSettings(): Promise<void> {
    if (readTask) return readTask;
    const read = window.daoNative?.readSS001Deadzone;
    if (!read) {
      error = tr('Windows版アプリで接続してください。', 'Use the Windows desktop application.');
      connectionStatus = 'disconnected';
      return;
    }

    connectionStatus = 'connecting';
    statusMessage = '';
    error = '';
    readTask = (async () => {
      try {
        applyReadback(await read());
      } catch (cause) {
        readback = null;
        connectionStatus = 'disconnected';
        error = cause instanceof Error ? cause.message : String(cause);
      }
    })();

    try {
      await readTask;
    } finally {
      readTask = undefined;
    }
  }

  async function saveSetting(
    field: 'reverse' | 'digital' | 'pulses' | 'gain' | 'gainMilli' | 'holdMs' | 'debounce',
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
    if (field === 'debounce' && value === readback.debounceMs?.[button]) return;

    const native = window.daoNative;
    connectionStatus = 'saving';
    statusMessage = '';
    error = '';

    try {
      const confirmed = field === 'reverse'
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
      readback = null;
      connectionStatus = 'disconnected';
      error = cause instanceof Error ? cause.message : String(cause);
    }
  }

  onMount(() => {
    void readDaoSettings();
    const retry = setInterval(() => {
      if (connectionStatus === 'disconnected') void readDaoSettings();
    }, 2500);
    return () => clearInterval(retry);
  });
</script>

<div class="settings-screen">
  <section class="settings-group model-card">
    <div>
      <p class="eyebrow">{tr('コントローラーモデル', 'CONTROLLER MODEL')}</p>
      <h2>IIDX Entry Model</h2>
      <p class="text-sm text-muted-foreground">DAO SS001</p>
    </div>
    <span class:connected class="connection-pill">
      <span class="status-dot"></span>
      {connectionStatus === 'connecting'
        ? tr('接続中', 'Connecting')
        : connectionStatus === 'saving'
          ? tr('保存中', 'Saving')
          : connected
            ? tr('接続済み', 'Connected')
            : tr('未接続', 'Disconnected')}
    </span>
  </section>

  {#if statusMessage}
    <p class="status-message" role="status">{statusMessage}</p>
  {/if}
  {#if error}
    <p class="error-message" role="alert">{error}</p>
  {/if}

  <section class="settings-group">
    <h3 class="icon-panel-heading"><HeadingIcon kind="turntable" />{tr('ターンテーブル', 'Turntable')}</h3>

    <Switch
      label={tr('回転方向を反転', 'Reverse Turntable')}
      checked={settings.reverse}
      disabled={!connected || readback?.reverse === null}
      onchange={value => void saveSetting('reverse', value)}
    />

    <Switch
      label={settings.digital ? tr('ターンテーブル入力 デジタル', 'Turntable Input Digital') : tr('ターンテーブル入力 アナログ', 'Turntable Input Analog')}
      checked={settings.digital}
      disabled={!connected || readback?.digital === null}
      onchange={value => void saveSetting('digital', value)}
      helpWrap
    >
      <p>{tr('アナログは回転量をX軸で送信します。デジタルは回転方向をボタン入力として送信します。', 'Analog sends rotation on the X axis. Digital sends rotation direction as button input.')}</p>
      <p>{tr('デジタル入力では保持時間を設定すると入力が途切れにくくなります。', 'A hold time can help prevent gaps in digital input.')}</p>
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

    {#if settings.holdAvailable}
      <div class="setting-field">
        <ToolTipLabel forId="tt-hold" label={tr('ターンテーブル保持時間（ms）', 'Turntable Hold Time (ms)')}>
          <p>{tr('回転が止まった後の入力保持時間です。', 'Sets how long input is held after the turntable stops.')}</p>
          <p>{tr('0msでは保持しません。', 'Set 0 ms for no hold time.')}</p>
        </ToolTipLabel>
        <SliderInput
          bind:value={settings.holdMs}
          min={0}
          max={255}
          id="tt-hold"
          disabled={!connected}
          commitOnChange
          onValueChange={value => void saveSetting('holdMs', value)}
        />
      </div>
    {/if}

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
  </section>

  {#if settings.debounceMs.length === 7}
    <section class="settings-group">
      <h3>{tr('ボタン別デバウンス（ms）', 'Per-button Debounce (ms)')}</h3>
      <p class="text-sm text-muted-foreground">{tr('各ボタンのチャタリング防止時間を設定します。', 'Set the debounce time for each button.')}</p>
      {#each settings.debounceMs as value, button}
        <div class="setting-field debounce-field">
          <label for={'dao-debounce-' + (button + 1)}>B{button + 1}</label>
          <SliderInput
            value={settings.debounceMs[button]}
            min={0}
            max={255}
            id={'dao-debounce-' + (button + 1)}
            disabled={!connected}
            commitOnChange
            onValueChange={next => void saveSetting('debounce', next, button)}
          />
        </div>
      {/each}
    </section>
  {/if}

  <TurntableTest {active} digital={settings.digital} />
</div>

<style>
  .settings-screen { display: grid; gap: 14px; }
  .settings-group { padding: 16px; border: 1px solid var(--border); border-radius: 14px; background: var(--card); }
  .model-card { display: flex; justify-content: space-between; align-items: center; gap: 16px; }
  .eyebrow { color: var(--muted-foreground); font-size: 10px; font-weight: 800; letter-spacing: .12em; }
  .model-card h2 { margin-top: 4px; font-size: 20px; font-weight: 800; }
  .connection-pill { display: inline-flex; align-items: center; gap: 8px; padding: 7px 11px; border: 1px solid var(--border); border-radius: 999px; font-size: 12px; font-weight: 700; white-space: nowrap; }
  .status-dot { width: 8px; height: 8px; border-radius: 50%; background: #94a3b8; }
  .connection-pill.connected .status-dot { background: #16a34a; }
  .icon-panel-heading { display: flex; align-items: center; gap: 9px; margin-bottom: 12px; font-size: 17px; font-weight: 800; }
  .setting-field { margin-top: 14px; }
  .setting-field > label { font-size: 13px; font-weight: 650; }
  .debounce-field { display: grid; grid-template-columns: 32px minmax(0, 1fr); align-items: center; gap: 10px; }
  .status-message { color: #15803d; font-size: 12px; }
  .error-message { color: var(--destructive); font-size: 13px; }
  @media (max-width: 640px) { .model-card { align-items: flex-start; flex-direction: column; } }
</style>
