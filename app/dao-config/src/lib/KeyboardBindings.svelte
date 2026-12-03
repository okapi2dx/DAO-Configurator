<script lang="ts">
  import { tr } from './types/locale.svelte';
  import HelpText from './HelpText.svelte';
  import { keyboardUsages } from './types/keyboard-usages';
  let { keyboard, disabled, save }: {
    keyboard: number[]; disabled: boolean; save: (field: number, value: number) => void;
  } = $props();
  const slots = $derived([
    ...Array.from({length:7}, (_,i) => ({ field: i + 1, label: 'B' + (i + 1) })),
    { field: 9, label: 'START' },
    { field: 10, label: 'SELECT' },
    { field: 15, label: tr('ターンテーブル↑', 'Turntable ↑') },
    { field: 16, label: tr('ターンテーブル↓', 'Turntable ↓') }
  ]);
</script>

<div class="mb-4 flex items-center gap-2">
  <h2 class="text-xl font-bold">{tr('キー割り当て', 'Key bindings')}</h2>
  <HelpText label={tr('キー割り当て', 'Key bindings')}><p>{tr('キーボードモードで、各ボタンやターンテーブルに割り当てるキーを設定します。', 'Choose the keys assigned to each button and turntable direction in keyboard mode.')}</p></HelpText>
</div>
{#if keyboard.length !== 17}
  <p>{tr('キーボード対応ファームの本体を接続してください。', 'Connect a controller with keyboard firmware.')}</p>
{:else}
  <div class="bindings">
    {#each slots as { field, label } (field)}
      <label>
        <span>{label}</span>
        <select class="rounded-md border border-input bg-background px-2 py-1" value={keyboard[field]} {disabled}
          onchange={e => save(field, Number(e.currentTarget.value))}>
          <option value={0}>{tr('未割り当て', 'Unassigned')}</option>
          {#if keyboard[field] && !keyboardUsages.some(([id]) => id === keyboard[field])}<option value={keyboard[field]}>HID {keyboard[field]}</option>{/if}
          {#each keyboardUsages as [id, name]}<option value={id}>{name}</option>{/each}
        </select>
      </label>
    {/each}
  </div>
{/if}
<style>
  .bindings {display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}
  label {display:grid;gap:4px;font-weight:600}
  select {width:100%;font-weight:400}
</style>
