<script lang="ts">
  import { Button } from '$lib/components/ui/button';
  import * as Dialog from '$lib/components/ui/alert-dialog';
  import { tr } from '$lib/types/locale.svelte';
  let { mode, mcu = '', connected = false }: { mode: 0 | 1 | null; mcu?: string; connected?: boolean } = $props();
  const avr = $derived(mcu === 'AT90USB1286');
  const rp = $derived(mcu === 'RP2354B');
  const dx = $derived(mode === 1);
  const modeName = $derived(dx ? 'DXOLLER' : 'Beefboard');
  const combinations = [
    ['B1＋B7＋E1', 'ターンテーブルの回転方向を反転', 'Reverse turntable direction'],
    ['B2＋E1＋E4', 'ターンテーブルのLED効果を切替', 'Cycle turntable LED effect'],
    ['B7＋E1＋E4', 'デッドゾーンを1カウント増やす', 'Increase deadzone by one count'],
    ['B5＋E1＋E4', 'デッドゾーンを1カウント減らす', 'Decrease deadzone by one count'],
    ['B1＋E1＋E4', '感度倍率を0.100増やす（上限2.000）', 'Increase sensitivity by 0.100 (maximum 2.000)'],
    ['B3＋E1＋E4', '感度倍率を0.100減らす（下限0.000）', 'Decrease sensitivity by 0.100 (minimum 0.000)'],
    ['B6＋E1＋E3', 'ライトバーのLED効果を切替', 'Cycle light bar LED effect'],
    ['B4＋E1＋E4', 'LEDの有効／無効を切替', 'Toggle LEDs'],
  ];
</script>

<Dialog.Root>
  <div class="combo-card" aria-label={tr('ボタンコンボ', 'Button combinations')}>
    <div><span>{tr('ボタンコンボ', 'Button combinations')}</span><strong>{connected || mode !== null ? modeName : '—'}</strong></div>
    <Dialog.Trigger>{#snippet child({props})}<Button {...props} variant="outline" size="sm" disabled={!connected && mode === null}>{tr('ヘルプを表示', 'Show help')}</Button>{/snippet}</Dialog.Trigger>
  </div>
  <Dialog.Content class="sm:max-w-[680px] max-h-[85vh] overflow-y-auto">
    <Dialog.Header>
      <Dialog.Title>{modeName}{tr('のボタンコンボ', ' button combinations')}</Dialog.Title>
      <Dialog.Description>{tr('E1〜E4は基板のE1〜E4端子に対応します。ゲームパッド上の初期割り当てはボタン9〜12です。コンボはゲーム内のキー割り当てではなく、基板の端子名で操作します。', 'E1–E4 refer to the board terminals labeled E1–E4. Their default gamepad assignments are buttons 9–12. Use board terminal labels for combinations, regardless of game key bindings.')}</Dialog.Description>
    </Dialog.Header>
    {#if dx}
      <p class="text-sm">{tr('設定の変更はDXOLLER Optionsから行ってください。以下のFn操作はLR2モードで、対応する拡張機能を有効にした場合に使えます。', 'Change settings in DXOLLER Options. The following Fn controls require LR2 mode and the corresponding extension enabled.')}</p>
      <table><thead><tr><th>{tr('操作', 'Action')}</th><th>{tr('動作', 'Result')}</th></tr></thead><tbody>
        <tr><td>E1＋{tr('スクラッチ', 'scratch')}</td><td>{tr('Fn1のホイール操作を送信', 'Send Fn1 mouse-wheel input')}</td></tr>
        <tr><td>E2＋{tr('スクラッチ', 'scratch')}</td><td>{tr('「6」＋上下矢印を送信（LR2レーンカバー操作用）', 'Send “6” and up/down arrows for LR2 lane-cover control')}</td></tr>
        <tr><td>{tr('E1／E2を単押し', 'Tap E1 / E2')}</td><td>{tr('回さずに離すと、設定したFn1／Fn2キーを送信', 'Release without scratching to send the configured Fn1 / Fn2 key')}</td></tr>
      </tbody></table>
    {:else if avr}
      <p class="text-sm">{tr('以下の組み合わせだけを約1秒押し続け、操作後に離してください。', 'Hold only the listed combination for about one second, then release.')}</p>
      <table><thead><tr><th>{tr('ボタン', 'Buttons')}</th><th>{tr('変更内容', 'Setting')}</th></tr></thead><tbody>
        {#each combinations as row}<tr><td>{row[0]}</td><td>{tr(row[1],row[2])}</td></tr>{/each}
      </tbody></table>
      <p class="text-sm">{tr('次の操作はボタンを押したままターンテーブルを回します。現在のLED効果で対応する色成分だけ変更されます。', 'For these controls, hold the buttons and turn the turntable. Available color channels depend on the current LED effect.')}</p>
      <table><tbody><tr><td>B2＋E4＋{tr('回転', 'turn')}</td><td>{tr('色相を調整', 'Adjust hue')}</td></tr><tr><td>B4＋E4＋{tr('回転', 'turn')}</td><td>{tr('彩度を調整', 'Adjust saturation')}</td></tr><tr><td>B6＋E4＋{tr('回転', 'turn')}</td><td>{tr('明るさを調整', 'Adjust brightness')}</td></tr></tbody></table>
      <p class="text-sm font-medium">{tr('押したままUSBを接続する操作', 'Hold while connecting USB')}</p>
      <p class="text-xs text-muted-foreground">{tr('入力方式を指定して起動する場合は、USBモードをBeefboardに保存してから操作してください。', 'Save Beefboard as the USB mode before selecting an input type at startup.')}</p>
      <table><tbody>
        <tr><td>B1＋E1</td><td>{tr('Beefboardのジョイスティック入力で起動', 'Start Beefboard joystick input')}</td></tr>
        <tr><td>B2＋E1</td><td>{tr('Beefboardのキーボード入力で起動', 'Start Beefboard keyboard input')}</td></tr>
        <tr><td>B1＋E2</td><td>{tr('Entry互換のジョイスティック入力で起動', 'Start Entry-compatible joystick input')}</td></tr>
        <tr><td>B2＋E2</td><td>{tr('Entry互換のキーボード入力で起動', 'Start Entry-compatible keyboard input')}</td></tr>
        <tr><td>B1＋B2</td><td>{tr('DFUブートローダーで起動', 'Start the DFU bootloader')}</td></tr>
      </tbody></table>
    {:else if rp}
      <p class="text-sm">{tr('現在のRP2354B版には、入力やLED設定を変更する本体ボタンコンボはありません。Beefconfigから設定してください。', 'This RP2354B firmware has no board button combinations for editing input or LED settings. Use Beefconfig.')}</p>
    {:else}
      <p class="text-sm">{tr('基板を接続すると、AT90USB1286／RP2354Bの実装に合った本体操作を表示します。', 'Connect the board to show controls matching its AT90USB1286 or RP2354B firmware.')}</p>
    {/if}
    {#if mode !== null}
      <p class="text-sm font-medium">{tr('起動時のUSBモード切替', 'USB mode at startup')}</p>
      <table><tbody><tr><td>B3＋E1</td><td>{tr('押したままUSB接続：今回だけDXOLLERで起動', 'Hold while connecting USB: start DXOLLER for this boot')}</td></tr><tr><td>B4＋E1</td><td>{tr('押したままUSB接続：今回だけBeefboardで起動', 'Hold while connecting USB: start Beefboard for this boot')}</td></tr></tbody></table>
      <p class="text-xs text-muted-foreground">{tr('起動時の操作は保存済みモードを変更しません。次回以降も使うモードは「USBモード」の切替から保存してください。', 'Startup combinations do not change the saved mode. Use USB mode switching to save your choice.')}</p>
    {/if}
    <Dialog.Footer><Dialog.Cancel>{tr('閉じる', 'Close')}</Dialog.Cancel></Dialog.Footer>
  </Dialog.Content>
</Dialog.Root>
<style>
  .combo-card {display:flex;align-items:center;justify-content:space-between;gap:12px;padding:16px 18px;border:1px solid var(--border);border-radius:8px;background:var(--card);min-width:0;}
  .combo-card div {display:flex;flex-direction:column;gap:7px;}
  .combo-card span {font-size:12px;color:var(--muted-foreground);}
  .combo-card strong {font-size:14px;font-weight:700;}
  table {width:100%;border-collapse:collapse;font-size:13px;}
  th,td {padding:9px 10px;text-align:left;border-bottom:1px solid var(--border);vertical-align:top;}
  td:first-child {white-space:nowrap;width:36%;font-weight:600;}
</style>
