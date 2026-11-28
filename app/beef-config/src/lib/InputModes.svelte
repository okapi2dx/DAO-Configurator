<script lang="ts">
	import { Label } from '$lib/components/ui/label';
	import * as Select from '$lib/components/ui/select';

	import { InputMode } from '$lib/types/types.svelte';
	import { tr } from '$lib/types/locale.svelte';

	interface Props {
		inputMode: InputMode;
        disabled?: boolean;
	}

	let { inputMode = $bindable(), disabled = false }: Props = $props();
</script>

<div class="mb-4">
	<Label>{tr('入力モード', 'Input Mode')}</Label>
	<Select.Root
		type="single"
		bind:value={inputMode}
        {disabled}
	>
		<Select.Trigger class="w-[180px]">{inputMode === InputMode.Joystick ? tr('ジョイスティック', 'Joystick') : tr('キーボード', 'Keyboard')}</Select.Trigger>
		<Select.Content>
			<Select.Group>
				{#each Object.values(InputMode) as value}
					<Select.Item {value}>{value === InputMode.Joystick ? tr('ジョイスティック', 'Joystick') : tr('キーボード', 'Keyboard')}</Select.Item>
				{/each}
			</Select.Group>
		</Select.Content>
	</Select.Root>
</div>
