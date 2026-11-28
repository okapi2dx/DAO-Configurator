<script lang="ts">
  import SliderInput from '$lib/SliderInput.svelte';
  import ToolTipLabel from '$lib/ToolTipLabel.svelte';
  let { value = $bindable(), id, label, min, max, step = 1, help, disabled = false }:
    { value: number | undefined; id: string; label: string; min: number; max: number; step?: number; help: string; disabled?: boolean } = $props();
</script>
<div class="mb-4" inert={disabled} aria-disabled={disabled}>
  <ToolTipLabel forId={id} {label}><p>{help}</p></ToolTipLabel>
  <SliderInput value={value ?? min} {id} {min} {max} {step} onValueChange={(next) => { if (!disabled) value = next; }} />
</div>
