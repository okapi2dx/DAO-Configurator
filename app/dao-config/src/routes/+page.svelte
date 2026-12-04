<script lang="ts">
  import { onMount } from 'svelte';
  import { Activity, Cpu, Gamepad2, Keyboard, Monitor, RotateCcw, Settings, Sun } from '@lucide/svelte';
  import * as AlertDialog from '$lib/components/ui/alert-dialog';
  import { Button } from '$lib/components/ui/button';
  import KeyboardBindings from '$lib/KeyboardBindings.svelte';
  import ConfigScreen from '$lib/ConfigScreen.svelte';
  import BoardLed from '$lib/BoardLed.svelte';
  import Ss001Led from '$lib/Ss001Led.svelte';
  import ControllerMonitor from '$lib/ControllerMonitor.svelte';
  import ChatterTest from '$lib/ChatterTest.svelte';
  import Ss001FirmwareScreen from '$lib/Ss001FirmwareScreen.svelte';
  import LanguageSelect from '$lib/LanguageSelect.svelte';
  import LightDarkModeToggle from '$lib/LightDarkModeToggle.svelte';
  import { initializeLocale, tr } from '$lib/types/locale.svelte';

  type ConnectionStatus = 'connecting' | 'connected' | 'disconnected' | 'saving' | 'updateMode' | 'stockMode';
  let canReset = $state(false);
  let resetOpen = $state(false);
  let configScreen = $state<ConfigScreen>();
  let activeTab = $state<'device' | 'settings' | 'chatter' | 'keys' | 'led' | 'monitor' | 'firmware'>('device');
  let defaultIdentity = $state(false);
  const normalName = $derived(defaultIdentity ? tr('デフォルトモード', 'Default mode') : 'IIDX Entry Model');
  let connectionStatus = $state<ConnectionStatus>('disconnected');
  let waitingForFirmwareReconnect = $state(false);
  let firmwareReconnected = $state(false);
  const firmwareReconnectKey = 'dao-ss001-firmware-reconnected';
  const deviceConnected = $derived(connectionStatus === 'connected' || connectionStatus === 'saving' ||
    connectionStatus === 'stockMode' || connectionStatus === 'updateMode');
  const tabsAvailable = $derived(deviceConnected);
  const visibleTab = $derived(tabsAvailable ? activeTab : null);
  $effect(() => {
    if (connectionStatus === 'disconnected') activeTab = 'device';
  });
  let debounceMs = $state<number[]>([]);
  let turntableLed = $state(false);
  let turntableDigital = $state(false);
  let boardLed = $state(false);
  let keyboard = $state<number[]>([]);
  let releaseMs = $state<number[]>([]);
  let chatterConfig = $derived({ version: 41, iidx_button_debounce: Array.from({length: 7}, (_, i) => (debounceMs[i] ?? 0) * 10), sdvx_keys: { button_release_debounce: Array.from({length: 7}, (_, i) => (releaseMs[i] ?? debounceMs[i] ?? 0) * 10) } });
  let statusMessage = $state('');
  let gamepadSample = $state<{ axis: number; buttons: number } | null>(null);
  const gamepadConnected = $derived(connectionStatus === 'connected' || connectionStatus === 'saving');
  $effect(() => {
    gamepadSample = null;
    if (!gamepadConnected) return;
    const connectedAsDefault = defaultIdentity;
    return window.daoNative?.monitorSS001Gamepad?.(sample => {
      if (defaultIdentity === connectedAsDefault) gamepadSample = sample;
    });
  });
  let appVersion = $state('');

  onMount(async () => {
    initializeLocale();
    if (sessionStorage.getItem(firmwareReconnectKey) === '1') {
      sessionStorage.removeItem(firmwareReconnectKey);
      firmwareReconnected = true;
    }
    appVersion = await window.daoNative?.getVersion() ?? '';
  });

  function firmwareTransferred(): void {
    activeTab = 'firmware';
    firmwareReconnected = false;
    waitingForFirmwareReconnect = true;
    void configScreen?.reconnectAfterFirmware();
  }

  function finishFirmwareReconnect(): void {
    sessionStorage.setItem(firmwareReconnectKey, '1');
    location.reload();
  }

  async function connectSs001(): Promise<void> {
    await configScreen?.connectSs001();
  }
</script>

<main class="app-shell">
  <title>DAO Configurator</title>
  <div class="app-header">
    <div class="header-title-row">
      <span class="brand-icon" aria-hidden="true"><Monitor size={28} strokeWidth={1.8} /></span>
      <h1 class="flex items-baseline gap-2 text-2xl font-bold"><span>DAO Configurator</span>{#if appVersion}<span class="text-base font-semibold text-muted-foreground">V{appVersion}</span>{/if}</h1>
      <Button variant="outline" class="reset-action-button" onclick={connectSs001} disabled={connectionStatus === 'connecting' || connectionStatus === 'saving'}>{connectionStatus === 'connecting' ? tr('接続中…', 'Connecting…') : connectionStatus !== 'disconnected' ? tr('再接続', 'Reconnect') : tr('接続', 'Connect')}</Button>
      {#if statusMessage}<span class="dao-save-status text-muted-foreground" role="status">{statusMessage}</span>{/if}
    </div>
    <div class="header-controls"><LanguageSelect /><LightDarkModeToggle /></div>
  </div>
  <div class="desktop-layout">
    <aside class="app-sidebar sidebar-icon-style">
      <div class="sidebar-label">{tr('デバイス', 'DEVICE')}</div>
      <button class="sidebar-device-card" class:active={visibleTab === 'device'} disabled={!tabsAvailable} type="button" aria-label={tr('ボード情報を表示', 'Show board information')} onclick={() => activeTab = 'device'}>
        <div class="device-status-row"><span class="device-status-icon" aria-hidden="true"><span class:connected={connectionStatus === 'connected' || connectionStatus === 'saving' || connectionStatus === 'updateMode' || connectionStatus === 'stockMode'} class="status-dot"></span></span><div><div class="status-title">DAO SS001</div><div class="status-subtitle">{connectionStatus === 'connected' || connectionStatus === 'saving' ? normalName : connectionStatus === 'updateMode' ? tr('書き込みモード', 'Update mode') : connectionStatus === 'stockMode' ? tr('純正ファームウェア', 'Stock firmware') : tr('未接続', 'Disconnected')}</div></div></div>
      </button>
      <nav class="sidebar-nav" aria-label={tr('メインメニュー', 'Main menu')}>
        <div class="sidebar-label">{tr('設定', 'SETTINGS')}</div>
        <button class="sidebar-item" class:active={visibleTab === 'settings'} disabled={!tabsAvailable} onclick={() => activeTab = 'settings'}><span class="nav-icon" aria-hidden="true"><Settings size={23} /></span><span class="nav-title">{tr('入力設定', 'Input')}</span><span class="nav-subtitle">{tr('入力モード・ターンテーブル', 'Mode & turntable')}</span></button>
        <button class="sidebar-item" class:active={visibleTab === 'led'} disabled={!tabsAvailable} onclick={() => activeTab = 'led'}><span class="nav-icon" aria-hidden="true"><Sun size={23} /></span><span class="nav-title">{tr('LED設定', 'LED Settings')}</span><span class="nav-subtitle">{tr('点灯・反転', 'On/off & invert')}</span></button>
        <button class="sidebar-item" class:active={visibleTab === 'keys'} disabled={!tabsAvailable} onclick={() => activeTab = 'keys'}><span class="nav-icon" aria-hidden="true"><Keyboard size={23} /></span><span class="nav-title">{tr('キー割り当て', 'Key Bindings')}</span><span class="nav-subtitle">{tr('キー・ボタン配置', 'Keys & button layout')}</span></button>
        <button class="sidebar-item" class:active={visibleTab === 'monitor'} disabled={!tabsAvailable} onclick={() => activeTab = 'monitor'}><span class="nav-icon" aria-hidden="true"><Gamepad2 size={23} /></span><span class="nav-title">{tr('コントローラーモニター', 'Controller Monitor')}</span><span class="nav-subtitle">{tr('入力状態をリアルタイム表示', 'Live input status')}</span></button>
        <button class="sidebar-item" class:active={visibleTab === 'chatter'} disabled={!tabsAvailable} onclick={() => activeTab = 'chatter'}><span class="nav-icon" aria-hidden="true"><Activity size={23} /></span><span class="nav-title">{tr('チャタリングテスト', 'Chatter Test')}</span><span class="nav-subtitle">{tr('個別設定・入力エッジ・ログ', 'Per-button settings & input log')}</span></button>
        <button class="sidebar-item" class:active={visibleTab === 'firmware'} disabled={!tabsAvailable} onclick={() => activeTab = 'firmware'}><span class="nav-icon" aria-hidden="true"><Cpu size={23} /></span><span class="nav-title">{tr('ファームウェア', 'Firmware')}</span><span class="nav-subtitle">{tr('更新・書き込み', 'Update & flash')}</span></button>
      </nav>
      <div class="sidebar-reset"><div class="sidebar-label">{tr('メンテナンス', 'MAINTENANCE')}</div><button class="sidebar-item sidebar-reset-button" disabled={!canReset || connectionStatus !== 'connected'} onclick={() => resetOpen = true}><span class="nav-icon" aria-hidden="true"><RotateCcw size={23} /></span><span class="nav-title">{tr('設定を初期化', 'Reset Config')}</span><span class="nav-subtitle">{tr('すべての設定を初期値に戻す', 'Restore all settings to defaults')}</span></button></div>
    </aside>
    <section class="app-content">
      {#if visibleTab === 'device'}
        <section class="device-info-page">
          <div class="device-info-heading">
            <div>
              <p class="device-info-eyebrow">{tr('デバイス', 'DEVICE')}</p>
              <h2>{tr('接続中の基板', 'Connected Board')}</h2>
            </div>
          </div>
          <div class="device-hero-card"><h3>DAO SS001</h3></div>
          <div class="device-info-grid">
            <div class="device-info-card">
              <span>{tr('コントローラーモデル', 'Controller Model')}</span>
              <strong>{gamepadConnected ? normalName : '—'}</strong>
            </div>
            <div class="device-info-card">
              <span>{tr('USB ID（VID / PID）', 'USB ID (VID / PID)')}</span>
              <strong>{(connectionStatus === 'connected' || connectionStatus === 'saving') ? (defaultIdentity ? 'VID 0x034C　/　PID 0x0368' : 'VID 0x1CCF　/　PID 0x1018') : connectionStatus === 'updateMode' ? 'VID 0x034C　/　PID 0x0368' : connectionStatus === 'stockMode' ? 'VID 0x1CCF　/　PID 0x8048' : '—'}</strong>
            </div>
          </div>
        </section>
      {/if}
      <div style:display={visibleTab === 'settings' ? 'block' : 'none'}><ConfigScreen {gamepadSample} bind:canReset bind:defaultIdentity bind:turntableDigital bind:this={configScreen} bind:connectionStatus bind:statusMessage bind:debounceMs bind:releaseMs bind:boardLed bind:turntableLed bind:keyboard active={visibleTab === 'settings'} onFirmwareReconnected={finishFirmwareReconnect} /></div>
      <div hidden={visibleTab !== 'led'}>{#if boardLed}<BoardLed {keyboard} {turntableLed} busy={connectionStatus !== 'connected'} save={async (i,v) => { await configScreen?.setKeyboard(i,v); }} />{:else}<Ss001Led notify={message => statusMessage = message} />{/if}</div>
      {#if visibleTab === 'keys'}<KeyboardBindings {keyboard} disabled={connectionStatus !== 'connected'} save={(i,v) => configScreen?.setKeyboard(i,v)} />{/if}
      {#if visibleTab === 'monitor'}<ControllerMonitor {gamepadSample} digital={turntableDigital} />{/if}
      {#if visibleTab === 'chatter'}<ChatterTest split={releaseMs.length === 7} config={chatterConfig} active={true} connected={connectionStatus === 'connected' || connectionStatus === 'saving'} saveDebounce={(i, value) => { void configScreen?.setButtonDebounce(i, value); }} />{/if}
      {#if !visibleTab}
        <p class="text-sm text-muted-foreground">{waitingForFirmwareReconnect
          ? tr('USBを挿し直して再接続してください。', 'Reconnect the USB cable.')
          : tr('DAOの接続を待っています。', 'Waiting for the DAO controller.')}</p>
      {/if}
      <div hidden={visibleTab !== 'firmware'}>
        <Ss001FirmwareScreen onTransferred={firmwareTransferred} reconnected={firmwareReconnected} />
      </div>
    </section>
  </div>
</main>

<!-- Original Beef Board shell styles include selectors for unsupported pages. -->
<!-- svelte-ignore css_unused_selector -->
<AlertDialog.Root bind:open={resetOpen}>
  <AlertDialog.Content>
    <AlertDialog.Header>
      <AlertDialog.Title>{tr('本体の設定を初期化しますか？', 'Restore controller defaults?')}</AlertDialog.Title>
      <AlertDialog.Description>{tr('入力、キー割り当て、LEDなどの本体設定が初期値に戻ります。', 'This restores the controller’s input, key bindings, LEDs and other onboard settings.')}</AlertDialog.Description>
    </AlertDialog.Header>
    <AlertDialog.Footer>
      <AlertDialog.Cancel>{tr('キャンセル', 'Cancel')}</AlertDialog.Cancel>
      <AlertDialog.Action disabled={!canReset || connectionStatus !== 'connected'} onclick={() => {
        resetOpen = false;
        void configScreen?.resetSettings();
      }}>{tr('初期化する', 'Restore defaults')}</AlertDialog.Action>
    </AlertDialog.Footer>
  </AlertDialog.Content>
</AlertDialog.Root>

<style>
	.app-shell {
		width: min(1500px, 100%);
		height: 100dvh;
		max-height: 100dvh;
		margin: 0 auto;
		padding: 18px 22px 28px;
		display: flex;
		flex-direction: column;
		overflow: hidden;
	}
	.dao-save-status { font-size: 12px; white-space: nowrap; flex: 0 0 auto; line-height: 1.25; }
	.header-title-row {
		display: flex;
		align-items: center;
		gap: 12px;
		min-width: 0;
	}
	.app-header {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 18px;
		margin-bottom: 18px;
		flex: 0 0 auto;
	}
	.desktop-layout {
		display: grid;
		grid-template-columns: 250px minmax(0, 1fr);
		gap: 20px;
		align-items: stretch;
		flex: 1 1 auto;
		min-height: 0;
		overflow: hidden;
	}
	.app-sidebar {
		position: static;
		min-height: 0;
		height: 100%;
		border: 1px solid var(--border);
		border-radius: 18px;
		background: var(--card);
		padding: 14px;
		box-shadow: 0 10px 30px rgba(15, 23, 42, 0.08);
		display: flex;
		flex-direction: column;
		overflow: hidden;
	}
	.sidebar-device-card {
		width: 100%;
		border: 1px solid transparent;
		border-radius: 12px;
		background: transparent;
		color: inherit;
		padding: 6px 6px 10px;
		border-bottom: 0;
		text-align: left;
		cursor: pointer;
		transition: background 120ms ease, border-color 120ms ease;
	}
	.sidebar-device-card:not(:disabled):hover,
	.sidebar-device-card:focus-visible {
		background: color-mix(in srgb, #3b82f6 7%, transparent);
		border-color: color-mix(in srgb, #3b82f6 26%, transparent);
		outline: none;
	}
	.sidebar-device-card.active {
		border-color: color-mix(in srgb, #3b82f6 28%, var(--border));
		background: color-mix(in srgb, #3b82f6 9%, var(--card));
		color: #2563eb;
		box-shadow: inset 4px 0 0 #3b82f6;
	}
	:global(.dark) .sidebar-device-card.active {
		border-color: color-mix(in srgb, #93c5fd 35%, var(--border));
		background: color-mix(in srgb, #3b82f6 14%, var(--card));
		color: #93c5fd;
	}
	.device-status-row {
		display: flex;
		align-items: center;
		gap: 10px;
	}
	.status-dot {
		width: 10px;
		height: 10px;
		border-radius: 999px;
		background: #94a3b8;
		box-shadow: 0 0 0 4px rgba(148, 163, 184, 0.16);
		flex: 0 0 auto;
	}
	.status-dot.connected {
		background: #22c55e;
		box-shadow: 0 0 0 4px rgba(34, 197, 94, 0.14);
	}
	.status-title {
		font-size: 14px;
		font-weight: 700;
	}
	.status-subtitle,
	.nav-subtitle {
		font-size: 11px;
		color: var(--muted-foreground);
	}
	.sidebar-nav {
		display: flex;
		flex-direction: column;
		gap: 5px;
		padding-top: 14px;
	}
	.sidebar-label {
		padding: 0 9px 5px;
		font-size: 10px;
		font-weight: 800;
		letter-spacing: 0.11em;
		color: var(--muted-foreground);
	}
	.sidebar-label-spaced {
		margin-top: 10px;
	}
	.sidebar-item {
		width: 100%;
		border: 1px solid transparent;
		border-radius: 11px;
		background: transparent;
		padding: 10px 11px;
		text-align: left;
		transition: background 120ms ease, border-color 120ms ease, transform 120ms ease;
	}
	.sidebar-item:not(:disabled):hover {
		background: color-mix(in srgb, #3b82f6 7%, transparent);
		border-color: color-mix(in srgb, #3b82f6 26%, transparent);
		color: #2563eb;
		transform: translateX(1px);
	}
	:global(.dark) .sidebar-item:not(:disabled):hover {
		background: color-mix(in srgb, #3b82f6 10%, transparent);
		color: #93c5fd;
	}
	.sidebar-item.active {
		border-color: color-mix(in srgb, #3b82f6 28%, var(--border));
		background: color-mix(in srgb, #3b82f6 9%, var(--card));
		color: #2563eb;
		box-shadow: inset 4px 0 0 #3b82f6;
	}
	.sidebar-item.active .nav-title {
		font-weight: 850;
	}
	.sidebar-item.active:not(:disabled):hover {
		background: color-mix(in srgb, #3b82f6 13%, var(--card));
		color: #2563eb;
	}
	:global(.dark) .sidebar-item.active {
		border-color: color-mix(in srgb, #93c5fd 35%, var(--border));
		background: color-mix(in srgb, #3b82f6 14%, var(--card));
		color: #93c5fd;
		box-shadow: inset 4px 0 0 #60a5fa;
	}
	:global(.dark) .sidebar-item.active:not(:disabled):hover {
		background: color-mix(in srgb, #3b82f6 20%, var(--card));
		color: #bfdbfe;
	}
	.sidebar-reset {
		margin-top: 16px;
		padding-top: 0;
	}
	.sidebar-reset-button {
		margin-top: 4px;
	}
	.sidebar-reset-button .nav-subtitle {
		color: #64748b;
	}
	.sidebar-device-card:disabled,
	.sidebar-item:disabled {
		opacity: 0.42;
		cursor: not-allowed;
	}
	.nav-title {
		display: block;
		font-size: 14px;
		font-weight: 750;
		line-height: 1.35;
	}
	.firmware-nav-title {
		display: flex;
		align-items: baseline;
		justify-content: space-between;
		gap: 8px;
	}
	.firmware-nav-version {
		font-size: 11px;
		font-weight: 700;
		color: var(--muted-foreground);
		white-space: nowrap;
	}
	.nav-subtitle {
		display: block;
		margin-top: 2px;
		line-height: 1.35;
	}
	.app-content {
		min-width: 0;
		min-height: 0;
		overflow-y: auto;
		overflow-x: hidden;
		overscroll-behavior: contain;
		scrollbar-width: none;
	}
	.app-content::-webkit-scrollbar { display: none; }
	.empty-state {
		min-height: 340px;
		display: grid;
		place-content: center;
		gap: 8px;
		text-align: center;
		border: 1px dashed var(--border);
		border-radius: 18px;
		background: var(--card);
		padding: 32px;
	}
	.empty-state h2 {
		font-size: 20px;
		font-weight: 800;
	}
	.empty-state p {
		max-width: 520px;
		color: var(--muted-foreground);
	}
	.device-info-page { display: flex; flex-direction: column; gap: 18px; }
	.device-info-page .empty-state { min-height: 200px; }
	.device-info-heading { display: flex; justify-content: space-between; align-items: center; gap: 16px; }
	.device-info-heading h2 { font-size: 25px; font-weight: 800; letter-spacing: -0.02em; }
	.device-info-eyebrow { color: var(--muted-foreground); font-size: 10px; font-weight: 800; letter-spacing: .12em; }
	.device-info-status { display: inline-flex; align-items: center; gap: 9px; padding: 8px 12px; border: 1px solid var(--border); border-radius: 999px; background: var(--card); font-size: 12px; font-weight: 700; }
	.device-info-status .status-dot { width: 8px; height: 8px; margin: 0; box-shadow: none; }
	.device-info-status.connected { color: #15803d; border-color: color-mix(in srgb, #22c55e 35%, var(--border)); }
	.device-hero-card { display: flex; align-items: center; gap: 16px; padding: 24px; border: 1px solid var(--border); border-radius: 18px; background: linear-gradient(120deg, color-mix(in srgb, #14b8a6 9%, var(--card)), var(--card) 65%); box-shadow: 0 10px 30px rgba(15, 23, 42, .05); }
	.device-hero-icon { display: grid; place-items: center; width: 56px; height: 56px; border-radius: 16px; background: #0f766e; color: white; font-size: 28px; font-weight: 800; }
	.device-hero-card p, .device-info-card span { color: var(--muted-foreground); font-size: 12px; }
	.device-hero-card h3 { font-size: 21px; font-weight: 800; }
	.device-info-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
	.device-info-card { display: flex; flex-direction: column; gap: 7px; min-width: 0; padding: 16px 18px; border: 1px solid var(--border); border-radius: 14px; background: var(--card); }
	.device-info-card strong { overflow-wrap: anywhere; font-size: 14px; font-weight: 700; }
	.device-info-footer { display: flex; justify-content: space-between; align-items: center; gap: 12px; color: var(--muted-foreground); font-size: 12px; }
	/* Experimental desktop shell inspired by the diagnosis mockup. */
	.app-shell {
		width: 100%;
		padding: 0;
		background: #f5f8fc;
		--panel-border: #d4dfec;
		--panel-surface: #ffffff;
	}
	.app-header {
		min-height: 76px;
		padding: 16px 24px;
		margin-bottom: 0;
		border-bottom: 1px solid #d4dfec;
		background: linear-gradient(105deg, #ffffff, #f2f7ff);
		flex-wrap: wrap;
	}
	.brand-icon { color: #2563eb; display: flex; flex: 0 0 auto; }
	.header-title-row { gap: 14px; flex-wrap: wrap; }
	.header-title-row h1 { font-size: 22px; letter-spacing: -.025em; }
	.header-controls { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
	.desktop-layout { grid-template-columns: 248px minmax(0, 1fr); gap: 12px; padding: 12px; }
	.app-sidebar {
		padding: 12px 10px;
		border: 0; border-radius: 12px;
		background: #eaf0f8;
		box-shadow: none;
		overflow-y: auto; overflow-x: hidden; scrollbar-width: none;
	}
	.app-sidebar::-webkit-scrollbar { display: none; }
	.sidebar-device-card {
		margin: 4px 0 8px; width: 100%; padding: 8px;
		border: 1px solid transparent; border-radius: 9px;
		background: transparent;
	}
	.device-status-row { gap: 10px; }
	.device-status-row > div { min-width: 0; }
	.device-status-icon { display: flex; align-items: center; justify-content: center; width: 36px; height: 36px; flex: 0 0 36px; border-radius: 9px; background: #d8e4f3; }
	.status-subtitle { overflow-wrap: anywhere; }
	.sidebar-nav { gap: 6px; padding-top: 8px; overflow: visible; flex-shrink: 0; }
	.sidebar-label { padding-left: 8px; font-size: 10px; font-weight: 700; color: #64748b; }
	.sidebar-item {
		display: grid; grid-template-columns: 36px minmax(0, 1fr); column-gap: 10px;
		align-items: center; padding: 8px; border: 1px solid transparent;
		border-radius: 9px; background: transparent; cursor: pointer;
		color: #334155;
		box-shadow: none;
	}
	.nav-icon { grid-column: 1; grid-row: 1 / 3; display: flex; align-items: center; justify-content: center; width: 36px; height: 36px; border-radius: 9px; background: #d8e4f3; color: #526d8e; }
	.nav-title { grid-column: 2; font-size: 14px; font-weight: 600; line-height: 1.5; }
	.nav-subtitle { grid-column: 2; min-width: 0; font-size: 10.5px; line-height: 1.4; overflow-wrap: anywhere; }
	.sidebar-item:disabled { opacity: .55; }
	.sidebar-item:not(:disabled):hover,
	.sidebar-device-card:not(:disabled):hover,
	.sidebar-device-card:focus-visible {
		background: #f2f7ff; border-color: #b8c9df; color: #1d4ed8;
		transform: none;
	}
	.sidebar-item.active,
	.sidebar-item.active:not(:disabled):hover {
		background: #2563ae;
		border-color: transparent; color: #fff; box-shadow: none;
	}
	.sidebar-item.active .nav-title { font-weight: 650; }
	.sidebar-item.active .nav-icon,
	.sidebar-item.active .nav-subtitle,
	.sidebar-item.active .firmware-nav-version { color: #e2efff; }
	.sidebar-item.active .nav-icon { background: #1686f5; color: #fff; }
	.sidebar-item:focus-visible { outline: 2px solid #60a5fa; outline-offset: -2px; }
	.sidebar-reset { margin-top: auto; padding: 10px 0 0; border-top: 1px solid #cbd8e8; flex: 0 0 auto; }
	.sidebar-reset > .sidebar-label { margin-bottom: 4px; }
	.app-content { padding: 0; }
	:global(.app-content .settings-group),
	:global(.app-content .panel),
	.device-info-card,
	.device-hero-card {
		border: 1px solid var(--panel-border);
		border-radius: 8px;
		background: var(--panel-surface);
		box-shadow: none;
	}
	:global(.app-content .settings-group) { min-width: 0; padding: 14px; margin-bottom: 12px; }
	:global(.app-content .settings-group > :last-child) { margin-bottom: 0; }
	:global(.app-content .settings-group h2),
	:global(.app-content .settings-group h3) { font-size: 16px; font-weight: 650; line-height: 1.4; }
	:global(.app-content .grid > .settings-group) { margin-bottom: 12px; }
	.empty-state { border-style: solid; border-radius: 8px; min-height: 360px; }
	.device-info-card, .device-hero-card { border-radius: 8px; }
	:global(.dark) .app-shell { background: #050b18; --panel-border: #24354f; --panel-surface: #101c30; }
	:global(.dark) .app-header {
		background: linear-gradient(105deg, #0b1527, #050c1a);
		border-color: #24354f;
	}
	:global(.dark) .app-header :global(.reset-action-button) { background:#29374a !important; color:#e2efff !important; border-color:#405570 !important; }
	:global(.dark) .brand-icon { color: #9bd7ff; }
	:global(.dark) .app-sidebar { background: #1b2735; }
	:global(.dark) .sidebar-device-card,
	:global(.dark) .sidebar-item { background: transparent; border-color: transparent; }
	:global(.dark) .sidebar-item { color: #d3dfef; }
	:global(.dark) .nav-icon, :global(.dark) .device-status-icon { background: #2a3d53; color: #c6d8ee; }
	:global(.dark) .sidebar-label { color: #9db6d1; }
	:global(.dark) .sidebar-item.active,
	:global(.dark) .sidebar-item.active:not(:disabled):hover {
		background: #20578e;
		border-color: transparent; color: #fff; box-shadow: none;
	}
	:global(.dark) .sidebar-item.active .nav-icon,
	:global(.dark) .sidebar-item.active .nav-subtitle,
	:global(.dark) .sidebar-item.active .firmware-nav-version { color: #bfdbfe; }
	:global(.dark) .sidebar-item.active .nav-icon { background: #1686f5; color: #fff; }
	:global(.dark) .sidebar-item:not(:disabled):hover,
	:global(.dark) .sidebar-device-card:not(:disabled):hover,
	:global(.dark) .sidebar-device-card:focus-visible { background: #13243d; border-color: #365273; color: #bfdbfe; }
	:global(.dark) .sidebar-reset { border-color: #24354f; }
	:global(.dark) .sidebar-reset-button .nav-subtitle { color: #94a3b8; }
	:global(.dark) .empty-state { background: #101a2d; border-color: #283b56; }
	@media (max-height: 760px) and (min-width: 681px) {
		.app-header { min-height: 64px; padding: 10px 18px; }
		.app-sidebar { padding: 10px 8px; }
		.sidebar-device-card { padding: 6px; margin-bottom: 4px; }
		.sidebar-item { padding: 6px; }
		.sidebar-nav { gap: 4px; }
		.nav-title { font-size: 13px; line-height: 1.3; }
		.nav-subtitle { margin-top: 2px; font-size: 10.5px; line-height: 1.35; }
		.sidebar-label-spaced { margin-top: 4px; }
		.sidebar-reset { padding-top: 8px; }
	}
	@media (min-height: 700px) and (max-height: 760px) and (min-width: 681px) {
		.sidebar-item { padding-block: 8px; }
		.sidebar-nav { gap: 6px; }
	}
	@media (max-height: 620px) and (min-width: 681px) {
		.sidebar-label { display: none; }
		.sidebar-nav { gap: 3px; }
		.app-sidebar { padding: 8px 6px; }
		.sidebar-item { padding: 4px 6px; grid-template-columns: 30px minmax(0, 1fr); }
		.nav-icon, .device-status-icon { width: 30px; height: 30px; border-radius: 8px; }
		.device-status-icon { flex-basis: 30px; }
		.nav-title { font-size: 12px; line-height: 1.2; }
		.nav-subtitle { font-size: 10px; line-height: 1.3; }
		.sidebar-device-card { margin-bottom: 2px; }
	}
	@media (min-width: 681px) and (max-width: 820px) {
		.app-header { flex-wrap: nowrap; gap: 10px; }
		.header-title-row { gap: 4px 10px; }
		.header-controls { flex: none; }
		.dao-save-status { white-space: normal; flex: 0 1 auto; }
		.dao-save-status:empty { display: none; }
		.desktop-layout { grid-template-columns: 220px minmax(0, 1fr); gap: 8px; padding: 8px; }
		.sidebar-item { column-gap: 8px; }
	}
	@media (max-width: 680px) {
		.app-shell {
			height: auto;
			max-height: none;
			padding: 12px;
			overflow: visible;
		}
		.app-header {
			align-items: flex-start;
			flex-direction: column;
		}
	.header-title-row {
			flex-wrap: wrap;
		}
		.desktop-layout {
			grid-template-columns: 1fr;
			flex: none;
			overflow: visible;
			padding: 0;
		}
		.app-sidebar {
			position: static;
			height: auto;
			overflow: visible;
		}
		.sidebar-nav {
			display: flex;
			flex-direction: column;
		}
		.sidebar-reset {
			margin-top: 16px;
			padding-top: 0;
		}
		.app-content {
			overflow: visible;
			padding: 0;
		}
		.device-info-grid { grid-template-columns: 1fr; }
		.device-info-heading { align-items: flex-start; }
		.device-info-footer { align-items: flex-start; flex-direction: column; }
	}
</style>
