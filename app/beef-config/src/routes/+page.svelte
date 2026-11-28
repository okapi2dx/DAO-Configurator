<script lang="ts">
	import HeadingIcon from '$lib/HeadingIcon.svelte';
	import { onMount, tick } from 'svelte';
	import { Settings, Sun, Keyboard, Gamepad2, Activity, Cpu, RotateCcw, Monitor } from '@lucide/svelte';

	import { Alert, AlertDescription, AlertTitle } from '$lib/components/ui/alert';
	import * as AlertDialog from '$lib/components/ui/alert-dialog/index.js';
	import { Button } from '$lib/components/ui/button';
	import { Skeleton } from '$lib/components/ui/skeleton';

	import ConfigScreen from '$lib/ConfigScreen.svelte';
	import UsbModeSwitch from '$lib/UsbModeSwitch.svelte';
	import ButtonComboHelp from '$lib/ButtonComboHelp.svelte';
	import FirmwareScreen from '$lib/FirmwareScreen.svelte';
	import NativeFirmwareScreen from '$lib/NativeFirmwareScreen.svelte';
	import Rp2354bFirmwareScreen from '$lib/Rp2354bFirmwareScreen.svelte';
	import Ss001FirmwareScreen from '$lib/Ss001FirmwareScreen.svelte';
	import LightDarkModeToggle from '$lib//LightDarkModeToggle.svelte';
	import LanguageSelect from '$lib/LanguageSelect.svelte';
	import { initializeLocale, tr } from '$lib/types/locale.svelte';
	import { formatDisplayVersion } from '$lib/types/version';
	import { Command, prepareSettingsDisconnect, readBoardInfo, readFirmwareInfo, sendCommand, waitForReconnection, type FirmwareInfo } from '$lib/types/hid';
	import { isRp2354bBoard, RP2354B_BEEF_PRODUCT_ID, RP2354B_BEEF_VENDOR_ID } from '$lib/types/board';

	import { connectDevice, reconnectDevice, reconnectDfuDevice, onDisconnect, appState } from '$lib/types/state.svelte';

	const Tab = {
		Config: 'config',
		DeviceInfo: 'device-info',
		Firmware: 'dfu'
	} as const;

	let controllerTarget = $state<'beef' | 'ss001'>('ss001');
	let configScreen = $state<ConfigScreen>();
	let daoStatus = $state<'connecting' | 'connected' | 'disconnected' | 'saving'>('disconnected');
	let daoMessage = $state('');
	let daoConnected = $derived(daoStatus === 'connected' || daoStatus === 'saving');
	async function connectSelectedController() {
		if (controllerTarget === 'ss001') { activeTab = Tab.Config; settingsSection = 'input'; await tick(); await configScreen?.connectSs001(); return; }
		if (appState.device) await reconnectDevice();
		else if (appState.dfuReconnectAvailable) await reconnectDfuDevice();
		else await connectDevice();
	}
	async function selectController() {
		if (controllerTarget === 'ss001') { await onDisconnect(); firmwareTarget = 'ss001'; activeTab = Tab.Config; settingsSection = 'input'; }
		else { daoStatus = 'disconnected'; firmwareTarget = 'auto'; activeTab = Tab.DeviceInfo; }
	}
	let usbMode = $state<0 | 1 | null>(null);
	let boardConnected = $derived(controllerTarget === 'ss001' ? daoConnected : !!appState.device || usbMode !== null);
	async function prepareUsbModeSwitch() { await prepareSettingsDisconnect(); await onDisconnect(); }
	async function finishBeefboardSwitch(device: HIDDevice) {
		try { await waitForReconnection(8000, { vendorId: device.vendorId, productId: device.productId }); }
		catch { appState.error = tr('モードは切り替わりました。上部の接続ボタンで設定を読み込んでください。', 'Mode switched. Use Connect to load settings.'); }
	}
	let browserSupported = $state(false);
	let activeTab = $state<string>(Tab.DeviceInfo);
	let settingsSection = $state('input');
	let loading = $state(true);
	let nativeFlash = $state(false);
	let appVersion = $state('');
	let updateInfo = $state<Awaited<ReturnType<NonNullable<Window['beefNative']>['checkForUpdates']>>>(null);
	let firmwareUpdate = $state<Awaited<ReturnType<NonNullable<Window['beefNative']>['checkForFirmwareUpdates']>>>(null);
	let firmwareInfo = $state<FirmwareInfo | null>(null);
	let resetDialogOpen = $state(false);
	let firmwareTarget = $state<'auto' | 'rp2354b' | 'at90' | 'ss001'>('ss001');
	let lastAutoFirmwareTarget = $state<'rp2354b' | 'at90'>('at90');
	let lastConnectedDevice: HIDDevice | null = null;

	onMount(async () => {
		initializeLocale();
		nativeFlash = !!window.beefNative;
		checkBrowserSupport();
		loading = false;
		if (window.beefNative) {
			appVersion = await window.beefNative.getVersion();
			// DAO edition does not offer upstream Beef Board updates.
		}
	});

	function checkBrowserSupport(): void {
		browserSupported = !!window.beefNative || ('hid' in navigator && 'usb' in navigator);
	}

	function controllerDisplayName(device: HIDDevice | null): string {
		if (!device) return 'BEEF BOARD';
		if (device.vendorId === 0x1ccf && device.productId === 0x1018) return 'IIDX Entry Model';
		if (device.vendorId === 0x1ccf && device.productId === 0x8048) return 'IIDX Premium Model';
		return device.productName || 'BEEF BOARD';
	}

	function connectedDeviceLabel(device: HIDDevice | null): string {
		const controller = controllerDisplayName(device);
		return appState.boardInfo ? `${controller} · ${appState.boardInfo.mcu}` : controller;
	}

	function deviceSerialNumber(device: HIDDevice): string | null {
		return (device as HIDDevice & { serialNumber?: string }).serialNumber ?? null;
	}

	async function resetConfiguration(): Promise<void> {
		if (appState.connecting) return;
		const deviceBeforeReset = appState.device;
		const reconnectIdentities = deviceBeforeReset
			? [
				{ vendorId: deviceBeforeReset.vendorId, productId: deviceBeforeReset.productId },
				// ResetConfig restores controller mode to Default. When the board is
				// currently using an IIDX VID/PID, Board Info can be unavailable on
				// Windows, so appState.boardInfo may have fallen back to AT90 even for
				// an RP2354B. Accept both supported default identities after reset.
				{ vendorId: 0xfeed, productId: 0x0000 },
				{ vendorId: RP2354B_BEEF_VENDOR_ID, productId: RP2354B_BEEF_PRODUCT_ID }
			]
			: undefined;
		// Dismiss the confirmation immediately; USB reset/re-enumeration can take
		// several seconds and must not keep the modal open while it completes.
		resetDialogOpen = false;
		appState.connecting = true;
		appState.error = undefined;
		try {
			try {
				await sendCommand(Command.ResetConfig);
			} catch {
				// Reset reboots USB immediately; the report can reject after the
				// board has already accepted the command. Still wait for it to return.
			}
			await waitForReconnection(20000, reconnectIdentities, deviceBeforeReset);
		} catch (err) {
			appState.error = `${tr('初期化後に基板へ再接続できませんでした', 'Could not reconnect to the board after reset')}: ${err}`;
		} finally {
			appState.connecting = false;
			resetDialogOpen = false;
		}
	}

	$effect(() => {
		const device = appState.device;
		if (device && device !== lastConnectedDevice) activeTab = Tab.DeviceInfo;
		lastConnectedDevice = device;
	});

	$effect(() => {
		const device = appState.device;
		if (!device) return;

		// Keep the RP2354B target selected while ROM BOOTSEL temporarily removes
		// the normal HID device.
		lastAutoFirmwareTarget = isRp2354bBoard(appState.boardInfo) ||
			(device.vendorId === RP2354B_BEEF_VENDOR_ID && device.productId === RP2354B_BEEF_PRODUCT_ID)
				? 'rp2354b'
				: 'at90';
	});

	function useRp2354bFirmware(): boolean {
		const device = appState.device;
		if (isRp2354bBoard(appState.boardInfo) ||
			(device?.vendorId === RP2354B_BEEF_VENDOR_ID && device.productId === RP2354B_BEEF_PRODUCT_ID)) return true;
		if (firmwareTarget === 'rp2354b') return true;
		return !device && firmwareTarget === 'auto' && lastAutoFirmwareTarget === 'rp2354b';
	}

	$effect(() => {
		const current = appState.device;
		if (!current) {
			firmwareInfo = null;
			return;
		}
		firmwareInfo = null;
		void readFirmwareInfo().then((info) => {
			if (appState.device === current) firmwareInfo = info;
		}).catch(() => {
			if (appState.device === current) firmwareInfo = null;
		});
	});
    $effect(() => {
        const device = appState.device;
        const version = firmwareInfo?.version;
        const boardInfo = appState.boardInfo;
        firmwareUpdate = null;
        if (!device || !version || !boardInfo || !window.beefNative?.checkForFirmwareUpdates) return;
        const board = isRp2354bBoard(boardInfo) ? 'rp2354b' : 'at90';
        let cancelled = false;
        void window.beefNative.checkForFirmwareUpdates(board, version).then(result => {
            if (!cancelled && appState.device === device) firmwareUpdate = result;
        }).catch(() => {});
        return () => { cancelled = true; };
    });
</script>

<main class="app-shell">
	<title>Beef Board Configurator</title>
	<div class="app-header">
		<div class="header-title-row">
			<span class="brand-icon" aria-hidden="true"><Monitor size={28} strokeWidth={1.8} /></span>
			<h1 class="flex items-baseline gap-2 text-2xl font-bold">
				<span>Beef Board Configurator</span>{#if appVersion}<span class="text-base font-semibold text-muted-foreground">{formatDisplayVersion(appVersion)}</span>{/if}
			</h1>
			<Button
				variant="outline"
				class="reset-action-button"
				onclick={connectSelectedController}
				disabled={controllerTarget === 'ss001' ? daoStatus === 'connecting' || daoStatus === 'saving' : appState.disableConfigTab || appState.connecting}
			>
				{#if controllerTarget === 'ss001' ? daoStatus === 'connecting' : appState.connecting}
					{tr('接続中…', 'Connecting…')}
				{:else if controllerTarget === 'ss001' ? daoConnected : appState.device || appState.dfuReconnectAvailable}
					{tr('再接続', 'Reconnect')}
				{:else}
					{tr('接続', 'Connect')}
				{/if}
			</Button>
			{#if controllerTarget === 'ss001'}
				<span class="dao-save-status text-muted-foreground" role="status">{daoStatus === 'saving' ? tr('本体に反映中…', 'Applying to the controller…') : daoMessage}</span>
			{/if}
		</div>
		<div class="header-controls">
			<LanguageSelect />
			<LightDarkModeToggle />
		</div>
	</div>
	{#if updateInfo?.updateAvailable}
		<Alert class="mb-4">
			<AlertTitle>{tr('アップデートがあります', 'Update available')}</AlertTitle>
			<AlertDescription class="flex flex-wrap items-center justify-between gap-3">
				<span>{tr(`最新版 ${updateInfo.latestVersion} が利用できます。`, `Version ${updateInfo.latestVersion} is available.`)}</span>
				<Button variant="outline" size="sm" onclick={() => window.beefNative?.openUpdate(updateInfo!.releaseUrl)}>
					{tr('Releaseを開く', 'Open Release')}
				</Button>
			</AlertDescription>
		</Alert>
	{/if}

    {#if appState.device && firmwareUpdate?.updateAvailable}
        <Alert class="mb-4" data-testid="firmware-update-notice">
            <AlertTitle>{tr('新しいファームウェアがあります', 'New firmware available')}</AlertTitle>
            <AlertDescription class="flex flex-wrap items-center justify-between gap-3">
                <span>{firmwareUpdate.board === 'rp2354b' ? 'RP2354B' : 'AT90USB1286'} · {formatDisplayVersion(firmwareUpdate.currentVersion)} → {formatDisplayVersion(firmwareUpdate.latestVersion)}</span>
                <div class="flex gap-2">
                    <Button variant="outline" size="sm" onclick={() => { firmwareTarget = firmwareUpdate!.board; activeTab = Tab.Firmware; }}>{tr('更新方法を確認', 'How to update')}</Button>
                    <Button variant="outline" size="sm" onclick={() => window.beefNative?.openUpdate(firmwareUpdate!.releaseUrl)}>{tr('Releaseを開く', 'Open Release')}</Button>
                </div>
            </AlertDescription>
        </Alert>
    {/if}
	{#if loading}
		<Skeleton class="h-10" />
	{:else if !browserSupported}
		<Alert variant="destructive">
			<AlertTitle>Browser Not Supported</AlertTitle>
			<AlertDescription>
				WebHID/WebUSB is not supported in this browser. Please use a compatible browser like Chrome
				or Edge.
			</AlertDescription>
		</Alert>
	{:else}
		<div class="desktop-layout">
			<aside class="app-sidebar sidebar-icon-style">
				<div class="sidebar-label">{tr('デバイス', 'DEVICE')}</div>
				<button
					class:active={activeTab === Tab.DeviceInfo}
					class="sidebar-device-card"
					type="button"
					aria-label={tr('ボード情報を表示', 'Show board information')}
					aria-current={activeTab === Tab.DeviceInfo ? 'page' : undefined}
					onclick={() => { activeTab = Tab.DeviceInfo; }}
				>
					<div class="device-status-row">
						<span class="device-status-icon" aria-hidden="true"><span class:connected={boardConnected} class="status-dot"></span></span>
						<div>
							<div class="status-title">{controllerTarget === 'ss001' ? 'DAO SS001' : usbMode !== null ? 'Beefboard' : tr('ボード', 'Board')}</div>
							<div class="status-subtitle">{controllerTarget === 'ss001' ? (daoConnected ? 'IIDX Entry Model' : tr('未接続', 'Disconnected')) : appState.device ? connectedDeviceLabel(appState.device) : usbMode !== null ? tr('接続済み', 'Connected') : tr('未接続', 'Disconnected')}</div>
						</div>
					</div>
				</button>

				<nav class="sidebar-nav" aria-label={tr('メインメニュー', 'Main menu')}>
					<div class="sidebar-label">{tr('設定', 'SETTINGS')}</div>

					<button class:active={activeTab === Tab.Config && settingsSection === 'input'} class="sidebar-item" disabled={controllerTarget !== 'ss001' && (!appState.device || appState.disableConfigTab)} onclick={() => { activeTab = Tab.Config; settingsSection = 'input'; }}>
						<span class="nav-icon" aria-hidden="true"><Settings size={23} /></span>
						<span class="nav-title">{tr('入力設定', 'Input')}</span>
						<span class="nav-subtitle">{tr('入力モード・ターンテーブル', 'Mode & turntable')}</span>
					</button>
					<button class:active={activeTab === Tab.Config && settingsSection === 'led'} class="sidebar-item" title={controllerTarget === 'ss001' ? 'SS001では非対応' : undefined} disabled={controllerTarget === 'ss001' || !appState.device || appState.disableConfigTab} onclick={() => { activeTab = Tab.Config; settingsSection = 'led'; }}>
						<span class="nav-icon" aria-hidden="true"><Sun size={23} /></span>
						<span class="nav-title">{tr('ボタンLED設定', 'Button LEDs')}</span>
						<span class="nav-subtitle">{tr('明るさ・フェード・反転', 'Brightness, fade & invert')}</span>
					</button>
					<button class:active={activeTab === Tab.Config && settingsSection === 'keys'} class="sidebar-item" title={controllerTarget === 'ss001' ? 'SS001では非対応' : undefined} disabled={controllerTarget === 'ss001' || !appState.device || appState.disableConfigTab} onclick={() => { activeTab = Tab.Config; settingsSection = 'keys'; }}>
						<span class="nav-icon" aria-hidden="true"><Keyboard size={23} /></span>
						<span class="nav-title">{tr('キー割り当て', 'Key Bindings')}</span>
						<span class="nav-subtitle">{tr('キー・ボタン配置', 'Keys & button layout')}</span>
					</button>
					<button class:active={activeTab === Tab.Config && settingsSection === 'monitor'} class="sidebar-item" title={controllerTarget === 'ss001' ? 'SS001では非対応' : undefined} disabled={controllerTarget === 'ss001' || !appState.device || appState.disableConfigTab} onclick={() => { activeTab = Tab.Config; settingsSection = 'monitor'; }}>
						<span class="nav-icon" aria-hidden="true"><Gamepad2 size={23} /></span>
						<span class="nav-title">{tr('コントローラーモニター', 'Controller Monitor')}</span>
						<span class="nav-subtitle">{tr('入力状態をリアルタイム表示', 'Live input status')}</span>
					</button>
					<button class:active={activeTab === Tab.Config && settingsSection === 'chatter'} class="sidebar-item" disabled={controllerTarget === 'ss001' ? !daoConnected : !appState.device || appState.disableConfigTab} onclick={() => { activeTab = Tab.Config; settingsSection = 'chatter'; }}>
						<span class="nav-icon" aria-hidden="true"><Activity size={23} /></span>
						<span class="nav-title">{tr('チャタリングテスト', 'Chatter Test')}</span>
						<span class="nav-subtitle">{tr('個別設定・入力エッジ・ログ', 'Per-button settings & input log')}</span>
					</button>
					<button class:active={activeTab === Tab.Firmware} class="sidebar-item" onclick={() => { activeTab = Tab.Firmware; }}>
						<span class="nav-icon" aria-hidden="true"><Cpu size={23} /></span>
						<span class="nav-title firmware-nav-title">
							<span>{tr('ファームウェア', 'Firmware')}</span>
							{#if appState.device && firmwareInfo}
								<span class="firmware-nav-version">{firmwareInfo.version ? formatDisplayVersion(firmwareInfo.version) : '-'}</span>
							{/if}
						</span>
						<span class="nav-subtitle">{tr('更新・書き込み', 'Update & flash')}</span>
					</button>

				</nav>

				<div class="sidebar-reset">
					<div class="sidebar-label">{tr('メンテナンス', 'MAINTENANCE')}</div>
					<AlertDialog.Root bind:open={resetDialogOpen}>
						<AlertDialog.Trigger>
							{#snippet child({ props })}
								<button
									{...props}
									class="sidebar-item sidebar-reset-button"
									disabled={!appState.device || appState.disableConfigTab}
								>
									<span class="nav-icon" aria-hidden="true"><RotateCcw size={23} /></span>
									<span class="nav-title">{tr('設定を初期化', 'Reset Config')}</span>
									<span class="nav-subtitle">{tr('すべての設定を初期値に戻す', 'Restore all settings to defaults')}</span>
								</button>
							{/snippet}
						</AlertDialog.Trigger>
						<AlertDialog.Content>
							<AlertDialog.Header>
								<AlertDialog.Title>{tr('設定を初期化しますか？', 'Reset configuration?')}</AlertDialog.Title>
								<AlertDialog.Description>
									{tr('すべての設定を初期値に戻し、コントローラーを切断します。この操作は元に戻せません。', 'This resets all settings to defaults and disconnects the controller. This action cannot be undone.')}
								</AlertDialog.Description>
							</AlertDialog.Header>
							<AlertDialog.Footer>
								<Button
									variant="outline"
					class="reset-action-button"
					onclick={resetConfiguration}
					disabled={appState.connecting}
								>
									{tr('続行', 'Continue')}
								</Button>
								<AlertDialog.Cancel>{tr('キャンセル', 'Cancel')}</AlertDialog.Cancel>
							</AlertDialog.Footer>
						</AlertDialog.Content>
					</AlertDialog.Root>
				</div>
			</aside>

			<section class="app-content">
					<section class="device-info-page" style:display={activeTab === Tab.DeviceInfo ? undefined : 'none'}>
						<div class="device-info-heading">
							<div>
								<p class="device-info-eyebrow">{tr('デバイス', 'DEVICE')}</p>
								<h2 class="icon-panel-heading"><HeadingIcon kind="board" />{tr('接続中の基板', 'Connected board')}</h2>
							</div>
							<span class:connected={boardConnected} class="device-info-status">
								<span class="status-dot"></span>
								{boardConnected ? tr('接続中', 'Connected') : tr('未接続', 'Disconnected')}
							</span>
						</div>

						{#if boardConnected}
							<div class="device-hero-card">
								<div class="device-hero-icon" aria-hidden="true">B</div>
								<div>
									<p>{tr('基板名', 'Board')}</p>
									<h3>{controllerTarget === 'ss001' ? 'DAO SS001 / MP01006B' : appState.device ? connectedDeviceLabel(appState.device) : 'Beefboard'}</h3>
								</div>
							</div>
							{/if}
							<div class="device-info-grid">
                                {#if controllerTarget !== 'ss001'}<UsbModeSwitch bind:currentMode={usbMode} onBeforeSwitch={prepareUsbModeSwitch} onBeefboardReady={finishBeefboardSwitch} />{/if}
								<div class="device-info-card"><span>{tr('ファームウェア', 'Firmware')}</span><strong>{firmwareInfo?.version ? formatDisplayVersion(firmwareInfo.version) : '—'}</strong></div>
								<div class="device-info-card"><span>{tr('マイコン', 'MCU')}</span><strong>{appState.boardInfo?.mcu ?? '—'}</strong></div>
								<div class="device-info-card"><span>{tr('ブートローダー', 'Bootloader')}</span><strong>{appState.boardInfo?.bootloader ?? '—'}</strong></div>
								<div class="device-info-card"><span>USB ID（VID / PID）</span><strong>{#if controllerTarget === 'ss001' && daoConnected}VID 0x1CCF　/　PID 0x1018{:else if appState.device}VID 0x{appState.device.vendorId.toString(16).padStart(4, '0').toUpperCase()}　/　PID 0x{appState.device.productId.toString(16).padStart(4, '0').toUpperCase()}{:else}—{/if}</strong></div>
								<div class="device-info-card"><span>{tr('USB製品名', 'USB product name')}</span><strong>{appState.device?.productName || tr('不明', 'Unknown')}</strong></div>
								<div class="device-info-card"><span>{tr('シリアル番号', 'Serial number')}</span><strong>{(appState.device ? deviceSerialNumber(appState.device) : '') || tr('取得できません', 'Unavailable')}</strong></div>
                                {#if controllerTarget !== 'ss001'}<ButtonComboHelp mode={usbMode} mcu={appState.boardInfo?.mcu ?? ''} connected={!!appState.device} />{/if}
							</div>
							{#if controllerTarget === 'ss001' && daoConnected}<div class="device-info-footer"><span>{tr('DAO設定用USB HIDを認識しています', 'DAO settings HID detected')}</span></div>
							{:else if appState.device}
							<div class="device-info-footer">
								<span>{tr('USB HIDで基板を認識しています', 'Board detected over USB HID')}</span>
							</div>
						{:else if usbMode !== null}
                            <div class="device-info-footer"><span>{usbMode === 1 ? tr('設定の編集はDXOLLERから行えます。', 'Edit controller settings in DXOLLER.') : tr('「接続」ボタンから基板の詳細情報を読み込めます。', 'Use Connect to load board details.')}</span></div>
                        {:else}
							<div class="empty-state">
							<h3>{tr('基板が接続されていません', 'No board connected')}</h3>
								<p>{tr('「接続」ボタンから基板を接続すると、デバイス情報がここに表示されます。', 'Connect a board to view its device information here.')}</p>
							</div>
						{/if}
					</section>
                {#if controllerTarget === 'ss001'}
                  <div style:display={activeTab === Tab.Config ? 'contents' : 'none'}>
                    <ConfigScreen bind:this={configScreen} dao active={activeTab === Tab.Config} bind:settingsTab={settingsSection} bind:daoStatus bind:daoMessage showTabs={false} />
                  </div>
                {/if}
                {#if activeTab === Tab.DeviceInfo}
                  <!-- Device information stays mounted to preserve USB switching across reconnects. -->
                {:else if controllerTarget !== 'ss001' && usbMode === 1 && !appState.device && activeTab !== Tab.Firmware}
                  <div class="empty-state"><Gamepad2 size={52} strokeWidth={1.4} /><h2>{tr('DXOLLERモードで接続中', 'Connected in DXOLLER mode')}</h2><p>{tr('設定の編集はDXOLLERから行えます。', 'Edit controller settings in DXOLLER.')}</p></div>
				{:else if activeTab === Tab.Config}
					{#if controllerTarget === 'ss001'}
                        <!-- Native settings stay mounted above. -->
                    {:else if appState.device}
                        <ConfigScreen active={true} bind:settingsTab={settingsSection} showTabs={false} />
					{:else}
						<div class="empty-state">
							<h2>{tr('BEEF BOARDを接続してください', 'Connect your BEEF BOARD')}</h2>
							<p>{tr('「接続」ボタンからコントローラーに接続すると設定を変更できます。', 'Use the Connect button on the left to start configuring the controller.')}</p>
						</div>
					{/if}
				{:else}
					{#if nativeFlash}

						{#if firmwareTarget === 'ss001'}
							<Ss001FirmwareScreen />
						{:else if useRp2354bFirmware()}
							<Rp2354bFirmwareScreen />
						{:else}
							<NativeFirmwareScreen />
						{/if}
					{:else}
						{#if useRp2354bFirmware()}
							<Rp2354bFirmwareScreen />
						{:else}
							<FirmwareScreen />
						{/if}
					{/if}
				{/if}

				{#if appState.error}
					<Alert variant="destructive" class="mt-4">
						<AlertTitle>{tr('エラー', 'Error')}</AlertTitle>
						<AlertDescription>{appState.error}</AlertDescription>
					</Alert>
				{/if}
			</section>
		</div>
	{/if}
</main>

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
	.sidebar-device-card:hover,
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
	.sidebar-device-card:hover,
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
	:global(.dark) .sidebar-device-card:hover,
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

