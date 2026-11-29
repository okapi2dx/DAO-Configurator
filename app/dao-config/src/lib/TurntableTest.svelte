<script lang="ts">
  import { tr } from '$lib/types/locale.svelte';
  import { isSs001GamepadId } from '$lib/types/ss001-gamepad';

  let { active, digital }: { active: boolean; digital: boolean } = $props();
  let value = $state<number | null>(null);
  let sensorAB = $state<number | null>(null);
  const phaseA = $derived(sensorAB === null ? null : (sensorAB >> 1) & 1);
  const phaseB = $derived(sensorAB === null ? null : sensorAB & 1);

  $effect(() => {
    if (!active) {
      value = null;
      sensorAB = null;
      return;
    }

    const stopMonitoring = window.daoNative?.monitorSS001Phases?.(sample => {
      sensorAB = sample;
    });

    function pollGamepad(): void {
      let devices: Gamepad[];
      try {
        devices = Array.from(navigator.getGamepads?.() ?? [])
          .filter((pad): pad is Gamepad => !!pad?.connected && isSs001GamepadId(pad.id));
      } catch {
        value = null;
        return;
      }

      if (devices.length !== 1 || !devices[0].axes.length) {
        value = null;
        return;
      }

      const axis = devices[0].axes[0];
      value = Number.isFinite(axis)
        ? Math.round((Math.max(-1, Math.min(1, axis)) + 1) * 127.5)
        : null;
    }

    pollGamepad();
    const interval = setInterval(pollGamepad, 33);
    return () => {
      clearInterval(interval);
      stopMonitoring?.();
    };
  });
</script>

<section class="turntable-monitor" aria-label={tr('ターンテーブルテスト', 'Turntable Test')}>
  <div class="monitor-heading">
    <h3>{tr('ターンテーブルテスト', 'Turntable Test')}</h3>
    <div class="readouts">
      <output data-testid="turntable-phases">
        <span>{tr('A/B相', 'A/B phase')}</span>
        <strong>{phaseA ?? '—'}/{phaseB ?? '—'}</strong>
      </output>
      <output data-testid="turntable-value">
        <span>{tr('X軸', 'X axis')}</span>
        <strong>{digital ? '128' : value ?? '—'}</strong>
        <small>/ 255</small>
      </output>
    </div>
  </div>
  <div class="meter" role="meter" aria-label={tr('X軸入力', 'X axis input')} aria-valuemin={0} aria-valuemax={255} aria-valuenow={digital ? 128 : value ?? undefined}>
    <span style:width={(digital ? 128 : value ?? 0) / 255 * 100 + '%'}></span>
  </div>
  <p class="hint">
    {digital
      ? tr('デジタル入力中です。回転方向はB13／B14で送信されます。', 'Digital input is active. Rotation direction is sent on B13/B14.')
      : tr('ターンテーブルを回すとX軸の入力値が表示されます。', 'Turn the turntable to view the X-axis input value.')}
  </p>
</section>

<style>
  .turntable-monitor { padding: 16px; border: 1px solid var(--border); border-radius: 14px; background: var(--card); }
  .monitor-heading { display: flex; justify-content: space-between; align-items: center; gap: 16px; margin-bottom: 14px; }
  h3 { font-size: 16px; font-weight: 800; }
  .readouts { display: flex; align-items: center; gap: 18px; }
  output { display: flex; align-items: baseline; gap: 7px; font-variant-numeric: tabular-nums; }
  output span, output small { color: var(--muted-foreground); font-size: 11px; }
  output strong { font-size: 16px; }
  .meter { height: 9px; overflow: hidden; border-radius: 999px; background: var(--muted); }
  .meter span { display: block; height: 100%; border-radius: inherit; background: var(--primary); transition: width 60ms linear; }
  .hint { margin-top: 10px; color: var(--muted-foreground); font-size: 12px; }
  @media (max-width: 640px) { .monitor-heading { align-items: flex-start; flex-direction: column; } }
</style>
