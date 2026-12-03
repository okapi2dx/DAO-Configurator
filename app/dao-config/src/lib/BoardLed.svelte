<script lang="ts">
  import Switch from './Switch.svelte';
  import { tr } from './types/locale.svelte';
  let { keyboard, turntableLed, busy, save }: {
    keyboard: number[]; turntableLed: boolean; busy: boolean; save: (field: number, value: number) => Promise<void>;
  } = $props();
  let flags = $derived(keyboard[13] ?? 0);
</script>

<div class="settings-group">
  <h2 class="mb-4 text-xl font-bold">{tr('LED設定', 'LED Settings')}</h2>
  <Switch id="led-buttons-enabled" label={tr('ボタンLED','Button LEDs')} checked={!(flags & 2)} disabled={busy}
    onchange={enabled => save(13, (flags & ~2) | (enabled ? 0 : 2))}>
    <p>{tr('ボタンLEDの点灯をオン／オフします。', 'Turns the button LEDs on or off.')}</p>
  </Switch>
  {#if !(flags & 2)}
    <Switch label={tr('ボタンLEDを反転','Invert button LEDs')} checked={!!(flags & 1)} disabled={busy}
      onchange={v => save(13,(flags & ~1) | Number(v))}>
      <p>{tr('ボタンを離している間に点灯し、押している間に消灯します。', 'Lights while released and turns off while pressed.')}</p>
    </Switch>
  {/if}
  {#if turntableLed}
    <Switch id="led-turntable-enabled" label={tr('ターンテーブルLED','Turntable LED')} checked={!(flags & 4)} disabled={busy}
      onchange={v => save(13,(flags & ~4) | (v ? 0 : 4))}>
      <p>{tr('ターンテーブルLEDをオン／オフします。', 'Turns the turntable LED on or off.')}</p>
    </Switch>
  {/if}
</div>
