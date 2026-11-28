<script lang="ts">
	import HeadingIcon from '$lib/HeadingIcon.svelte';
	import { onMount } from 'svelte';
	import * as Tabs from '$lib/components/ui/tabs';

	import { Input } from '$lib/components/ui/input';
	import { Button } from '$lib/components/ui/button';
	import { Label } from '$lib/components/ui/label/index.js';
	import { Separator } from '$lib/components/ui/separator/index.js';

	import InputModes from '$lib/InputModes.svelte';
	import KeyBinding from '$lib/KeyBinding.svelte';	import SliderInput from '$lib/SliderInput.svelte';
	import Switch from '$lib/Switch.svelte';
	import ToolTipLabel from '$lib/ToolTipLabel.svelte';
	import TurntableTest from '$lib/TurntableTest.svelte';
	import ControllerMonitor from '$lib/ControllerMonitor.svelte';
	import ChatterTest from '$lib/ChatterTest.svelte';

import { readConfig, updateConfig, Config } from '$lib/types/config.svelte';
import { Command, sendCommand } from '$lib/types/hid';
import { BoardType } from '$lib/types/board';
	import { appState } from '$lib/types/state.svelte';
	import { TurntableMode, ControllerType, InputMode } from '$lib/types/types.svelte';
	import WarningAlert from '$lib/WarningAlert.svelte';	import { tr } from '$lib/types/locale.svelte';

	let config: Config | undefined = $state();
	const legacyPhoenixwanTtModes = [
		TurntableMode.Static,
		TurntableMode.Spin,
		TurntableMode.Shift,
		TurntableMode.RainbowStatic,
		TurntableMode.RainbowReactive,
		TurntableMode.Reactive,
		TurntableMode.Breathing
	];
	let {
		active = true,
		settingsTab = $bindable('input'),
		showTabs = true,
		dao = false,
		daoStatus = $bindable('disconnected'),
		daoMessage = $bindable('')
	}: { active?: boolean; settingsTab?: string; showTabs?: boolean; dao?: boolean;
		daoStatus?: 'connecting' | 'connected' | 'disconnected' | 'saving'; daoMessage?: string
	} = $props();

	type DaoReadback = Awaited<ReturnType<NonNullable<NonNullable<Window['beefNative']>['readSS001Deadzone']>>>;
	let daoReadback = $state<DaoReadback | null>(null);
	let daoDebounce = $state<number[]>(Array(7).fill(0));
	let daoError = $state('');
	let daoReading = $state(false);
	let daoReadTask: Promise<void> | undefined;
	let disposed = false;

	function syncDaoReadback(current: Config, readback: DaoReadback) {
		daoReadback = readback;
		current.controller_type = ControllerType.IIDXEntry;
		current.iidx_input_mode = InputMode.Joystick;
		current.tt_deadzone = readback.pulses;
		current.reverse_tt = readback.reverse ?? false;
		current.digital_tt = readback.digital ?? false;
		current.tt_multiplier = readback.gainMilli !== undefined ? readback.gainMilli / 1000 : readback.gain >= 0 ? readback.gain / 10 : 1;
		if (readback.holdMs !== undefined) current.tt_sustain_ms = readback.holdMs;
		if (readback.debounceMs) daoDebounce = [...readback.debounceMs];
		daoStatus = 'connected';
	}

	export async function connectSs001() { await readDaoSettings(); }

	async function readDaoSettings(background = false) {
		if (daoReadTask) return daoReadTask;
		if (!config || daoStatus === 'saving' || daoStatus === 'connecting') return;
		const current = config;
		const read = window.beefNative?.readSS001Deadzone;
		if (!read) { daoError = tr('Windows版で接続してください。', 'Use the Windows desktop application.'); return; }
		daoReading = true;
		if (!background || daoStatus !== 'connected') daoStatus = 'connecting';
		daoError = '';
		daoReadTask = (async () => {
			try {
				const confirmed = await read();
				if (disposed) return;
				syncDaoReadback(current, confirmed);
			} catch (error) {
				if (disposed) return;
				daoReadback = null;
				daoStatus = 'disconnected';
				daoError = error instanceof Error ? error.message : String(error);
			}
		})();
		try { await daoReadTask; } finally { daoReadTask = undefined; daoReading = false; }
	}

	async function saveDaoSettings(field: 'pulses' | 'gain' | 'reverse' | 'digital' | 'gainMilli' | 'holdMs' | 'debounce', value: number | boolean, button = 0) {
		if (daoReadTask) await daoReadTask;
		if (disposed || !config || !daoReadback || daoStatus !== 'connected') return;
		const current = config;
		if (value === (field === 'debounce' ? daoReadback.debounceMs?.[button] : daoReadback[field])) return;
		const native = window.beefNative;
		daoStatus = 'saving';
		daoMessage = '';
		try {
			const confirmed = field === 'reverse' ? await native?.setSS001Reverse?.(Boolean(value))
				: field === 'digital' ? await native?.setSS001Digital?.(Boolean(value))
				: field === 'pulses' ? await native?.setSS001Deadzone?.(Number(value))
				: field === 'gain' ? await native?.setSS001Gain?.(Number(value))
				: await native?.setSS001Timing?.(field === 'gainMilli' ? 0 : field === 'holdMs' ? 1 : button + 2, Number(value));
			if (!confirmed) throw new Error(tr('設定を書き込めませんでした。', 'Unable to save this setting.'));
			if (disposed) return;
			syncDaoReadback(current, confirmed);
			daoMessage = confirmed.persistent
				? tr('本体に保存しました。', 'Saved to the controller.')
				: tr('本体への反映を確認しました。', 'Applied to the controller.');
		} catch (error) {
			if (disposed) return;
			const lastReadback = daoReadback;
			if (lastReadback) syncDaoReadback(current, lastReadback);
			daoReadback = null;
			daoStatus = 'disconnected';
			daoError = error instanceof Error ? error.message : String(error);
		}
	}

	onMount(() => {
		if (dao) {
			config = new Config();
			config.controller_type = ControllerType.IIDXEntry;
			config.iidx_input_mode = InputMode.Joystick;
			void readDaoSettings();
			const retry = setInterval(() => {
				const phaseMonitoring = active && settingsTab === 'input' && typeof daoReadback?.sensorAB === 'number' && !!window.beefNative?.monitorSS001Phases;
				if (daoStatus === 'disconnected' || (daoStatus === 'connected' && !phaseMonitoring)) void readDaoSettings(true);
			}, 2500);
			return () => { disposed = true; clearInterval(retry); };
		} else {
			void readConfig().then(loaded => {
				if (disposed) return;
				loaded.controller_type = ControllerType.IIDXEntry;
				config = loaded;
			})
				.catch(err => { if (!disposed) appState.error = String(err); });
		}
		return () => { disposed = true; };
	});


	$effect(() => {
		if (!dao && config) {
            if (config.legacy_phoenixwan_enabled && appState.boardInfo?.boardType === BoardType.RP2354B &&
                !legacyPhoenixwanTtModes.includes(config.tt_effect)) {
                config.tt_effect = TurntableMode.Static;
            }
			try {
				void updateConfig(config).catch((err) => { appState.error = `${err}`; });
			} catch (err) {
				appState.error = `${err}`;
			}
		}
	});
</script>

{#if config}
	{#if !dao && !config.supports_encoder_deadzone}
		<WarningAlert
			title={tr('ファームウェアが古いです', 'Outdated Firmware')}
			description={tr('エンコーダーカウント式デッドゾーンを使うには、ファームウェアを更新してください。', 'Update the firmware to use the encoder-count deadzone.')}
		/>
	{/if}

<Tabs.Root bind:value={settingsTab}>
  {#if showTabs}
  <Tabs.List class="mb-5 grid h-auto w-full grid-cols-5" aria-label={tr('設定カテゴリ', 'Settings categories')}>
    <Tabs.Trigger value="input">{tr('入力設定', 'Input')}</Tabs.Trigger>
    <Tabs.Trigger value="led">{tr('ボタンLED設定', 'Button LEDs')}</Tabs.Trigger>
    <Tabs.Trigger value="keys">{tr('キー割り当て', 'Key Bindings')}</Tabs.Trigger>
    <Tabs.Trigger value="monitor">{tr('モニター', 'Monitor')}</Tabs.Trigger>
    <Tabs.Trigger value="chatter">{tr('チャタリングテスト', 'Chatter Test')}</Tabs.Trigger>
  </Tabs.List>
  {/if}
  <Tabs.Content value="input" class="settings-card input-card">
	{#if dao && daoStatus !== 'connected' && daoStatus !== 'saving'}
		<p class="mb-2 text-sm text-muted-foreground">{tr('DAOの自動接続を待っています。', 'Waiting for automatic DAO connection.')}</p>
	{/if}
	<div class="settings-group mode-settings mb-4">
		<div class="mode-field">
			<Label>{tr('コントローラーモデル', 'Controller Model')}</Label>
			<div class="rounded-md border border-input bg-background px-3 py-2 text-sm font-medium">IIDX Entry Model</div>
		</div>
		{#if Object.values(ControllerType).includes(config.controller_type)}
			<div class="mode-field mode-input">
				<InputModes disabled={dao} bind:inputMode={config.iidx_input_mode} />
			</div>
		{/if}
	</div>

	{#if Object.values(ControllerType).includes(config.controller_type)}
		<div class="settings-group" class:dao-turntable={dao}>
			<h3 class="icon-panel-heading mb-2 text-xl font-bold"><HeadingIcon kind="turntable" />{tr('ターンテーブル', 'Turntable')}</h3>

			<div class:opacity-50={dao && typeof daoReadback?.reverse !== 'boolean'}>
				<Switch
					disabled={dao && (daoStatus !== 'connected' || typeof daoReadback?.reverse !== 'boolean' || !window.beefNative?.setSS001Reverse)}
					label={tr('回転方向を反転', 'Reverse Turntable')}
					bind:checked={config.reverse_tt}
					onchange={dao ? value => void saveDaoSettings('reverse', value) : undefined}
				/>
			</div>
			<div class:opacity-50={dao && typeof daoReadback?.digital !== 'boolean'}>
				{#if dao || config.version >= 20}
					<Switch
						label={config.digital_tt ? tr('ターンテーブル入力：デジタル', 'Turntable Input: Digital') : tr('ターンテーブル入力：アナログ', 'Turntable Input: Analog')}
						bind:checked={config.digital_tt}
						disabled={dao && (daoStatus !== 'connected' || typeof daoReadback?.digital !== 'boolean' || !window.beefNative?.setSS001Digital)}
						onchange={dao ? value => void saveDaoSettings('digital', value) : undefined}
						helpWrap
					>
						<p>{tr('アナログは回転をX軸、デジタルは回転方向を入力します。', 'Analog sends rotation as X-axis values; digital sends rotation direction.')}</p>
						<p>{tr('デジタルはB13／B14、キーボードでは設定したキーを送信します。', 'Digital sends B13/B14 in Joystick mode, or assigned keys in Keyboard mode.')}</p>
						<p>{tr('デジタルは入力が途切れないよう、保持時間の設定を推奨します。', 'For digital input, set a hold time to help prevent gaps between inputs.')}</p>
					</Switch>
					{#if !config.digital_tt && config.iidx_input_mode === InputMode.Keyboard}
						<p class="mb-4 text-sm">{tr('アナログ入力を使う場合は、入力モードをジョイスティックにしてください。', 'Select Joystick input mode to use analog turntable input.')}</p>
					{/if}
				{/if}
			</div>
			<div class="mb-4">
				<ToolTipLabel
					forId="tt-deadzone"
					wrap
					label={(dao || config.supports_encoder_deadzone)
                        ? tr('ターンテーブル デッドゾーン（カウント）', 'Turntable Deadzone (counts)')
                        : config.supports_angle_deadzone
						? tr('ターンテーブル デッドゾーン（°）', 'Turntable Deadzone (°)')
						: config.version >= 22
							? tr('ターンテーブル デッドゾーン（ms）', 'Turntable Deadzone (ms)')
							: tr('ターンテーブル デッドゾーン', 'Turntable Deadzone')}
				>
					{#if (dao || config.supports_encoder_deadzone)}
                        <p>{tr('A相・B相の有効な状態変化を1カウントとします。', 'Each valid quadrature transition counts as one encoder count.')}</p>
                        <p>{tr('設定数を超えると回転に追従します。逆回転も同じです。', 'Ignores the configured number of counts, then follows rotation. Reversals use the same threshold.')}</p>
                        <p>{tr('感度設定の影響は受けません。0で無効です。', 'Independent of sensitivity. Set 0 to disable.')}</p>
                    {:else if config.supports_angle_deadzone}
						<p>{tr('X軸の回転量を角度で判定します。', 'Uses the X-axis rotation angle for the deadzone.')}</p>
						<p>{tr('設定角度を超えるまで入力せず、その後は回転に追従します。', 'Waits until the angle threshold is crossed, then follows rotation.')}</p>
						<p>{tr('小さな逆振れは無視し、逆回転も設定角度で判定します。', 'Ignores small reverse jitter and applies the same angle threshold to reversals.')}</p>
						<p>{tr('0°で無効になり、すぐに入力します。', 'Set 0° to disable it and accept input immediately.')}</p>
					{:else}
						<p>{tr('短い回転や誤入力を無視する時間です。', 'Ignores brief turntable movement and false input.')}</p>
						<p>{tr('0msで無効になります。', 'Set 0 ms to disable it.')}</p>
					{/if}
				</ToolTipLabel>
				<SliderInput
					bind:value={config.tt_deadzone}
					min={dao || config.version >= 22 ? 0 : 1}
					max={(dao || config.supports_encoder_deadzone) ? 50 : config.supports_angle_deadzone ? 30 : config.version >= 22 ? 255 : 6}
					id="tt-deadzone"
					disabled={dao && (daoStatus !== 'connected' || !window.beefNative?.setSS001Deadzone)}
					commitOnChange={dao}
					onValueChange={dao ? value => void saveDaoSettings('pulses', value) : undefined}
				/>
			</div>

			{#if dao || config.version >= 12}
				<div class="mb-4" class:opacity-50={dao && daoReadback?.holdMs === undefined}>
					<ToolTipLabel forId="tt-sustain-ms" label={tr('ターンテーブル保持時間（ms）', 'Turntable Hold Time (ms)')}>
						<p>{tr('回転が止まった後の入力保持時間です。', 'Sets how long input is held after the turntable stops.')}</p>
						<p>{tr('値を大きくすると入力が途切れにくくなります。', 'Higher values make the input less likely to drop out.')}</p>
						<p>{tr('0msでは保持しません。', 'Set 0 ms for no hold time.')}</p>
					</ToolTipLabel>
					<SliderInput bind:value={config.tt_sustain_ms}
						disabled={dao && (daoStatus !== 'connected' || daoReadback?.holdMs === undefined || !window.beefNative?.setSS001Timing)}
						min={0} max={255} id="tt-sustain-ms" commitOnChange={dao}
						onValueChange={dao ? value => void saveDaoSettings('holdMs', value) : undefined} />
				</div>
			{/if}

			{#if dao || config.version >= 21}
				<div class="mb-4" class:opacity-50={dao}>
					<ToolTipLabel forId="tt-delay-ms" label={tr('ターンテーブル入力ディレイ（ms）', 'Turntable Input Delay (ms)')}>
						<p>{tr('回転してから入力するまでの遅延時間です。', 'Sets the delay before turntable input is sent.')}</p>
						<p>{tr('値を大きくすると入力が遅れて反映されます。', 'Higher values make the input take longer to appear.')}</p>
						<p>{tr('0msで遅延なしになります。', 'Set 0 ms for no delay.')}</p>
					</ToolTipLabel>
					<SliderInput bind:value={config.tt_delay_ms} disabled={dao} min={0} max={255} id="tt-delay-ms" />
					
				</div>
			{/if}
			<div class="mb-4">
				<ToolTipLabel forId="tt-ratio" wrap label={tr('ターンテーブル感度', 'Turntable Sensitivity')}>
                    {#if dao || config.supports_multiplier}
                    <p>{tr('1.000が基準です。値が大きいほどX軸の入力が大きくなります。', '1.000 is the baseline; higher values produce more X-axis movement.')}</p>
                    <p>{tr('0.500で半分、2.000で2倍の入力量になります。', '0.500 produces half the movement; 2.000 produces twice as much.')}</p>
                    <p>{tr('0.000で回転入力を無効にします。', '0.000 disables turntable input.')}</p>
                    {:else if config.supports_extended_sensitivity}
                    <p>{tr('同じ回転量でも、感度が高いほどX軸の入力が大きくなります。', 'Higher sensitivity produces more X-axis movement for the same rotation.')}</p>
                    <p>{tr('感度6が基準です。1〜5は基準の約17〜83%になります。', '6 is the baseline; 1–5 produce about 17–83% of it.')}</p>
                    <p>{tr('感度7〜10は25%ずつ増え、10では基準の2倍になります。', '7–10 increase by 25% per step; 10 is twice the baseline.')}</p>
                    {:else}
                    <p>{tr('同じ回転量でも、感度が高いほどX軸の入力が大きくなります。', 'Higher sensitivity produces more X-axis movement for the same rotation.')}</p>
                    <p>{tr('感度10が基準です。5では半分、1では10分の1になります。', '10 is the baseline; 5 is half and 1 is one tenth.')}</p>
                    {/if}
				</ToolTipLabel>
				{#if dao || config.supports_multiplier}
                <SliderInput bind:value={config.tt_multiplier} min={0} max={2} step={dao && daoReadback?.gainMilli === undefined ? 0.1 : 0.001} id="tt-ratio"
					disabled={dao && (daoStatus !== 'connected' || (daoReadback?.gain ?? -1) < 0 || (daoReadback?.gainMilli === undefined ? !window.beefNative?.setSS001Gain : !window.beefNative?.setSS001Timing))}
					commitOnChange={dao}
					onValueChange={dao ? value => daoReadback?.gainMilli === undefined ? void saveDaoSettings('gain', Math.round(value * 10)) : void saveDaoSettings('gainMilli', Math.round(value * 1000)) : undefined}
				/>
                {:else}
                <SliderInput bind:value={config.tt_ratio} min={1} max={config.version >= 26 ? 10 : 6} id="tt-ratio" />
                {/if}
			</div>
			{#if dao && daoError}<p class="mb-4 text-sm text-destructive" role="alert">{daoError}</p>{/if}
			<TurntableTest
				{dao}
			daoPhaseSample={daoStatus === 'connected' && !daoReading ? daoReadback?.sensorAB : undefined}
			onDaoLost={() => { if (daoStatus === 'connected') void readDaoSettings(true); }}
				active={active && settingsTab === 'input' && (!dao || daoStatus === 'connected')}
				supported={dao || config.version >= 24}
				digital={Boolean(config.digital_tt)}
				streaming={config.version >= 30}
			/>

			{#if config.version >= 15 && config.version < 34}
				<Separator class="mb-4" />

				<h3 class="icon-panel-heading mb-2 text-xl font-bold"><HeadingIcon kind="chatter" />{tr('チャタリング防止', 'Debouncing')}</h3>
				<div class="mb-4">
					<ToolTipLabel forId="iidx-button-debounce" label={tr('ボタンのデバウンス（ms）', 'Button Debounce (ms)')}>
						<p>{tr('ボタンのチャタリングを防止します。', 'Prevents button switch chatter.')}</p>
						<p>{tr('値を大きくすると連続入力を抑えます。', 'Higher values suppress repeated input more strongly.')}</p>
						<p>{tr('0msで無効になります。', 'Set 0 ms to disable it.')}</p>
					</ToolTipLabel>
					<SliderInput
						bind:value={config.iidx_buttons_debounce}
						min={0}
						max={50}
						id="iidx-button-debounce"
					/>
				</div>

				
			{/if}

		</div>
	{/if}
</Tabs.Content>
  <Tabs.Content value="led" class="settings-card led-card">
	{#if Object.values(ControllerType).includes(config.controller_type)}
		<div>
			<div class="settings-group">
			<h3 class="icon-panel-heading mb-2 text-xl font-bold"><HeadingIcon kind="led" />{tr('ボタンLED設定', 'Button LED Settings')}</h3>

			<Switch id="button-led-disable" label={tr('LEDを無効にする', 'Disable LEDs')} bind:checked={config.disable_leds} />
			</div>
			{#if !config.disable_leds}
				<div class="settings-group button-led-settings">
				<h3 class="icon-panel-heading mb-2 text-xl font-bold"><HeadingIcon kind="led" />{tr('ボタンLED', 'Button LEDs')}</h3>
				{#if config.version >= 23}
					<div class="mb-4">
						<ToolTipLabel forId="button-led-fade" label={tr('フェードアウト時間（ms）', 'Fade-out Time (ms)')}>
							<p>{tr('ボタンLEDが消えるまでの時間です。', 'Sets how long a button LED takes to turn off.')}</p>
							<p>{tr('値を大きくするとゆっくり消灯します。', 'Higher values make the LED fade out more slowly.')}</p>
							<p>{tr('0msではすぐに消灯します。', 'At 0 ms, it turns off immediately.')}</p>
						</ToolTipLabel>
						<SliderInput bind:value={config.button_led_fade_ms} min={0} max={config.version >= 27 ? 1000 : 255} id="button-led-fade" />
					</div>
					<div class="mb-4">
						<ToolTipLabel forId="button-led-brightness" label={tr('ボタンLEDの明るさ（％）', 'Button LED Brightness (%)')}>
							<p>{tr('ボタンLEDの最大明るさを設定します。', 'Sets the maximum button LED brightness.')}</p>
							<p>{tr('値を小さくするとLEDが暗くなります。', 'Lower values make the LED dimmer.')}</p>
							<p>{tr('0％で消灯、100％で最大です。', '0% turns it off; 100% is maximum brightness.')}</p>
						</ToolTipLabel>
						<SliderInput bind:value={config.button_led_brightness} min={0} max={100} id="button-led-brightness" />
					</div>
					<Switch label={tr('ボタンLEDを反転', 'Invert Button LEDs')} bind:checked={config.button_led_invert}>
						<p>{tr('ボタンLEDの点灯動作を反転します。', 'Reverses the button LED lighting behavior.')}</p>
						<p>{tr('OFFでは押している間に点灯します。', 'OFF lights the LED while pressed.')}</p>
						<p>{tr('ONでは離している間に点灯します。', 'ON lights the LED while released.')}</p>
					</Switch>
					
				{:else}
					<p class="mb-4">{tr('ボタンLEDの調整にはファームウェアV1.00以降へ更新してください。', 'Update to firmware V1.00 or later to adjust button LEDs.')}</p>
				{/if}
				</div>
            {/if}
        </div>
    {/if}
</Tabs.Content>

  <Tabs.Content value="keys" class="settings-card keys-card">
	{#if config.version >= 13}
		<KeyBinding bind:config />
	{/if}
</Tabs.Content>
  <Tabs.Content value="monitor" class="settings-card"><ControllerMonitor {config} active={active && settingsTab === 'monitor'} /></Tabs.Content>
  <Tabs.Content value="chatter" class="settings-card chatter-card">
    {#if dao}
      <div class="settings-group dao-debounce-settings p-4">
        <p class="mb-3 text-sm text-muted-foreground">{tr('ボタン別設定を本体へ保存できます。入力エッジの記録は現在のDAOファームウェアでは非対応です。', 'Per-button settings are saved to the controller. Input edge logging is not supported by this DAO firmware.')}</p>
			{#if dao && daoReadback?.debounceMs}
				<Separator class="mb-4" />
				<h3 class="icon-panel-heading mb-2 text-xl font-bold"><HeadingIcon kind="chatter" />{tr('ボタン別デバウンス（ms）', 'Per-button Debounce (ms)')}</h3>
				{#each daoDebounce as _, button}
					<div class="dao-debounce-field mb-3">
						<Label for={'dao-debounce-' + (button + 1)}>B{button + 1}</Label>
						<SliderInput bind:value={daoDebounce[button]} min={0} max={255}
							id={'dao-debounce-' + (button + 1)} commitOnChange
							disabled={daoStatus !== 'connected' || !window.beefNative?.setSS001Timing}
							onValueChange={value => void saveDaoSettings('debounce', value, button)} />
					</div>
				{/each}
			{/if}
			{#if dao && daoError}<p class="mb-4 text-sm text-destructive" role="alert">{daoError}</p>{/if}
      </div>
    {:else}<ChatterTest {config} active={active && settingsTab === 'chatter'} />{/if}
  </Tabs.Content>
</Tabs.Root>

{/if}

<style>
  .mode-settings { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; align-items: start; }
  .mode-field { min-width: 0; }
  .mode-input :global(.mb-4) { margin-bottom: 0; }
  .mode-input :global([data-slot="select-trigger"]) { width: 100%; min-width: 0; }
  :global(html[data-design="blue-line"] .input-card .settings-group) { padding: 10px 12px !important; margin-bottom: 8px !important; }
  :global(html[data-design="blue-line"] .input-card .settings-group > .mb-4) { margin-bottom: 8px; }
  :global(html[data-design="blue-line"] .input-card .settings-group h3) { margin-bottom: 6px; }
  :global(html[data-design="blue-line"] .input-card .settings-group > .flex.items-center.justify-between) { padding: 6px 12px; }
  :global(html[data-design="blue-line"] .input-card .settings-group > .mb-4 > .mt-2.grid) { margin-top: 4px; }
  :global(.input-card .mode-settings) { gap: 12px; }
  @media (max-height: 650px) {
    :global(html[data-design="blue-line"] .input-card .settings-group) { padding: 6px 10px !important; margin-bottom: 6px !important; }
    :global(html[data-design="blue-line"] .input-card .settings-group > .mb-4) { margin-bottom: 5px; }
    :global(html[data-design="blue-line"] .input-card .settings-group > .flex.items-center.justify-between) { padding: 4px 10px; }
    :global(html[data-design="blue-line"] .input-card .settings-group > .mb-4 > .mt-2.grid) { margin-top: 2px; }
    :global(html[data-design="blue-line"] .input-card .settings-group input[type="number"]) { height: 28px; }
  }
  @media (max-height: 620px) {
    :global(html[data-design="blue-line"] .input-card .settings-group:not(.dao-turntable) > .mb-4:not(.flex)) { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.1fr); gap: 10px; align-items: center; }
    :global(html[data-design="blue-line"] .input-card .settings-group > .mb-4:not(.flex) > .mt-2.grid) { margin-top: 0; }
    :global(html[data-design="blue-line"] .input-card .settings-group label) { font-size: 12px; }
  }
  :global(.settings-card) { border: 0; border-radius: 0; padding: 0; background: transparent; }
  :global(.settings-card .mb-4) { margin-bottom: 0.75rem; }
  :global(.settings-card h2), :global(.settings-card h3) { font-size: 1rem; margin-top: 0; margin-bottom: 0.75rem; }
  :global(.settings-card label) { line-height: 1.5; }
  :global(.keys-card), :global(.chatter-card) { padding: 0; }
  :global(html[data-design="blue-line"] .input-card) .settings-group.dao-turntable > :global(.mb-4) {
    margin-bottom: 4px;
  }
  :global(html[data-design="blue-line"] .input-card) .settings-group.dao-turntable > :global(.mb-4 > .mt-2.grid) {
    margin-top: 2px;
  }
  .dao-turntable > :global(div > .mb-4.flex) { margin-bottom: 4px; padding-block: 6px; }
  .dao-turntable > :global(section) { padding-block: 8px; }
  .dao-turntable > :global(section > .mb-3) { margin-bottom: 6px; }
  @media (min-width: 681px) and (min-height: 651px) and (max-height: 760px) {
    :global(html[data-design="blue-line"] .input-card) .settings-group {
      padding-block: 8px !important;
    }
    :global(html[data-design="blue-line"] .input-card) .settings-group.dao-turntable > :global(.mb-4) {
      margin-bottom: 2px;
    }
    .dao-turntable > :global(div > .mb-4.flex) { margin-bottom: 2px; }
    .dao-turntable > :global(section) { padding-block: 6px; }
    .dao-turntable > :global(section > .mt-2) { margin-top: 4px; }
  }
  @media (min-width: 681px) and (max-width: 820px) and (min-height: 651px) and (max-height: 680px) {
    :global(html[data-design="blue-line"] .input-card:has(.dao-turntable) .settings-group) {
      padding-block: 4px !important;
    }
  }
  @media (min-width: 681px) and (min-height: 700px) {
    :global(html[data-design="blue-line"] .input-card:has(.dao-turntable) .settings-group) {
      padding-block: 12px !important;
      margin-bottom: 12px !important;
    }
    :global(html[data-design="blue-line"] .input-card) .settings-group.dao-turntable > :global(.mb-4) {
      margin-bottom: 8px;
    }
    .dao-turntable > :global(div > .mb-4.flex) { margin-bottom: 4px; padding-block: 8px; }
    .dao-turntable > :global(section) { padding-block: 10px; margin-bottom: 0; }
  }
  @media (min-width: 681px) and (max-width: 820px) and (min-height: 700px) {
    :global(html[data-design="blue-line"] .input-card:has(.dao-turntable) .settings-group) {
      padding-block: 10px !important;
    }
    .dao-turntable > :global(div > .mb-4.flex) { padding-block: 6px; }
  }
  @media (min-width: 681px) and (min-height: 700px) and (max-height: 760px) {
    :global(html[data-design="blue-line"] .input-card:has(> p):has(.dao-turntable) .settings-group) {
      padding-block: 8px !important;
      margin-bottom: 8px !important;
    }
    :global(html[data-design="blue-line"] .input-card:has(> p)) .settings-group.dao-turntable > :global(.mb-4) {
      margin-bottom: 4px;
    }
  }
  .dao-debounce-settings > :global(.mb-3) { margin-bottom: 6px; }
  .dao-debounce-settings > :global(.mb-4) { margin-bottom: 8px; }
  .dao-debounce-field > :global(.mt-2.grid) { margin-top: 4px; }
  @media (max-height: 760px) {
    .dao-debounce-settings > :global(.mb-3) { margin-bottom: 4px; }
    .dao-debounce-field > :global(.mt-2.grid) { margin-top: 3px; }
  }
  :global(.app-content:has(.chatter-card[data-state="active"]) > .flex.flex-col.gap-2) { display: flex; flex-direction: column; min-height: 0; height: 100%; }
  :global(.chatter-card[data-state="active"]) { display: flex; flex: 1 1 auto; flex-direction: column; min-height: 0; }

</style>
