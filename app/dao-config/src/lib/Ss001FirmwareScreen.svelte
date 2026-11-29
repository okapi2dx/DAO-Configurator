<script lang="ts">
  import HeadingIcon from '$lib/HeadingIcon.svelte';
  import { Button } from '$lib/components/ui/button';
  import * as AlertDialog from '$lib/components/ui/alert-dialog';
  import { tr } from '$lib/types/locale.svelte';

  let selected = $state<Awaited<ReturnType<NonNullable<Window['daoNative']>['selectSS001Firmware']>>>(null);
  let busy = $state(false);
  let error = $state('');
  let status = $state('');
  let confirmOpen = $state(false);

  async function select(): Promise<void> {
    busy = true;
    selected = null;
    error = '';
    status = '';
    try {
      selected = await window.daoNative!.selectSS001Firmware();
      if (selected) status = tr('公式HEXと更新ツールの照合が完了しました。', 'Official firmware and updater hashes verified.');
    } catch (cause) {
      error = String(cause);
    } finally {
      busy = false;
    }
  }

  async function launch(): Promise<void> {
    confirmOpen = false;
    if (busy || !selected) return;
    busy = true;
    error = '';
    try {
      await window.daoNative!.launchSS001Updater();
      status = tr('DAOupdate.exeを起動しました。更新ツールでSS001_v1.23.hexを選び、SS001本体を接続して操作してください。', 'DAOupdate.exe launched. Select SS001_v1.23.hex in the updater and connect the SS001 device.');
    } catch (cause) {
      error = String(cause);
    } finally {
      busy = false;
    }
  }
</script>

<div class="space-y-4">
  <h2 class="icon-panel-heading text-xl font-bold"><HeadingIcon kind="firmware" />{tr('SS001 V1.23 ファームウェア', 'SS001 V1.23 Firmware')}</h2>
  <p>{tr('GAMO2 / DJ DAO SS001専用の公式書き込みツールを起動できます。', 'Launch the official GAMO2 / DJ DAO SS001 updater.')}</p>
  <div class="settings-group space-y-2">
    <h3 class="font-semibold">{tr('1. 公式ファイルを照合', '1. Verify official files')}</h3>
    <p>{tr('展開したフォルダーのSS001_v1.23.hexを選択してください。同じフォルダーにDAOupdate.exeが必要です。両ファイルをSHA-256で照合します。', 'Select SS001_v1.23.hex from the extracted folder. DAOupdate.exe must be beside it. SHA-256 is checked for both files.')}</p>
    <Button variant="outline" class="action-button" onclick={select} disabled={busy}>{tr('SS001のHEXを選択', 'Select SS001 HEX')}</Button>
    {#if selected}
      <p>{tr('選択済み', 'Selected')}: {selected.name}（{selected.bytes.toLocaleString()} {tr('バイト', 'bytes')}）</p>
      <p>{tr('更新ツール', 'Updater')}: {selected.updaterName} / V{selected.version} ✓</p>
    {/if}
  </div>
  <div class="settings-group space-y-2">
    <h3 class="font-semibold">{tr('2. 公式更新ツールを開く', '2. Open vendor updater')}</h3>
    <p>{tr('実際の書き込みはDAOupdate.exeで行います。更新ツールの画面でHEXを指定し、SS001本体を接続して操作してください。', 'Flashing takes place in DAOupdate.exe. Select the HEX there and connect the SS001 hardware.')}</p>
    <AlertDialog.Root bind:open={confirmOpen}>
      <AlertDialog.Trigger>
        {#snippet child({ props })}
          <Button {...props} variant="outline" class="action-button" disabled={busy || !selected}>{tr('DAOupdate.exeを起動', 'Launch DAOupdate.exe')}</Button>
        {/snippet}
      </AlertDialog.Trigger>
      <AlertDialog.Content>
        <AlertDialog.Header>
          <AlertDialog.Title>{tr('SS001専用更新ツールを起動しますか？', 'Launch the SS001 vendor updater?')}</AlertDialog.Title>
          <AlertDialog.Description>{tr('DAO SS001 Entry Model用の公式更新ツールを起動します。', 'This opens the official updater for the DAO SS001 Entry Model.')}</AlertDialog.Description>
        </AlertDialog.Header>
        <AlertDialog.Footer>
          <AlertDialog.Cancel>{tr('キャンセル', 'Cancel')}</AlertDialog.Cancel>
          <AlertDialog.Action class="action-button" onclick={launch}>{tr('起動する', 'Launch')}</AlertDialog.Action>
        </AlertDialog.Footer>
      </AlertDialog.Content>
    </AlertDialog.Root>
  </div>
  <p class="text-sm text-muted-foreground">{tr('ファームウェアの更新は公式のDAOupdate.exeで行います。', 'Firmware updates are performed with the official DAOupdate.exe utility.')}</p>
  {#if status}<p role="status">{status}</p>{/if}
  {#if error}<p role="alert" class="text-destructive">{error}</p>{/if}
</div>
