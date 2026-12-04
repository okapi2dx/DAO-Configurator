<script lang="ts">
  import { onMount } from 'svelte';
  import { Button } from '$lib/components/ui/button';
  import HeadingIcon from '$lib/HeadingIcon.svelte';
  import Switch from '$lib/Switch.svelte';
  import { tr } from '$lib/types/locale.svelte';

  let { notify }: { notify: (message: string) => void } = $props();
  let invert = $state(false);
  let disabled = $state(false);
  let running = $state(false), busy = $state(false);
  let device: HIDDevice | undefined;
  let nativeRunning = false;
  let buttons = 0, timer = 0;
  const buttonMask = 0x7f;

  function litButtons(mask: number, inverted = invert): number {
    return mask ^ (inverted ? buttonMask : 0);
  }
  function input(e: HIDInputReportEvent) {
    if (e.reportId !== 1 || e.data.byteLength !== 5) return;
    const next = e.data.getUint8(2) & 127;
    buttons = next;
  }
  function save() {
    localStorage.setItem('ss001-led', JSON.stringify({ invert, disabled }));
    notify(tr('LED設定をPCに保存しました。', 'LED settings saved on this PC.'));
    if (nativeRunning) void window.daoNative?.updateSS001Led?.(ledFlags()).catch(e => notify(String(e)));
  }

  function ledFlags(): number { return Number(invert) | (Number(disabled) << 1); }
  function setInverted(next: boolean) {
    invert = next;
    save();
  }
  function setDisabled(next: boolean) {
    disabled = next;
    save();
  }
  async function refresh(hid: HIDDevice) {
    if (device !== hid) return;
    const mask = disabled ? 0 : litButtons(buttons);
    try {
      await hid.sendReport(1, new Uint8Array([mask,0]));
      if (device === hid) timer = window.setTimeout(() => refresh(hid), 4);
    } catch (e) { if (device === hid) { await stop(); notify(String(e)); } }
  }
  async function stop() {
    const hid = device;
    device = undefined;
    clearTimeout(timer);
    running = false;
    if (nativeRunning) {
      nativeRunning = false;
      try { await window.daoNative?.stopSS001Led?.(); } catch (e) { notify(String(e)); }
    }
    if (hid) {
      hid.removeEventListener('inputreport', input);
      try { await hid.sendReport(1,new Uint8Array(2)); } catch {}
      try { await hid.close(); } catch {}
    }
  }
  async function start() {
    busy = true;
    try {
      if (window.daoNative?.startSS001Led) {
        await window.daoNative.startSS001Led(ledFlags());
        nativeRunning = true;
        running = true;
        return;
      }
      const devices = await navigator.hid.requestDevice({filters:[
        {vendorId:0x1ccf,productId:0x1018,usagePage:1,usage:4},
        {vendorId:0xfeed,productId:0,usagePage:1,usage:4},
        {vendorId:0x034c,productId:0x0368,usagePage:1,usage:4}
      ]});
      function hasLedReport(c: HIDCollectionInfo): boolean {
        return !!c.outputReports?.some(r => r.reportId === 1) || !!c.children?.some(hasLedReport);
      }
      const hid = devices.find(d =>
        (d.vendorId !== 0x034c || d.productName === 'DAO SS001') &&
        d.collections.some(c => c.usagePage === 1 && c.usage === 4 && hasLedReport(c)));
      if (!hid) throw Error(tr('LED出力対応のSS001が見つかりません。', 'No SS001 with LED output was found.'));
      await hid.open();
      buttons = 0;
      device = hid; running = true;
      hid.addEventListener('inputreport', input);
      await refresh(hid);
    } catch(e) { notify(String(e)); } finally { busy = false; }
  }
  onMount(() => {
    try {
      const saved = JSON.parse(localStorage.getItem('ss001-led') ?? '{}');
      const settings = Array.isArray(saved) ? { invert: saved[0] === buttonMask } : saved ?? {};
      invert = settings.invert === true;
      disabled = settings.disabled === true;
    } catch {}
    const unsubscribe = window.daoNative?.onSS001LedStopped?.(() => {
      nativeRunning = false;
      running = false;
    });
    return () => { unsubscribe?.(); void stop(); };
  });
</script>
<div class="settings-group">
  <h2 class="icon-panel-heading mb-2 text-xl font-bold"><HeadingIcon kind="led" />{tr('LED設定', 'LED Settings')}</h2>
  <Switch id="button-led-disable" label={tr('LEDを無効にする', 'Disable LEDs')} checked={disabled} onchange={setDisabled}>
    <p>{tr('オンにするとボタンLEDが消灯します。', 'Turns off the button LEDs when enabled.')}</p>
  </Switch>
</div>
{#if !disabled}
  <div class="settings-group">
    <h3 class="icon-panel-heading mb-2 text-xl font-bold"><HeadingIcon kind="led" />{tr('ボタンLED', 'Button LEDs')}</h3>
    <Switch id="button-led-invert" label={tr('ボタンLEDを反転', 'Invert Button LEDs')} checked={invert} onchange={setInverted}>
      <p>{tr('OFFでは押している間、ONでは離している間に点灯します。', 'OFF lights the LED while pressed. ON lights it while released.')}</p>
    </Switch>
  </div>
{/if}
<p class="mb-2 text-sm text-muted-foreground">{tr('設定はPCに保存され、対応ファームウェアでアプリの起動中に反映されます。', 'Settings are stored on this PC and applied with compatible firmware while the app is running.')}</p>
<Button variant="outline" class="action-button" disabled={busy} onclick={running ? stop : start}>
  {running ? tr('LED制御を停止', 'Stop LED control') : tr('LED制御を開始', 'Start LED control')}
</Button>
