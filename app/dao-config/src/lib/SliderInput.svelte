<script lang="ts">
	import { Input } from '$lib/components/ui/input';
	import { Slider } from '$lib/components/ui/slider';

	interface Props {
		value: number;
		min: number;
		max: number;
		id: string;
		reversed?: boolean;
		onValueChange?: (value: number) => void;
		compact?: boolean;
		step?: number;
		disabled?: boolean;
		commitOnChange?: boolean;
		forceDecimal?: boolean;
	}

	let { value = $bindable(), min, max, id, reversed = false, onValueChange, compact = false, step = 1, disabled = false, commitOnChange = false, forceDecimal = false }: Props = $props();

	let displayedValue = $derived(reversed ? min + max - value : value);
	let formattedValue = $derived(forceDecimal ? displayedValue.toFixed(1) : step < 1
		? displayedValue.toFixed(step >= 0.1 ? 1 : step >= 0.01 ? 2 : 3)
		: String(displayedValue));
	function change(next: number) {
		if (disabled || !Number.isFinite(next)) return;
		const bounded = Math.max(min, Math.min(max, Math.round((next - min) / step) * step + min));
		value = Math.round((reversed ? min + max - bounded : bounded) * 1000) / 1000;
		onValueChange?.(value);
	}

	function commitNumber(input: HTMLInputElement) {
		change(input.valueAsNumber);
		input.value = formattedValue;
	}
</script>

<div class={compact ? 'grid grid-cols-[minmax(0,1fr)_5.25rem] items-center gap-2' : 'mt-2 grid grid-cols-[minmax(0,1fr)_5.5rem] items-center gap-5'}>
	<Slider
		type="single"
		id={`${id}-slider`}
		{min}
		{max}
		{step}
		{disabled}
		value={displayedValue}
		onValueCommit={change}
	/>
	<Input
		class={compact ? 'h-7 w-full px-2 text-right tabular-nums' : 'w-full text-right tabular-nums'}
		{id} {min} {max} {step} {disabled}
		type="number"
		value={formattedValue}
		oninput={(event) => { if (!commitOnChange) change(event.currentTarget.valueAsNumber); }}
		onchange={(event) => { if (commitOnChange) commitNumber(event.currentTarget); }}
		onkeydown={(event) => { if (commitOnChange && event.key === 'Enter') event.currentTarget.blur(); }}
	/>
</div>
