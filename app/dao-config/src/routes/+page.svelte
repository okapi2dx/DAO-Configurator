<script lang="ts">
  import { onMount } from 'svelte';
  import { Cpu, Monitor, Settings2 } from '@lucide/svelte';
  import { Button } from '$lib/components/ui/button';
  import ConfigScreen from '$lib/ConfigScreen.svelte';
  import Ss001FirmwareScreen from '$lib/Ss001FirmwareScreen.svelte';
  import LanguageSelect from '$lib/LanguageSelect.svelte';
  import LightDarkModeToggle from '$lib/LightDarkModeToggle.svelte';
  import { initializeLocale, tr } from '$lib/types/locale.svelte';

  type ConnectionStatus = 'connecting' | 'connected' | 'disconnected' | 'saving';
  let configScreen = $state<ConfigScreen>();
  let activeTab = $state<'settings' | 'firmware'>('settings');
  let connectionStatus = $state<ConnectionStatus>('disconnected');
  let statusMessage = $state('');
  let appVersion = $state('');

  onMount(async () => {
    initializeLocale();
    appVersion = await window.daoNative?.getVersion() ?? '';
  });

  async function connectSs001(): Promise<void> {
    await configScreen?.connectSs001();
  }
</script>

<svelte:head>
  <title>DAO Configurator</title>
</svelte:head>

<main class="app-shell">
  <header class="app-header">
    <div class="brand">
      <span class="brand-icon" aria-hidden="true"><Monitor size={27} /></span>
      <div>
        <h1>DAO Configurator</h1>
        <p>DAO SS001 · IIDX Entry Model {#if appVersion}<span>V{appVersion}</span>{/if}</p>
      </div>
    </div>
    <div class="header-actions">
      <Button variant="outline" class="connect-button" onclick={connectSs001} disabled={connectionStatus === 'connecting' || connectionStatus === 'saving'}>
        {connectionStatus === 'connecting'
          ? tr('接続中…', 'Connecting…')
          : connectionStatus === 'saving'
            ? tr('反映中…', 'Applying…')
            : connectionStatus === 'connected'
              ? tr('再読込', 'Reload')
              : tr('接続', 'Connect')}
      </Button>
      <LanguageSelect />
      <LightDarkModeToggle />
    </div>
  </header>

  <div class="app-layout">
    <aside class="app-sidebar">
      <div class="device-card">
        <span class:connected={connectionStatus === 'connected' || connectionStatus === 'saving'} class="status-dot"></span>
        <div>
          <strong>DAO SS001</strong>
          <span>IIDX Entry Model</span>
        </div>
      </div>

      <nav class="sidebar-nav" aria-label={tr('メインメニュー', 'Main menu')}>
        <button class:active={activeTab === 'settings'} onclick={() => activeTab = 'settings'} type="button">
          <Settings2 size={20} />
          <span>{tr('入力設定', 'Input Settings')}</span>
        </button>
        <button class:active={activeTab === 'firmware'} onclick={() => activeTab = 'firmware'} type="button">
          <Cpu size={20} />
          <span>{tr('ファームウェア', 'Firmware')}</span>
        </button>
      </nav>

      <div class="sidebar-status">
        {connectionStatus === 'connected'
          ? tr('コントローラーに接続しています。', 'Controller connected.')
          : connectionStatus === 'saving'
            ? tr('設定を本体に反映しています。', 'Applying settings to the controller.')
            : connectionStatus === 'connecting'
              ? tr('コントローラーを確認しています。', 'Checking the controller.')
              : tr('接続ボタンから本体の設定を読み込めます。', 'Use Connect to read the controller settings.')}
      </div>
    </aside>

    <section class="app-content">
      <div style:display={activeTab === 'settings' ? 'block' : 'none'}>
        <ConfigScreen bind:this={configScreen} bind:connectionStatus bind:statusMessage active={activeTab === 'settings'} />
      </div>
      {#if activeTab === 'firmware'}
        <Ss001FirmwareScreen />
      {/if}
    </section>
  </div>
</main>

<style>
  .app-shell { min-height: 100dvh; display: flex; flex-direction: column; background: var(--background); }
  .app-header { min-height: 82px; display: flex; align-items: center; justify-content: space-between; gap: 18px; padding: 14px 24px; border-bottom: 1px solid var(--border); background: var(--card); }
  .brand { display: flex; align-items: center; gap: 12px; min-width: 0; }
  .brand-icon { display: grid; place-items: center; width: 44px; height: 44px; border-radius: 12px; background: #dbeafe; color: #1d4ed8; }
  .brand h1 { font-size: 21px; font-weight: 850; letter-spacing: -.025em; }
  .brand p { color: var(--muted-foreground); font-size: 12px; }
  .brand p span { margin-left: 8px; }
  .header-actions { display: flex; align-items: center; gap: 12px; }
  .connect-button, .action-button { background: #fff !important; color: #172033 !important; border: 1px solid #cbd5e1 !important; }
  .connect-button:hover, .action-button:hover { border-color: #60a5fa !important; background: #eff6ff !important; }
  .app-layout { display: grid; grid-template-columns: 250px minmax(0, 1fr); gap: 14px; flex: 1; min-height: 0; padding: 14px; }
  .app-sidebar { display: flex; flex-direction: column; gap: 14px; min-height: 0; padding: 14px; border-radius: 14px; background: var(--card); border: 1px solid var(--border); }
  .device-card { display: flex; align-items: center; gap: 12px; padding: 12px; border: 1px solid var(--border); border-radius: 12px; }
  .device-card strong, .device-card span:not(.status-dot) { display: block; }
  .device-card strong { font-size: 14px; }
  .device-card div span { color: var(--muted-foreground); font-size: 11px; }
  .status-dot { width: 10px; height: 10px; flex: 0 0 auto; border-radius: 50%; background: #94a3b8; }
  .status-dot.connected { background: #16a34a; }
  .sidebar-nav { display: grid; gap: 6px; }
  .sidebar-nav button { display: flex; align-items: center; gap: 11px; padding: 11px 12px; border: 1px solid transparent; border-radius: 10px; color: var(--foreground); text-align: left; }
  .sidebar-nav button:hover { background: #eff6ff; color: #1d4ed8; }
  .sidebar-nav button.active { background: #2563ae; color: #fff; }
  .sidebar-status { margin-top: auto; padding: 10px; color: var(--muted-foreground); font-size: 11px; line-height: 1.6; }
  .app-content { min-width: 0; min-height: 0; overflow: auto; }
  @media (max-width: 760px) {
    .app-header { align-items: flex-start; flex-direction: column; }
    .header-actions { width: 100%; flex-wrap: wrap; }
    .app-layout { grid-template-columns: 1fr; }
    .app-sidebar { min-height: auto; }
    .sidebar-status { margin-top: 0; }
  }
</style>
