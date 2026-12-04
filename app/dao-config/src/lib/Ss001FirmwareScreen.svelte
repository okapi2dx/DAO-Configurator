<script lang="ts">
  import HeadingIcon from '$lib/HeadingIcon.svelte';
  import { Button } from '$lib/components/ui/button';
  import * as AlertDialog from '$lib/components/ui/alert-dialog';
  import { locale, tr } from '$lib/types/locale.svelte';

  let { onTransferred, reconnected = false }: {
    onTransferred: () => void;
    reconnected?: boolean;
  } = $props();

  let image = $state<Awaited<ReturnType<NonNullable<Window['daoNative']>['inspectSS001Firmware']>>>(null);
  let inspecting = $state(false);
  let inspectionError = $state('');
  let probing = $state(false);
  let probeStatus = $state('');
  let flashConfirmOpen = $state(false);
  let flashing = $state(false);
  let bytesSent = $state(0);
  let flashStatus = $state('');
  let flashError = $state('');

  async function flash(): Promise<void> {
    if (!image || flashing) return;
    const hash = image.transferSha256;
    flashConfirmOpen = false;
    flashing = true;
    bytesSent = 0;
    flashError = '';
    flashStatus = '';
    try {
      await window.daoNative!.flashSS001Firmware(hash, value => bytesSent = value, locale.current);
      flashStatus = tr(
        'USB転送が完了しました。USBを挿し直し、通常モードで起動することを確認してください。',
        'USB transfer finished. Reconnect the controller and check that it starts in normal mode.'
      );
      onTransferred();
    } catch (cause) {
      const message = cause instanceof Error ? cause.message : String(cause);
      flashError = message.replace(/^Error invoking remote method 'dao:ss001-flash-firmware': Error: /, '');
    } finally {
      flashing = false;
    }
  }

  async function probe(): Promise<void> {
    probing = true;
    probeStatus = '';
    try {
      const result = await window.daoNative!.probeSS001UpdateDevice();
      if (result.matchingDevices > 1) {
        probeStatus = tr('更新モードの候補が複数あります。', 'Multiple update-mode candidates found.');
      } else if (result.matchingDevices === 0) {
        probeStatus = tr('更新モードの候補が見つかりません。', 'No update-mode candidate found.');
      } else {
        probeStatus = tr('更新モードのHID候補を検出しました。', 'Update-mode HID candidate detected.') +
          ' ' + tr('入力・出力・Feature', 'Input / Output / Feature') +
          ` ${result.inputBytes} / ${result.outputBytes} / ${result.featureBytes} B`;
      }
    } catch (cause) {
      probeStatus = String(cause);
    } finally {
      probing = false;
    }
  }

  async function inspect(): Promise<void> {
    inspecting = true;
    image = null;
    inspectionError = '';
    flashStatus = '';
    flashError = '';
    try {
      image = await window.daoNative!.inspectSS001Firmware(locale.current);
    } catch (cause) {
      inspectionError = String(cause);
    } finally {
      inspecting = false;
    }
  }
</script>

<div class="space-y-4">
  <h2 class="icon-panel-heading text-xl font-bold"><HeadingIcon kind="firmware" />{tr('SS001 ファームウェア', 'SS001 Firmware')}</h2>
  <section class="settings-group space-y-2">
    <p class="text-sm text-muted-foreground">{tr(
      '書き込みモードに入るには、SS001のUSBを抜き、START・SELECT・B3の3つを同時に押したままUSBを挿し直してください。',
      'To enter update mode, unplug the SS001, then hold START, SELECT, and B3 together while plugging the USB cable back in.'
    )}</p>
    <Button variant="outline" class="action-button" onclick={probe} disabled={probing || flashing}>
      {probing ? tr('確認中…', 'Checking…') : tr('書き込みモードの接続を確認', 'Check update-mode connection')}
    </Button>
    {#if probeStatus}<p role="status">{probeStatus}</p>{/if}
  </section>
  <section class="settings-group space-y-2">
    <h3 class="font-semibold">{tr('HEXの検査', 'Inspect HEX')}</h3>
    <Button variant="outline" class="action-button" onclick={inspect} disabled={inspecting || flashing}>
      {inspecting ? tr('検査中…', 'Inspecting…') : tr('HEXを選んで検査', 'Select and inspect HEX')}
    </Button>
    {#if image}
      <dl class="text-sm">
        <dt>{tr('ファイル', 'File')}</dt><dd>{image.name}</dd>
        <dt>{tr('HEXの記録バイト数', 'Bytes recorded in HEX')}</dt><dd>{image.recordedBytes.toLocaleString()}</dd>
        <dt>{tr('アプリ領域のイメージサイズ', 'Application image size')}</dt><dd>{image.applicationBytes.toLocaleString()}</dd>
        <dt>{tr('予約領域の記録バイト数', 'Bytes recorded in reserved area')}</dt><dd>{image.reservedBytes.toLocaleString()}</dd>
        <dt>{tr('アプリ領域のSHA-256', 'Application image SHA-256')}</dt><dd class="break-all font-mono">{image.applicationSha256}</dd>
      </dl>
    {/if}
    {#if inspectionError}<p role="alert" class="text-destructive">{inspectionError}</p>{/if}
    <AlertDialog.Root bind:open={flashConfirmOpen}>
      <AlertDialog.Trigger>
        {#snippet child({ props })}
          <Button {...props} variant="outline" class="action-button" disabled={!image || inspecting || flashing}>
            {tr('直接書き込む（実験版）', 'Write directly (experimental)')}
          </Button>
        {/snippet}
      </AlertDialog.Trigger>
      <AlertDialog.Content>
        <AlertDialog.Header>
          <AlertDialog.Title>{tr('SS001のファームウェアを上書きしますか？', 'Overwrite the SS001 firmware?')}</AlertDialog.Title>
          <AlertDialog.Description>
            {image?.name}。{tr(
              '予約領域を含む16,384バイトを転送します。本体の保存設定が消える可能性があります。転送中はUSBを抜かないでください。',
              'The transfer covers all 16,384 bytes, including the reserved area. Saved settings may be erased. Keep USB connected throughout the transfer.'
            )}
          </AlertDialog.Description>
        </AlertDialog.Header>
        <AlertDialog.Footer>
          <AlertDialog.Cancel>{tr('キャンセル', 'Cancel')}</AlertDialog.Cancel>
          <AlertDialog.Action onclick={flash}>{tr('書き込みを開始', 'Start writing')}</AlertDialog.Action>
        </AlertDialog.Footer>
      </AlertDialog.Content>
    </AlertDialog.Root>
    <AlertDialog.Root open={flashing}>
      <AlertDialog.Content onEscapeKeydown={event => event.preventDefault()}>
        <AlertDialog.Header>
          <AlertDialog.Title>{tr('ファームウェアを書き込み中', 'Writing firmware')}</AlertDialog.Title>
          <AlertDialog.Description>{tr(
            '完了の通知が表示されるまで、USBを抜いたり、アプリを終了したり、PCをスリープさせたりしないでください。',
            'Keep USB connected, leave the app open, and keep the PC awake until the completion message appears.'
          )}</AlertDialog.Description>
        </AlertDialog.Header>
        <p role="status">
          {bytesSent < 16384 ? tr('転送中', 'Transferring') : tr('終了処理中', 'Finishing')}
          {bytesSent.toLocaleString()} / 16,384 B
        </p>
        <progress class="w-full" value={bytesSent} max={16384} aria-label={tr('転送の進捗', 'Transfer progress')}></progress>
      </AlertDialog.Content>
    </AlertDialog.Root>
    {#if flashStatus}<p role="status">{flashStatus}</p>{/if}
    {#if reconnected && !image}
      <p role="status">{tr('USBの再接続を確認しました。', 'USB reconnection confirmed.')}</p>
    {/if}
    {#if flashError}<p role="alert" class="text-destructive">{flashError}</p>{/if}
  </section>
</div>
