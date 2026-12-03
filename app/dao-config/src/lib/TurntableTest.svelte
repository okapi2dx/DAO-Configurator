<script lang="ts">
  import { tr } from '$lib/types/locale.svelte';
  import HelpText from '$lib/HelpText.svelte';
  import { isSs001GamepadId } from '$lib/types/ss001-gamepad';

  let { active, digital, initialSensorAB = null, gamepadSample = null }: { active: boolean; digital: boolean; initialSensorAB?: number | null; gamepadSample?: { axis: number; buttons: number } | null } = $props();
  let fallbackValue = $state<number | null>(null);
  let fallbackButtons = $state<number | null>(null);
  const value = $derived(active ? gamepadSample?.axis ?? fallbackValue : null);
  const daoButtons = $derived(active ? gamepadSample ? (gamepadSample.buttons >> 8) & 0x30 : fallbackButtons : null);
  const dao = true, supported = true;
  const daoPhaseSample: number | null | undefined = undefined;
  let liveSensorAB = $state<number | null>(null);
  const sensorAB = $derived(active ? liveSensorAB ?? initialSensorAB : null);
  const phaseA = $derived(sensorAB === null ? null : (sensorAB >> 1) & 1);
  const phaseB = $derived(sensorAB === null ? null : sensorAB & 1);

  $effect(() => {
    if (!active) {
      fallbackValue = null;
      liveSensorAB = null;
      fallbackButtons = null;
      return;
    }

    const stopMonitoring = window.daoNative?.monitorSS001Phases?.(sample => {
      liveSensorAB = sample;
    });

    let frame: number;
    function pollGamepad(): void {
      frame = requestAnimationFrame(pollGamepad);
      let devices: Gamepad[];
      try {
        devices = Array.from(navigator.getGamepads?.() ?? [])
          .filter((pad): pad is Gamepad => !!pad?.connected && isSs001GamepadId(pad.id));
      } catch {
        fallbackValue = null;
        fallbackButtons = null;
        return;
      }

      if (devices.length !== 1 || !devices[0].axes.length) {
        fallbackValue = null;
        fallbackButtons = null;
        return;
      }

      const axis = devices[0].axes[0];
      fallbackButtons = (devices[0].buttons[12]?.pressed ? 0x10 : 0) | (devices[0].buttons[13]?.pressed ? 0x20 : 0);
      fallbackValue = Number.isFinite(axis)
        ? Math.round((Math.max(-1, Math.min(1, axis)) + 1) * 127.5)
        : null;
    }

    pollGamepad();
    return () => {
      cancelAnimationFrame(frame);
      stopMonitoring?.();
    };
  });
</script>

<section class="mb-5 rounded-lg border p-3" aria-label={tr('X軸', 'X axis')}>
  <div class="mb-3 flex items-center justify-between gap-3">
    <div class="flex items-center gap-2">
      <span class="font-medium">{tr('X軸', 'X axis')}</span>
      <HelpText label={tr('X軸', 'X axis')} wrap>
        <p>{tr('感度・デッドゾーンなどを反映したX軸値です。', 'Shows the X-axis value after sensitivity, deadzone and other settings.')}</p>
        {#if !dao}<p>{tr('停止後も、設定した保持時間は入力が続きます。', 'Input continues after stopping for the configured hold time.')}</p>{/if}
        <p>{digital && dao ? tr('デジタル設定中はX軸を中央に固定し、回転方向をB13／B14で送ります。', 'In digital mode, X is centered and rotation is sent on B13/B14.') : digital ? tr('デジタル設定中は確認用の値です。ゲームにはB13/B14を送ります。', 'In digital mode this is a preview; B13/B14 are sent to the game.') : tr('値は0～255で、端に達すると反対側へ戻ります。', 'Values wrap from one end of the 0–255 range to the other.')}</p>
      </HelpText>
    </div>
    <div class="flex items-center gap-4">
      <output data-testid="turntable-phases" class="shrink-0 whitespace-nowrap font-mono text-sm tabular-nums">
        <span class="text-muted-foreground">{tr('A/B相', 'A/B phase')}</span>
        <span class:font-bold={phaseA === 1}>{phaseA ?? '—'}</span>/<span class:font-bold={phaseB === 1}>{phaseB ?? '—'}</span>
      </output>
      {#if dao && digital}
        <output data-testid="turntable-buttons" class="font-mono text-sm tabular-nums">
          <span class:font-bold={Boolean(daoButtons && (daoButtons & 0x10))}>B13 {daoButtons === null ? '—' : Number(Boolean(daoButtons & 0x10))}</span>
          <span class:font-bold={Boolean(daoButtons && (daoButtons & 0x20))}>B14 {daoButtons === null ? '—' : Number(Boolean(daoButtons & 0x20))}</span>
        </output>
      {/if}
      <output data-testid="turntable-value" class="shrink-0 whitespace-nowrap font-mono text-lg tabular-nums"><span class="axis-count">{value ?? '—'}</span> <span class="text-sm text-muted-foreground">/ 255</span></output>
    </div>
  </div>
  <div role="meter" aria-label={tr('設定反映後のX軸', 'X axis after all settings')} aria-valuemin={0} aria-valuemax={255} aria-valuenow={value ?? undefined} aria-valuetext={value === null ? tr('未取得', 'Unavailable') : String(value)} class="relative mx-2 h-2 rounded-full bg-muted">
    <div class="h-full rounded-full bg-primary" style:width={`${(value ?? 0) / 255 * 100}%`}></div>
    {#if value !== null}<div class="absolute top-1/2 h-4 w-4 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-background bg-primary shadow" style:left={`${value / 255 * 100}%`}></div>{/if}
  </div>
  <div class="axis-scale mx-2 mt-2" aria-hidden="true">
    {#each Array.from({ length: 52 }, (_, i) => i * 5) as tick}
      <span class="axis-tick" class:major={tick % 10 === 0 || tick === 255} style:left={`${tick / 255 * 100}%`}></span>
    {/each}
    {#each [0, 32, 64, 96, 128, 160, 192, 224, 255] as tick}
      <span class="axis-label" class:first={tick === 0} class:last={tick === 255} style:left={`${tick / 255 * 100}%`}>{tick}</span>
    {/each}
  </div>
  {#if dao && daoPhaseSample === null}<p class="mt-2 text-sm text-muted-foreground">{tr('A/B相の表示にはREV9654が必要です。', 'Update to REV9654 to display A/B phases.')}</p>{/if}
  {#if dao && sensorAB !== null}<p class="mt-2 text-sm text-muted-foreground">{tr('A/B相を確認するには、ターンテーブルをゆっくり回してください。', 'Turn the turntable slowly to observe A/B phase changes.')}</p>{/if}
  {#if !supported}<p class="mt-2 text-sm">{tr('表示するにはファームウェアV1.00以降へ更新してください。', 'Update to firmware V1.00 or later to enable this display.')}</p>{/if}
</section>

<style>
  .axis-count { display: inline-block; width: 3ch; text-align: right; }
  .axis-scale { position: relative; height: 28px; color: var(--muted-foreground); }
  .axis-tick { position: absolute; top: 0; height: 4px; border-left: 1px solid currentColor; opacity: .55; }
  .axis-tick.major { height: 7px; opacity: .85; }
  .axis-label { position: absolute; top: 10px; transform: translateX(-50%); font-size: 10px; line-height: 1; font-variant-numeric: tabular-nums; }
  .axis-label.first { transform: none; }
  .axis-label.last { transform: translateX(-100%); }
  @media (max-height: 620px) {
    section { padding: 8px; }
    section > .mb-3 { margin-bottom: 8px; }
    .axis-scale { height: 24px; }
  }
</style>
