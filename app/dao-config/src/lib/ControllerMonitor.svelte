<script lang="ts">
 import HeadingIcon from '$lib/HeadingIcon.svelte';
 import { tr } from '$lib/types/locale.svelte';
 import { isSs001GamepadId } from '$lib/types/ss001-gamepad';
 let { gamepadSample = null, digital = false }: { gamepadSample?: { axis: number; buttons: number } | null; digital?: boolean } = $props();
 let fallbackButtons = $state<boolean[] | null>(null);
 let fallbackAxis = $state<number | null>(null);
 const buttons = $derived(gamepadSample
  ? Array.from({ length: 14 }, (_, bit) => Boolean(gamepadSample.buttons & (1 << bit)))
  : fallbackButtons);
 const axis = $derived(gamepadSample?.axis ?? fallbackAxis);
 let side = $state('1P');
 const keys = [
  { label: 'B1', index: 0, x: 272, y: 168 },
  { label: 'B2', index: 1, x: 293, y: 112 },
  { label: 'B3', index: 2, x: 314, y: 168 },
  { label: 'B4', index: 3, x: 335, y: 112 },
  { label: 'B5', index: 4, x: 355, y: 168 },
  { label: 'B6', index: 5, x: 376, y: 112 },
  { label: 'B7', index: 6, x: 397, y: 168 },
  { label: 'E1', index: 8, x: 272, y: 29 },
  { label: 'E2', index: 9, x: 397, y: 29 }
 ];
 const pressed = $derived((buttons ?? []).flatMap((v,i) => v ? ['B' + (i+1)] : []));
 $effect(() => {
  let frame: number;
  function poll() {
   frame = requestAnimationFrame(poll);
   let pads: Gamepad[];
   try { pads = Array.from(navigator.getGamepads?.() ?? []).filter((p): p is Gamepad => !!p?.connected && isSs001GamepadId(p.id)); }
   catch { pads = []; }
   if (pads.length !== 1) { fallbackButtons = null; fallbackAxis = null; return; }
   fallbackButtons = Array.from(pads[0].buttons, b => b.pressed);
   const value = pads[0].axes[0];
   fallbackAxis = Number.isFinite(value) ? Math.round((Math.max(-1,Math.min(1,value))+1)*127.5) : null;
  }
  poll();
  return () => cancelAnimationFrame(frame);
 });
</script>
<section aria-label={tr('コントローラーモニター','Controller Monitor')}>
 <div class="monitor-heading"><strong class="icon-panel-heading"><HeadingIcon kind="monitor" />{tr('コントローラーモニター','Controller Monitor')}</strong><span class="text-muted-foreground text-sm">{buttons ? tr('入力取得中','Monitoring inputs') : tr('入力待機中','Waiting for input')}</span></div>
 <div class="monitor-layout">
  <div class="monitor-panels">
   <div class="panel panel-primary"><strong>{tr('入力状態','Input state')}</strong><div class="status-list">
    <div class="status-row"><span>{tr('X軸','X Axis')}</span><b>{axis === null ? '---' : String(axis).padStart(3,'0')}/255</b></div>
    <div class="status-row pressed-row"><span>{tr('割当先','Destination')}</span><b class="pressed-value"><span class="pressed-line">{pressed.length ? pressed.join(' ') : '—'}</span></b></div>
   </div></div>
   <div class="panel panel-primary"><strong>{tr('LEDプレビュー','LED Preview')}</strong><div class="status-list">
    <div class="status-row"><span>{tr('ターンテーブル','Turntable')}</span><b>—</b></div>
    <div class="status-row"><span>{tr('センターバー','Light bar')}</span><b>—</b></div>
   </div></div>
   <div class="panel panel-layout"><strong>{tr('表示する配置','Layout')}</strong><div class="side-buttons">{#each ['1P','2P'] as s}<button class:selected={side === s} aria-pressed={side === s} onclick={() => side = s}>{s}</button>{/each}</div></div>
  </div>
  <div class="stage"><div class="stage-title">{side}</div>
   <div class="device-drawing" class:second={side === '2P'}>
    <svg class="controller-graphic" viewBox="0 14 459 220" role="img" aria-label={tr('コントローラーの入力状態', 'Controller input state')}>
     <rect x="0" y="14" width="459" height="220" rx="10" fill="#c4ced8" />
     <rect x="5" y="19" width="229" height="209" rx="5" fill="#e8edf2" />
     <rect x="249" y="19" width="204" height="209" rx="5" fill="#e8edf2" />
     <circle cx="109.5" cy="123.5" r="96" fill="#7b8797" />
     <circle cx="109.5" cy="123.5" r="82" fill="#202b3b" />
     <circle cx="109.5" cy="123.5" r="25" fill="#374151" />
     {#each keys as key}
      <rect x={key.x} y={key.y} width="33" height={key.index < 7 ? 50 : 33} fill={key.index < 7 && key.index % 2 === 1 ? '#202b3b' : '#edf1f6'} />
     {/each}
     <image href="./controller-monitor.svg" x="0" y="0" width="473" height="234" />
     {#each keys as key}
      <rect x={key.x} y={key.y} width="33" height={key.index < 7 ? 50 : 33} rx="2" fill="transparent"
       class:pressed={buttons?.[key.index]} aria-label={key.label + (buttons?.[key.index] ? tr(' 押下',' Pressed') : tr(' 解放',' Released'))} />
     {/each}
     {#if digital}
      <path d="M 109.5 27.5 A 96 96 0 0 0 109.5 219.5 L 109.5 123.5 Z" class="direction-indicator" class:active={buttons?.[12]} aria-label="B13" />
      <path d="M 109.5 27.5 A 96 96 0 0 1 109.5 219.5 L 109.5 123.5 Z" class="direction-indicator" class:active={buttons?.[13]} aria-label="B14" />
      <text x="66" y="130" class="direction-label">↓</text>
      <text x="151" y="130" class="direction-label">↑</text>
     {/if}
     {#if axis !== null && !digital}
      <circle class="axis-marker" cx="109.5" cy="51" r="3" transform={'rotate(' + (axis * 360 / 256) + ' 109.5 123.5)'} />
     {/if}
    </svg>
   </div>
  </div>
 </div>
</section>

<style>
 .device-drawing { position: relative; width: min(100%, 1120px); margin: 0 auto; }
 .device-drawing.second { transform: scaleX(-1); }
 .controller-graphic { display: block; width: 100%; height: auto; }
 .controller-graphic rect.pressed { fill: #ef4444; fill-opacity: .55; }
 .direction-indicator { fill: #64748b; fill-opacity: .28; stroke: #e2e8f0; stroke-width: 1; }
 .direction-indicator.active { fill: #ef4444; fill-opacity: .72; }
 .direction-label { fill: white; font-size: 30px; font-weight: bold; text-anchor: middle; pointer-events: none; }
 .axis-marker { fill: #06b6d4; }

	.monitor-heading {
		display: flex;
		justify-content: space-between;
		gap: 12px;
		margin-bottom: 10px;
	}
	.monitor-layout {
		display: flex;
		flex-direction: column;
		gap: 10px;
	}
	.monitor-panels {
		display: grid;
		grid-template-columns: minmax(0, 1.15fr) minmax(0, 1.15fr) minmax(150px, 0.7fr);
		gap: 12px;
	}
	.stage {
		background: #0f172a;
		border-radius: 14px;
		padding: 0;
		color: #e2e8f0;
		min-width: 0;
	}
	.stage-title {
		font-size: 16px;
		font-weight: 700;
		margin-bottom: 6px;
	}
	.panel {
		border: 1px solid var(--border);
		border-radius: 10px;
		padding: 13px 14px;
		font-size: 12px;
		background: color-mix(in srgb, var(--card) 96%, var(--muted));
	}
	.panel-primary {
		min-height: 118px;
	}
	.panel-layout {
		min-width: 0;
	}
	.panel strong {
		font-size: 14px;
	}
	.status-list {
		margin-top: 8px;
	}
	.status-row {
		display: flex;
		justify-content: space-between;
		align-items: flex-start;
		gap: 10px;
		padding: 8px 0;
	}
	.status-row + .status-row {
		border-top: 1px solid var(--border);
	}
	.status-row span {
		color: var(--muted-foreground);
		flex-shrink: 0;
	}
	.status-row b {
		text-align: right;
		overflow-wrap: anywhere;
		font-variant-numeric: tabular-nums;
	}
	.pressed-row {
		gap: 4px;
		min-height: 46px;
	}
	.pressed-value {
		display: flex;
		flex: 1 1 0;
		flex-direction: column;
		align-content: flex-start;
		min-width: 0;
		text-align: right;
		font-size: 11px;
		line-height: 1.45;
		min-height: 2.9em;
	}
	.pressed-value span {
		color: inherit;
		white-space: nowrap;
	}
	.pressed-line {
		display: flex;
		flex-wrap: wrap;
		justify-content: flex-end;
		column-gap: 3px;
	}
	.panel button {
		border: 1px solid var(--border);
		border-radius: 6px;
		padding: 8px;
		margin-top: 10px;
		cursor: pointer;
	}
	.side-buttons {
		display: flex;
		gap: 8px;
	}
	.side-buttons button {
		flex: 1;
	}
	.selected {
		background: var(--primary);
		color: var(--primary-foreground);
	}
	@media (max-width: 899px) {
		.monitor-panels {
			display: grid;
			grid-template-columns: repeat(2, minmax(0, 1fr));
			gap: 8px;
		}
		.panel-layout {
			grid-column: 1 / -1;
		}
		.stage {
			padding: 12px;
		}
	}
	@media (max-width: 560px) {
		.monitor-panels {
			grid-template-columns: 1fr;
		}
		.panel-layout {
			grid-column: auto;
		}
	}
</style>
