<script lang="ts">
  import { onMount } from 'svelte';
  import { ss001TurntableFilter, isSs001TurntableDevice, readSs001TurntableSettings, writeSs001TurntableSettings } from './types/ss001-turntable-connection';
  import type { Ss001TurntableSettings } from './ss001-settings/types/ss001-turntable-settings';
  let device = $state<HIDDevice | null>(null);
  let settings = $state<Ss001TurntableSettings | null>(null);
  let reverse = $state(false), digital = $state(false);
  let deadzone = $state<number | undefined>(0), hold = $state<number | undefined>(0), delay = $state<number | undefined>(0), gain = $state<number | undefined>(1);
  let busy = $state(false);
  let message = $state('');
  async function connect() {
    busy = true; message = '';
    try {
      if (!navigator.hid) throw new Error('このブラウザーはWebHIDに対応していません。');
      const selected = (await navigator.hid.requestDevice({filters:[ss001TurntableFilter]}))[0];
      if (!selected) return;
      if (!isSs001TurntableDevice(selected)) throw new Error('SS001専用ファームの設定機能が見つかりません。');
      if (!selected.opened) await selected.open();
      if (device && device !== selected && device.opened) await device.close();
      device = selected; settings = null;
      const loaded = await readSs001TurntableSettings(selected);
      if (device !== selected || !selected.opened) return;
      settings = loaded; reverse = loaded.reverse; digital = loaded.digital;
      deadzone = loaded.deadzoneCounts; hold = loaded.holdMs; delay = loaded.delayMs; gain = loaded.gainMilli / 1000;
      message = '設定を読み取りました。';
    } catch (error) { message = error instanceof Error ? error.message : String(error); }
    finally { busy = false; }
  }
  async function apply() {
    if (!device || !settings || busy) return;
    busy = true; message = '';
    try {
      const target = device;
      if (gain === undefined || !Number.isFinite(gain) || gain < 0 || gain > 2) throw new Error('感度は0.000〜2.000で指定してください。');
      if (Math.abs(gain * 1000 - Math.round(gain * 1000)) > 1e-8) throw new Error('感度は0.001刻みで指定してください。');
      const next: Ss001TurntableSettings = {reverse, digital, deadzoneCounts: deadzone as number, holdMs: hold as number, delayMs: delay as number, gainMilli: Math.round(gain * 1000)};
      await writeSs001TurntableSettings(target, next);
      if (device !== target || !target.opened) return;
      settings = next;
      message = '設定値の読み戻しが一致しました。実機の回転動作・電源断後の保持は未検証です。';
    } catch (error) { message = error instanceof Error ? error.message : String(error); }
    finally { busy = false; }
  }
  onMount(() => {
    const disconnected = (event:HIDConnectionEvent) => {
      if (event.device === device) {device=null;settings=null;message='コントローラーが切断されました。';}
    };
    navigator.hid?.addEventListener('disconnect', disconnected);
    return () => {navigator.hid?.removeEventListener('disconnect',disconnected);if(device?.opened)void device.close();};
  });
</script>
<section class="rounded-lg border p-4 space-y-3">
  <h3 class="font-semibold">SS001 ターンテーブル設定</h3>
  <p class="text-sm">開発中の専用ファーム向けです。純正ファームでは接続できません。</p>
  <button class="rounded border px-3 py-2" onclick={connect} disabled={busy}>専用設定に接続・読取</button>
  {#if settings}
    <fieldset class="space-y-3" disabled={busy}>
      <label class="flex items-center gap-2"><input type="checkbox" bind:checked={reverse} />回転方向を反転</label>
      <label class="flex items-center gap-2"><input type="checkbox" bind:checked={digital} />デジタル入力（B13／B14）</label>
      <p class="text-sm">オフでは回転をX軸で送信します。</p>
      <label class="block">デッドゾーン（カウント）<input class="rounded border p-2" type="number" min="0" max="50" step="1" bind:value={deadzone} /></label>
      <p class="text-sm">0で無効。設定数を超えた回転に追従し、感度の影響を受けません。</p>
      <label class="block">保持時間（ms）<input class="rounded border p-2" type="number" min="0" max="255" step="1" bind:value={hold} /></label>
      <label class="block">入力ディレイ（ms）<input class="rounded border p-2" type="number" min="0" max="255" step="1" bind:value={delay} /></label>
      <label class="block">感度（倍率）<input class="rounded border p-2" type="number" min="0" max="2" step="0.001" bind:value={gain} /></label>
      <p class="text-sm">1.000が基準、0.000で回転入力を無効にします。</p>
    </fieldset>
    <button class="rounded border px-3 py-2" onclick={apply} disabled={busy}>設定を反映</button>
  {/if}
  <p role="status" class="text-sm">{message}</p>
</section>
