<script lang="ts">
  import BeefSwitch from '$lib/Switch.svelte';
  import BeefSlider from './BeefSettingsSlider.svelte';
  import HeadingIcon from '$lib/HeadingIcon.svelte';
  import { Button } from '$lib/components/ui/button';
  import { onMount } from 'svelte';
  import { ss001TurntableFilter, connectSs001TurntableDevice, readSs001TurntableSettings, writeSs001TurntableSettings, hasUnverifiedSs001TurntableWrite } from './types/ss001-turntable-connection';
  import type { Ss001TurntableSettings } from './types/ss001-turntable-settings';
  import { settingsFromForm } from './settings-form';
  import { exportSettingsProfile, importSettingsProfile, maxProfileBytes } from './settings-profile';
  import { hasUnsavedSettings } from './settings-dirty';
  import { guardSettingsUnload } from './settings-unload';
  import { OfflineSettingsDevice } from './offline-settings';
  import { offlineGamepadPreview, validGamepadPreviewFields } from './offline-gamepad';
  import { OfflineTurntableMotion } from './offline-turntable-motion';
  import { closeForOffline } from './close-for-offline';
  import { SessionLifecycle } from './session-lifecycle';
  import { shouldClearClosedConnection } from './closed-connection';
  import { hardwareBringupApproved } from './hardware-bringup';
  import { bootloaderEntryAvailability, requestBootloaderEntry } from './bootloader-entry';
  const bootloaderEntry = bootloaderEntryAvailability();
  const offline = new OfflineSettingsDevice();
  const motion = new OfflineTurntableMotion();
  let motionDelta = $state(1);
  let motionTime = $state(0);
  let motionReport = $state<Uint8Array | null>(null);
  let offlineMode = $state(false);
  let demoLow = $state(0);
  let demoHigh = $state(0);
  let demoTt = $state(0);
  let demoAxis = $state(127);
  let device = $state<HIDDevice | null>(null);
  const lifecycle = new SessionLifecycle(() => device);
  let settings = $state<Ss001TurntableSettings | null>(null);
  let reverse = $state(false), digital = $state(false);
  let demoValid = $derived(validGamepadPreviewFields(demoAxis, demoLow, demoHigh, demoTt));
  let demoReport = $derived(demoValid && offlineMode && settings ? offlineGamepadPreview(settings, demoAxis, demoLow, demoHigh, demoTt) : null);
  let deadzone = $state<number | undefined>(0), hold = $state<number | undefined>(0), delay = $state<number | undefined>(0), gain = $state<number | undefined>(1);
  let unsaved = $derived(hasUnsavedSettings(settings, {reverse, digital, deadzone, hold, delay, gain}));
  $effect(() => {
    if (!unsaved) return;
    const beforeUnload = (event: BeforeUnloadEvent) => guardSettingsUnload(event, unsaved);
    window.addEventListener('beforeunload', beforeUnload);
    return () => window.removeEventListener('beforeunload', beforeUnload);
  });
  let busy = $state(false);
  // Recheck the local latch when an async operation finishes; WeakSet is not reactive.
  let saveResultUnknown = $derived(!busy && !offlineMode && device !== null && hasUnverifiedSs001TurntableWrite(device));
  let message = $state('');
  function showSettings(loaded: Ss001TurntableSettings) {
    settings = loaded; reverse = loaded.reverse; digital = loaded.digital;
    deadzone = loaded.deadzoneCounts; hold = loaded.holdMs; delay = loaded.delayMs;
    gain = loaded.gainMilli / 1000;
    motion.reset(); motionTime = 0; motionReport = null;
  }
  function stepMotion() {
    // Do not step the old snapshot while an async reload/save may reset it.
    if (busy || !offlineMode || !settings) return;
    try {
      motionReport = motion.step(settings, motionDelta, motionTime, demoLow, demoHigh);
      message = 'PC内の回転モデルを1ステップ進めました（実機タイミングは未検証）。';
    } catch (error) {
      motionReport = null;
      message = error instanceof Error ? error.message : String(error);
    }
  }
  function clearClosedConnection() {
    if (shouldClearClosedConnection(offlineMode, device)) {
      device = null;
      settings = null;
    }
  }
  function confirmDiscardEdits() {
    return !unsaved || window.confirm('未保存の設定内容を破棄して切り替えますか？');
  }
  function exportProfile() {
    if (busy || !settings) return;
    try {
      const text = exportSettingsProfile(settingsFromForm({reverse, digital, deadzone, hold, delay: 0, gain}));
      const url = URL.createObjectURL(new Blob([text], {type: 'application/json'}));
      try {
        const link = document.createElement('a');
        link.href = url; link.download = 'ss001-settings.json'; link.click();
      } finally { setTimeout(() => URL.revokeObjectURL(url), 1000); }
      message = '編集欄の5項目を設定ファイルに保存しました。本体への反映は別途必要です。';
    } catch (error) { message = error instanceof Error ? error.message : String(error); }
  }
  async function importProfile(event: Event) {
    const input = event.currentTarget as HTMLInputElement;
    const file = input.files?.[0]; input.value = '';
    if (busy || !settings || !file || !confirmDiscardEdits()) return;
    busy = true;
    try {
      if (file.size > maxProfileBytes) throw new Error('設定ファイルは4KB以下にしてください。');
      const loaded = importSettingsProfile(await file.text());
      if (lifecycle.disposed || !settings) return;
      reverse = loaded.reverse; digital = loaded.digital;
      deadzone = loaded.deadzoneCounts; hold = loaded.holdMs;
      delay = loaded.delayMs; gain = loaded.gainMilli / 1000;
      message = '設定ファイルを編集欄に読み込みました。反映するには保存操作を行ってください。';
    } catch (error) { message = error instanceof Error ? error.message : String(error); }
    finally { busy = false; lifecycle.finished(); }
  }
  async function startOffline() {
    if (busy) return;
    if (!confirmDiscardEdits()) return;
    busy = true;
    try {
      await closeForOffline(device);
      device = null;
      offlineMode = true;
      showSettings(offline.read());
      message = 'PC内シミュレーションです。USB通信・本体保存は行いません。';
    } catch (error) {
      clearClosedConnection();
      message = `接続を閉じられませんでした: ${error instanceof Error ? error.message : String(error)}`;
    } finally { busy = false; lifecycle.finished(); }
  }
  async function disconnect() {
    if (busy || offlineMode || !device) return;
    if (!confirmDiscardEdits()) return;
    busy = true;
    try {
      await closeForOffline(device);
      device = null;
      settings = null;
      message = 'HID接続を終了しました。';
    } catch (error) {
      clearClosedConnection();
      message = `接続を閉じられませんでした: ${error instanceof Error ? error.message : String(error)}`;
    } finally { busy = false; lifecycle.finished(); }
  }
  function exitOffline() {
    if (busy) return;
    if (!confirmDiscardEdits()) return;
    offlineMode = false;
    settings = null;
    message = 'シミュレーションを終了しました。';
  }
  async function reload() {
    if (!settings || busy) return;
    if (!confirmDiscardEdits()) return;
    busy = true;
    message = '';
    try {
      if (offlineMode) {
        showSettings(offline.read());
        message = 'PC内の模擬設定を再読み込みしました。';
      } else {
        const target = device;
        if (!target) throw new Error('コントローラーが接続されていません。');
        const loaded = await readSs001TurntableSettings(target);
        if (device !== target || !target.opened) throw new Error('読み込み中に接続が変わりました。');
        showSettings(loaded);
        message = 'コントローラーから設定値を再読み込みしました。';
      }
    } catch (error) {
      clearClosedConnection();
      message = error instanceof Error ? error.message : String(error);
    }
    finally { busy = false; lifecycle.finished(); }
  }
  export async function connect() {
    if (busy) return;
    if (!hardwareBringupApproved) {
      message = '実機USB接続はbring-up検証完了まで無効です。PC内シミュレーションをご利用ください。';
      return;
    }
    // Resolve unsaved edits before opening a picker or touching a HID candidate.
    if (!confirmDiscardEdits()) return;
    busy = true; message = '';
    try {
      if (!navigator.hid) throw new Error('このブラウザーはWebHIDに対応していません。');
      const selected = (await navigator.hid.requestDevice({filters:[ss001TurntableFilter]}))[0];
      if (!selected) return;
      // A picker can resolve after unmount with an already-open HID handle.
      // Release it before returning, just as for a late connect handoff.
      if (await lifecycle.discardLateConnection(selected)) return;
      const previous = offlineMode ? null : device;
      const loaded = await connectSs001TurntableDevice(selected, previous);
      if (await lifecycle.discardLateConnection(selected)) return;
      device = selected; offlineMode = false;
      showSettings(loaded);
      message = '設定を読み取りました。';
    } catch (error) {
      clearClosedConnection();
      message = error instanceof Error ? error.message : String(error);
    }
    finally { busy = false; lifecycle.finished(); }
  }
  async function apply() {
    if ((!device && !offlineMode) || !settings || busy || saveResultUnknown) return;
    if (!offlineMode && !hardwareBringupApproved) {
      message = '実機への設定送信はbring-up検証完了まで無効です。';
      return;
    }
    busy = true; message = '';
    try {
      const next = settingsFromForm({reverse, digital, deadzone, hold, delay: 0, gain});
      if (offlineMode) {
        showSettings(offline.write(next));
        message = 'PC内模擬設定を保存・読み戻しました。実機・電源断保持の検証ではありません。';
        return;
      }
      const target = device!;
      const result = await writeSs001TurntableSettings(target, next, settings);
      if (device !== target || !target.opened) {
        clearClosedConnection();
        return;
      }
      settings = next;
      message = result === 'unchanged'
        ? '設定値は既に一致しています。書込みは行いませんでした。'
        : '設定値の読み戻しが一致しました。実機の回転動作・電源断後の保持は未検証です。';
    } catch (error) {
      clearClosedConnection();
      message = error instanceof Error ? error.message : String(error);
    }
    finally { busy = false; lifecycle.finished(); }
  }
  async function enterBootloader() {
    if (busy) return;
    try {
      await requestBootloaderEntry();
    } catch (error) {
      message = error instanceof Error ? error.message : String(error);
    }
  }
  onMount(() => {
    const disconnected = (event:HIDConnectionEvent) => {
      if (event.device === device) {device=null;settings=null;message='コントローラーが切断されました。';}
    };
    navigator.hid?.addEventListener('disconnect', disconnected);
    return () => {navigator.hid?.removeEventListener('disconnect',disconnected);lifecycle.dispose(busy);};
  });
</script>
<section class="rounded-lg border p-4 space-y-3">
  <h3 class="icon-panel-heading mb-2 text-xl font-bold"><HeadingIcon kind="turntable" />ターンテーブル</h3>
  <p class="text-sm">開発中の専用ファーム向けです。純正ファームでは接続できません。</p>
  <details class="rounded border p-3"><summary class="cursor-pointer font-semibold">ファームウェア・接続情報</summary>
  <aside class="space-y-2" aria-label="ブートローダー">
    <h4 class="font-semibold">ブートローダー</h4>
    <Button variant="outline" class="rounded border px-3 py-2" onclick={enterBootloader} disabled={busy || !bootloaderEntry.available}>ブートローダーを呼び出す（検証待ち）</Button>
    <p class="text-sm">{bootloaderEntry.reason} 自動呼び出し・HEX書込みは行いません。</p>
    <p class="text-sm">参考：純正機ではB9＋B10＋B3を押したままUSB接続して更新モードに入った実測記録があります。開発ファームでの動作は未確認です。</p>
  </aside>
  </details>
  <Button variant="outline" class="rounded border px-3 py-2" onclick={connect} disabled={busy || !hardwareBringupApproved}>専用設定に接続・読取（実機検証待ち）</Button>
  {#if device && !offlineMode}
    <Button variant="outline" class="rounded border px-3 py-2" onclick={disconnect} disabled={busy}>HID接続を終了</Button>
  {/if}
  {#if offlineMode}
    <Button variant="outline" onclick={exitOffline} disabled={busy}>模擬モード終了</Button>
  {:else}
    <Button variant="outline" onclick={startOffline} disabled={busy}>PC内で動作確認（USB不使用）</Button>
  {/if}
  {#if settings}
    <div class="space-y-2">
     <div class="flex flex-wrap items-center gap-2">
      <Button variant="outline" onclick={exportProfile} disabled={busy}>編集内容を設定ファイルに保存</Button>
      <label>設定ファイルから編集欄へ読み込む<input type="file" accept=".json,application/json" onchange={importProfile} disabled={busy} /></label>
     </div>
      <p class="text-sm">ファイルの読み書きだけでは本体設定や模擬設定に反映されません。</p>
    </div>
    <p role="status" class="text-sm">{unsaved ? '未保存の変更があります。再読み込みすると編集内容は破棄されます。' : '表示中の5項目は最後に読み戻した設定と一致しています。'}</p>
    {#if saveResultUnknown}
      <p role="alert">保存結果が未確認です。この接続では再保存できません。「設定を再読み込み」で現在値を確認できます。</p>
    {/if}
    <Button variant="outline" onclick={reload} disabled={busy}>設定を再読み込み（未保存の編集を破棄）</Button>
    <fieldset class="space-y-3" disabled={busy}>
      <BeefSwitch id="ss001-reverse" label="回転方向を反転" bind:checked={reverse} disabled={busy} />
      <BeefSwitch id="ss001-digital" label="ターンテーブル入力：デジタル（B13／B14）" bind:checked={digital} disabled={busy} />
      <p class="text-sm">アナログ入力ではX軸を使用します。ボタン配置は固定です。</p>
      <BeefSlider id="tt-deadzone" label="ターンテーブル デッドゾーン（カウント）" bind:value={deadzone} min={0} max={50} disabled={busy} help="0で無効。設定数を超えた回転に追従し、感度の影響を受けません。" />
      <BeefSlider id="tt-sustain-ms" label="ターンテーブル保持時間（ms）" bind:value={hold} min={0} max={255} disabled={busy} help="回転が止まった後の入力保持時間です。0msでは保持しません。" />
      <p class="text-sm">入力ディレイは廃止予定です。保存時は旧形式の互換フィールドに0msを書き込みます。</p>
      <BeefSlider id="tt-ratio" label="ターンテーブル感度" bind:value={gain} min={0} max={2} step={0.001} disabled={busy} help="1.000が基準です。0.500で半分、2.000で2倍、0.000で回転入力を無効にします。" />
    </fieldset>
    <Button variant="outline" class="rounded border px-3 py-2" onclick={apply} disabled={busy || saveResultUnknown}>{offlineMode ? '模擬設定を保存・読み戻し' : '設定を反映'}</Button>
  {/if}
  {#if offlineMode}
   <details class="rounded border p-3"><summary class="cursor-pointer font-semibold">PC内の入力テスト</summary>
    <aside aria-label="回転入力オフラインシミュレーター" class="rounded border p-3 space-y-2">
      <h4>回転入力の模擬（PC内・実機未検証）</h4>
      <p class="text-sm">最後に保存・読み戻した設定を使用します。C開発ファームの回転モデルをPC内で再現します。1回につきエンコーダー遷移1個を入力します。実機タイミングと純正ファームとの一致は未検証です。</p>
      <label>エンコーダー遷移（-1／0／+1）<input type="number" min="-1" max="1" step="1" bind:value={motionDelta} /></label>
      <label>経過時刻（ms・単調増加）<input type="number" min="0" step="1" bind:value={motionTime} /></label>
      <Button variant="outline" class="rounded border px-3 py-2" onclick={stepMotion} disabled={busy}>回転ステップを実行</Button>
      {#if motionReport}<output>回転結果5byte：{[...motionReport].map(v => v.toString(16).padStart(2, '0').toUpperCase()).join(' ')}</output>{/if}
    </aside>
    <aside aria-label="固定ゲームパッド合成プレビュー">
      <h4>固定ゲームパッド合成（PC内模擬）</h4>
      <p>最後に保存・読み戻した設定のアナログ/デジタルモードを使用します。画面でモードを変更しただけでは切り替わりません。ターンテーブル入力は手動指定で、実回転処理の再現ではありません。</p>
      <p>適用済みモード：{settings?.digital ? 'デジタル（B13/B14）' : 'アナログ（X軸）'}</p>
      <label>固定ボタン下位byte（0〜255）<input type="number" min="0" max="255" step="1" bind:value={demoLow} /></label>
      <label>固定ボタン上位byte（0〜255）<input type="number" min="0" max="255" step="1" bind:value={demoHigh} /></label>
      <label>模擬X軸（0〜255）<input type="number" min="0" max="255" step="1" bind:value={demoAxis} /></label>
      <label>模擬TT入力
        <select bind:value={demoTt}><option value={0}>なし</option><option value={16}>B13</option><option value={32}>B14</option></select>
      </label>
      {#if demoReport}
        <output>合成5byte：{[...demoReport].map(v => v.toString(16).padStart(2, '0').toUpperCase()).join(' ')}</output>
      {:else}
        <p>固定ボタン・X軸は0〜255の整数、TT入力はなし／B13／B14を指定してください。</p>
      {/if}
    </aside>
   </details>
  {/if}
  <p role="status" class="text-sm">{message}</p>
</section>

