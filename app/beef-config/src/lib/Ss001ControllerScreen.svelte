<script lang="ts">
  import Ss001NativeSettingsScreen from './ss001-settings/Ss001NativeSettingsScreen.svelte';
  import { onMount } from 'svelte';
  import { Gamepad2, Download, Plug, Unplug } from '@lucide/svelte';
  import { Button } from '$lib/components/ui/button';
  import { tr } from '$lib/types/locale.svelte';
  import {
    decodeSs001Input, isSs001InputCandidate, ss001DeviceLabel, ss001HidFilters,
    type Ss001InputSnapshot
  } from '$lib/types/ss001-hid';
  import {
    isSs001GamepadId, snapshotSs001Gamepad, ss001GamepadSignature,
    type Ss001GamepadSnapshot
  } from '$lib/types/ss001-gamepad';

  let settingsScreen: Ss001NativeSettingsScreen;
  export async function connectSettings() { await settingsScreen?.connect(); }

  type Connection = {
    device: HIDDevice;
    snapshot: Ss001InputSnapshot | null;
    reportsReceived: number;
    lastDisplayAt: number;
    lastCapturedHex: string;
    listener: (event: HIDInputReportEvent) => void;
  };
  type HidRecordedEvent = {
    source: 'webhid';
    name: string;
    vendorId: number;
    productId: number;
    report: Ss001InputSnapshot;
  };
  type GamepadRecordedEvent = {
    source: 'gamepad';
    name: string;
    report: Ss001GamepadSnapshot;
  };
  type RecordedEvent = HidRecordedEvent | GamepadRecordedEvent;
  type DetectedGamepad = { index: number; id: string };

  let connections = $state<Connection[]>([]);
  let recorded = $state<RecordedEvent[]>([]);
  let recording = $state(false);
  let busy = $state(false);
  let status = $state('');
  let error = $state('');
  let disconnected = $state(false);
  let gamepadApiAvailable = $state(false);
  let webHidAvailable = $state(false);
  let gamepads = $state<DetectedGamepad[]>([]);
  let gamepadIndex = $state<number | null>(null);
  let gamepadId = $state('');
  let gamepadSnapshot = $state<Ss001GamepadSnapshot | null>(null);
  let gamepadUpdates = $state(0);
  let autoSelectGamepad = true;
  let gamepadListSignature = '';
  let lastGamepadSignature = '';

  function stopGamepadMonitoring(): void {
    gamepadIndex = null;
    gamepadId = '';
    gamepadSnapshot = null;
    gamepadUpdates = 0;
    lastGamepadSignature = '';
  }

  function selectGamepad(index: number): void {
    const device = navigator.getGamepads?.()[index];
    if (!device?.connected) return;
    stopGamepadMonitoring();
    gamepadIndex = index;
    gamepadId = device.id;
    autoSelectGamepad = true;
    error = '';
    status = tr('ゲームパッド入力の監視を開始しました。ボタンやターンテーブルを動かしてください。',
      'Gamepad monitoring started. Press buttons or move the turntable.');
    pollGamepads();
  }

  function pollGamepads(): void {
    if (typeof navigator.getGamepads !== 'function') return;
    let devices: Gamepad[];
    try { devices = Array.from(navigator.getGamepads()).filter((g): g is Gamepad => !!g?.connected); }
    catch { return; }
    const listSignature = devices.map(g => `${g.index}:${g.id}`).join('|');
    if (listSignature !== gamepadListSignature) {
      gamepadListSignature = listSignature;
      gamepads = devices.map(g => ({ index: g.index, id: g.id }));
    }
    if (gamepadIndex === null && autoSelectGamepad && connections.length === 0) {
      const stockSs001 = devices.find(g => isSs001GamepadId(g.id));
      if (stockSs001) { selectGamepad(stockSs001.index); return; }
    }
    if (gamepadIndex === null) return;
    const device = devices.find(g => g.index === gamepadIndex && g.id === gamepadId);
    if (!device) {
      stopGamepadMonitoring();
      disconnected = true;
      status = tr('ゲームパッドが切断されました。', 'Gamepad disconnected.');
      return;
    }
    const snapshot = snapshotSs001Gamepad(device);
    const signature = ss001GamepadSignature(snapshot);
    if (signature === lastGamepadSignature) return;
    lastGamepadSignature = signature;
    gamepadSnapshot = snapshot;
    gamepadUpdates++;
    if (recording && recorded.length < 1500) {
      recorded = [...recorded, { source: 'gamepad', name: device.id, report: snapshot }];
      if (recorded.length >= 1500) recording = false;
    }
  }

  function onReport(device: HIDDevice, event: HIDInputReportEvent): void {
    const connection = connections.find(c => c.device === device);
    if (!connection) return;
    const snapshot = decodeSs001Input(device.collections, event.reportId, event.data);
    connection.reportsReceived++;
    if (recording) {
      // Keep transitions, not an unbounded 1000 Hz stream.
      const signature = `${event.reportId}:${snapshot.bytes.join(',')}`;
      if (signature !== connection.lastCapturedHex && recorded.length < 1500) {
        connection.lastCapturedHex = signature;
        recorded = [...recorded, {
          source: 'webhid',
          name: device.productName, vendorId: device.vendorId,
          productId: device.productId, report: snapshot
        }];
      }
      if (recorded.length >= 1500) recording = false;
    }
    // USB polling can run at 1 ms; limit UI redraws to around 25 fps.
    const now = Date.now();
    if (now - connection.lastDisplayAt >= 40 || connection.snapshot === null) {
      connection.snapshot = snapshot;
      connection.lastDisplayAt = now;
    }
  }

  async function attach(device: HIDDevice): Promise<void> {
    if (!isSs001InputCandidate(device) || connections.some(c => c.device === device)) return;
    if (!device.opened) await device.open();
    const listener = (event: HIDInputReportEvent) => onReport(device, event);
    const connection: Connection = {
      device, snapshot: null, reportsReceived: 0,
      lastDisplayAt: 0, lastCapturedHex: '', listener
    };
    connections = [...connections, connection];
    device.addEventListener('inputreport', listener);
  }

  async function attachDevices(devices: HIDDevice[]): Promise<void> {
    let connected = 0;
    const failures: string[] = [];
    for (const device of devices) {
      if (!isSs001InputCandidate(device)) continue;
      if (connections.some(c => c.device === device)) continue;
      try { await attach(device); connected++; }
      catch (err) { failures.push(`${ss001DeviceLabel(device)}: ${String(err)}`); }
    }
    if (connected) {
      status = tr(`HID入力インターフェースを${connected}件接続しました。`, `Connected ${connected} HID input interface(s).`);
    }
    if (failures.length) error = failures.join('\n');
    if (!connected && !failures.length && connections.length === 0) {
      status = tr('対応するSS001入力インターフェースが見つかりませんでした。接続モードを確認してください。',
        'No matching SS001 input interface found. Check the controller USB mode.');
    }
  }

  async function openAuthorized(): Promise<void> {
    if (busy || !('hid' in navigator)) return;
    busy = true;
    error = '';
    try { await attachDevices(await navigator.hid.getDevices()); }
    catch (err) { error = String(err); }
    finally { busy = false; }
  }

  async function chooseDevice(): Promise<void> {
    if (busy || !('hid' in navigator)) return;
    busy = true;
    error = '';
    status = '';
    try {
      // This call must directly follow the click for WebHID user activation.
      const chosen = await navigator.hid.requestDevice({ filters: ss001HidFilters });
      if (chosen.length) await attachDevices(chosen);
      else status = tr('選択がキャンセルされました。', 'Device selection cancelled.');
    } catch (err) {
      error = `${tr('USB HID接続に失敗しました', 'USB HID connection failed')}: ${String(err)}`;
    } finally { busy = false; }
  }

  async function detach(device: HIDDevice): Promise<void> {
    const connection = connections.find(c => c.device === device);
    if (!connection) return;
    device.removeEventListener('inputreport', connection.listener);
    connections = connections.filter(c => c.device !== device);
    try { if (device.opened) await device.close(); } catch { /* Already unplugged. */ }
  }

  async function disconnectAll(): Promise<void> {
    autoSelectGamepad = false;
    stopGamepadMonitoring();
    for (const connection of [...connections]) await detach(connection.device);
    status = tr('切断しました。', 'Disconnected.');
  }

  function exportCapture(): void {
    const payload = {
      format: 'beef-ss001-input-capture-v2',
      note: 'USB identity is shared with other controllers; firmware version is not authenticated.',
      devices: connections.map(c => ({
        productName: c.device.productName,
        vendorId: c.device.vendorId,
        productId: c.device.productId,
        collections: c.device.collections,
        latest: c.snapshot
      })),
      gamepad: gamepadIndex === null ? null : {
        index: gamepadIndex, id: gamepadId, latest: gamepadSnapshot,
        note: 'Gamepad API values are OS/browser processed, not raw USB HID bytes.'
      },
      events: recorded
    };
    const url = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'SS001-HID-capture.json';
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 3000);
  }

  function onHidDisconnect(event: HIDConnectionEvent): void {
    if (connections.some(c => c.device === event.device)) {
      void detach(event.device);
      disconnected = true;
      status = tr('USBが切断されました。', 'USB device disconnected.');
    }
  }

  onMount(() => {
    gamepadApiAvailable = typeof navigator.getGamepads === 'function';
    webHidAvailable = 'hid' in navigator;
    navigator.hid?.addEventListener('disconnect', onHidDisconnect);
    const onGamepadChange = () => pollGamepads();
    window.addEventListener('gamepadconnected', onGamepadChange);
    window.addEventListener('gamepaddisconnected', onGamepadChange);
    const timer = window.setInterval(pollGamepads, 40);
    pollGamepads();
    void openAuthorized();
    return () => {
      window.clearInterval(timer);
      window.removeEventListener('gamepadconnected', onGamepadChange);
      window.removeEventListener('gamepaddisconnected', onGamepadChange);
      navigator.hid?.removeEventListener('disconnect', onHidDisconnect);
      void disconnectAll();
    };
  });
</script>

<Ss001NativeSettingsScreen bind:this={settingsScreen} />

<div class="space-y-5" id="ss001-input-monitor">
  <div class="flex flex-wrap items-center justify-between gap-3">
    <h2 class="icon-panel-heading text-xl font-bold"><Gamepad2 size={25} />{tr('DAO SS001 コントローラー', 'DAO SS001 Controller')}</h2>
    <span class="text-sm text-muted-foreground">{connections.length + (gamepadIndex === null ? 0 : 1)} {tr('入力接続中', 'input connection(s)')}</span>
  </div>

  <p class="text-sm text-muted-foreground">
    {tr('純正SS001 V1.23の入力を読み取ります。ファーム書換えは不要です。WebHIDが使えない場合はWindowsのゲームパッド入力で監視します。上部の接続ボタンは選択中のコントローラー用です。',
      'Reads stock SS001 V1.23 input without reflashing. Windows Gamepad input is available when WebHID is blocked. The top Connect button uses the selected controller.')}
  </p>

  <div class="settings-group space-y-3">
    <div class="flex flex-wrap gap-2">
      <Button variant="outline" class="reset-action-button" disabled={busy} onclick={chooseDevice}><Plug size={17} />{tr('DAOコンを接続', 'Connect DAO controller')}</Button>
      <Button variant="outline" disabled={busy} onclick={openAuthorized}>{tr('認識済みを再検索', 'Scan authorized devices')}</Button>
      <Button variant="outline" onclick={() => { autoSelectGamepad = true; pollGamepads(); }}>{tr('ゲームパッド再検出', 'Scan gamepads')}</Button>
      <Button variant="outline" disabled={(!connections.length && gamepadIndex === null) || busy} onclick={disconnectAll}><Unplug size={17} />{tr('切断', 'Disconnect')}</Button>
    </div>
    {#if !connections.length && gamepadIndex === null}
      <p class="text-sm text-muted-foreground">
        {tr('DAOコンのボタンを一度押し、「ゲームパッド再検出」を押してください。候補が出たら「監視」を押します。WebHIDを利用する場合は「DAOコンを接続」を押してください。',
          'Press a button on the DAO controller, then Scan gamepads. Select Monitor when a device appears. Use Connect DAO controller for WebHID.')}
      </p>
    {/if}
    <p class="text-xs text-muted-foreground">
      {tr(`Windows Gamepad API: ${gamepadApiAvailable ? '利用可能' : '利用不可'} · 検出 ${gamepads.length} 件 · WebHID: ${webHidAvailable ? '利用可能' : '利用不可'}`,
        `Windows Gamepad API: ${gamepadApiAvailable ? 'available' : 'unavailable'} · ${gamepads.length} detected · WebHID: ${webHidAvailable ? 'available' : 'unavailable'}`)}
    </p>
    {#if gamepads.length}
      <div class="space-y-2">
        {#each gamepads as pad (pad.index)}
          <div class="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border p-2">
            <span class="text-xs break-all">#{pad.index} {pad.id} {isSs001GamepadId(pad.id) ? tr('（SS001 USB ID一致）', '(SS001 USB ID match)') : ''}</span>
            <Button variant="outline" size="sm" onclick={() => selectGamepad(pad.index)} disabled={gamepadIndex === pad.index}>
              {gamepadIndex === pad.index ? tr('監視中', 'Monitoring') : tr('監視', 'Monitor')}
            </Button>
          </div>
        {/each}
      </div>
    {/if}
    {#if status}<p role="status" class="text-sm">{status}</p>{/if}
    {#if error}<p role="alert" class="text-sm text-destructive whitespace-pre-wrap">{error}</p>{/if}
    {#if disconnected && !connections.length}<p class="text-sm text-muted-foreground">{tr('再接続する場合は接続ボタンを押してください。', 'Press Connect to reconnect.')}</p>{/if}
  </div>

  {#if gamepadIndex !== null}
    <div class="settings-group space-y-3">
      <div class="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 class="font-semibold">{tr('Windows ゲームパッド入力', 'Windows Gamepad input')} #{gamepadIndex}</h3>
          <p class="text-xs text-muted-foreground break-all">{gamepadId}</p>
          <p class="text-xs text-muted-foreground">{tr('入力変化', 'Input changes')}: {gamepadUpdates.toLocaleString()} · {tr('OS処理済み値（USB生データではありません）', 'OS-processed values (not raw USB bytes)')}</p>
        </div>
        <Button variant="outline" size="sm" onclick={() => { autoSelectGamepad = false; stopGamepadMonitoring(); }}>{tr('監視停止', 'Stop monitoring')}</Button>
      </div>
      {#if gamepadSnapshot}
        <p class="text-xs text-muted-foreground">{tr('最終入力', 'Last input')}: {new Date(gamepadSnapshot.timestamp).toLocaleTimeString()}</p>
        {#if gamepadSnapshot.buttons.length}
          <div class="flex flex-wrap gap-2" aria-label={tr('ゲームパッドボタン', 'Gamepad buttons')}>
            {#each gamepadSnapshot.buttons as value, i (i)}
              <span class:pressed={value > 0.5} class="ss001-button">B{i + 1}: {value}</span>
            {/each}
          </div>
        {/if}
        {#if gamepadSnapshot.axes.length}
          <div class="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4">
            {#each gamepadSnapshot.axes as axis, i (i)}
              <div class="rounded-lg border border-border p-3">
                <div class="text-xs text-muted-foreground">Axis {i + 1}</div>
                <div class="font-mono text-lg font-semibold">{axis}</div>
              </div>
            {/each}
          </div>
        {/if}
      {:else}
        <p class="text-sm text-muted-foreground">{tr('入力待機中です。DAOコンを操作してください。', 'Waiting for controller input.')}</p>
      {/if}
    </div>
  {/if}

  {#each connections as connection (connection.device)}
    <div class="settings-group space-y-3">
      <div class="flex flex-wrap justify-between items-start gap-2">
        <div>
          <h3 class="font-semibold">{ss001DeviceLabel(connection.device)}</h3>
          <p class="text-xs text-muted-foreground">{tr('受信レポート', 'Reports received')}: {connection.reportsReceived.toLocaleString()}</p>
        </div>
        <Button variant="outline" size="sm" onclick={() => detach(connection.device)}>{tr('切断', 'Disconnect')}</Button>
      </div>
      {#if connection.snapshot}
        <div class="flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
          <span>Report ID: {connection.snapshot.reportId}</span>
          <span>{tr('受信時刻', 'Received')}: {new Date(connection.snapshot.timestamp).toLocaleTimeString()}</span>
          <span>{connection.snapshot.bytes.length} bytes</span>
        </div>
        {#if connection.snapshot.fields.some(f => f.type === 'button')}
          <div class="flex flex-wrap gap-2" aria-label={tr('HIDボタン状態', 'HID button states')}>
            {#each connection.snapshot.fields.filter(f => f.type === 'button') as field (field.key)}
              <span class:pressed={field.value !== 0} class="ss001-button">{field.label}</span>
            {/each}
          </div>
        {/if}
        {#if connection.snapshot.fields.some(f => f.type === 'axis' || f.type === 'hat')}
          <div class="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4">
            {#each connection.snapshot.fields.filter(f => f.type === 'axis' || f.type === 'hat') as field (field.key)}
              <div class="rounded-lg border border-border p-3">
                <div class="text-xs text-muted-foreground">{field.label}</div>
                <div class="font-mono text-lg font-semibold">{field.value}</div>
              </div>
            {/each}
          </div>
        {/if}
        <div class="text-xs text-muted-foreground">{tr('生データ（16進数）', 'Raw bytes (hex)')}</div>
        <code class="block break-all rounded-lg bg-muted p-3 font-mono text-xs">{connection.snapshot.bytes.map(b => b.toString(16).padStart(2, '0').toUpperCase()).join(' ')}</code>
        {#if !connection.snapshot.fields.length}
          <p class="text-sm text-muted-foreground">{tr('このHIDレポートに名称付きのボタン・軸がないため、上記の生データを表示しています。', 'The HID report has no labeled buttons or axes; raw bytes are shown above.')}</p>
        {/if}
      {:else}
        <p class="text-sm text-muted-foreground">{tr('入力待機中。ボタンやターンテーブルを動かしてください。', 'Waiting for input. Press a button or move the turntable.')}</p>
      {/if}
    </div>
  {/each}

  <div class="settings-group space-y-3">
    <h3 class="font-semibold">{tr('HID入力ログ（解析用）', 'HID input capture')}</h3>
    <p class="text-sm text-muted-foreground">
      {tr('記録開始後、B1～B7とターンテーブルを順番に操作し、JSONを保存できます。WebHIDではUSB生データ、ゲームパッドではOS処理後のボタン・軸を記録します（最大1500変化）。',
        'Record buttons and turntable movements and save JSON. WebHID captures raw reports; Gamepad API captures processed buttons and axes (up to 1500 changes).')}
    </p>
    <div class="flex flex-wrap items-center gap-2">
      <Button variant="outline" onclick={() => { recording = !recording; if (recording) { connections.forEach(c => c.lastCapturedHex = ''); lastGamepadSignature = ''; } }} disabled={!connections.length && gamepadIndex === null}>
        {recording ? tr('記録停止', 'Stop recording') : tr('記録開始', 'Start recording')}
      </Button>
      <Button variant="outline" onclick={() => { recorded = []; connections.forEach(c => c.lastCapturedHex = ''); lastGamepadSignature = ''; }}>{tr('ログ消去', 'Clear log')}</Button>
      <Button variant="outline" onclick={exportCapture} disabled={!connections.length && gamepadIndex === null && !recorded.length}><Download size={17} />JSON {tr('保存', 'Save')}</Button>
      <span class="text-xs text-muted-foreground">{recorded.length} / 1500</span>
    </div>
  </div>
  <p class="text-sm text-muted-foreground">
    {tr('現在は入力監視に対応しています。SS001純正ファームの設定書込コマンドは検証できていないため、LED・感度・キーバインドの変更操作は行いません。',
      'Input monitoring is supported. SS001 firmware settings write commands are not yet verified, so LED, sensitivity, and key binding changes are disabled.')}
  </p>
</div>

<style>
  .ss001-button {
    padding: 7px 11px;
    border: 1px solid var(--border);
    border-radius: 8px;
    font-size: 12px;
    background: var(--muted);
    color: var(--muted-foreground);
  }
  .ss001-button.pressed {
    color: white;
    background: #2563eb;
    border-color: #2563eb;
    font-weight: 700;
  }
</style>
