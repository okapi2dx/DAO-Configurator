<script lang="ts">
  import '../app.css';
  import '../equipment-theme.css';
  import '../simple-theme.css';
  import '../panel-theme.css';
  import '../blue-line-theme.css';
  import '../paper-theme.css';
  import '../instrument-theme.css';
  import { onMount } from 'svelte';
  import { ModeWatcher, setMode } from 'mode-watcher';

  interface Props {
    children?: import('svelte').Snippet;
  }

  let { children }: Props = $props();

  onMount(() => {
    document.documentElement.dataset.design = 'blue-line';
    if (!localStorage.getItem('beef-blue-line-design')) {
      setMode('dark');
      localStorage.setItem('beef-blue-line-design', '1');
    }
  });
</script>

<ModeWatcher />
{@render children?.()}
