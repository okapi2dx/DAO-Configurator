<script lang="ts">
  import '../app.css';
  import '../blue-line-theme.css';
  import { onMount } from 'svelte';
  import { ModeWatcher, setMode } from 'mode-watcher';

  interface Props {
    children?: import('svelte').Snippet;
  }

  let { children }: Props = $props();

  onMount(() => {
    document.documentElement.dataset.design = 'blue-line';
    if (!localStorage.getItem('dao-configurator-theme')) {
      setMode('light');
      localStorage.setItem('dao-configurator-theme', '1');
    }
  });
</script>

<ModeWatcher />
{@render children?.()}
