 <script lang="ts">
  import { Disc3, Cpu, Monitor } from '@lucide/svelte';
  const icons = { turntable: Disc3, firmware: Cpu, board: Monitor };
  let { kind }: { kind: keyof typeof icons } = $props();
  const Icon = $derived(icons[kind]);
</script>
<span class="panel-heading-icon" aria-hidden="true"><Icon size={17} strokeWidth={1.8} /></span>
