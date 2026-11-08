<script lang="ts">
	import { ModeWatcher } from 'mode-watcher';
	import './layout.css';
	import favicon from '#lib/assets/favicon.svg';

	let { children } = $props();
</script>

<svelte:head><link rel="icon" href={favicon} /></svelte:head>
<!-- Toggles the `dark` class on <html> (the palette in layout.css hangs off it),
     follows the OS preference until the user picks one, remembers the pick. -->
<ModeWatcher />
{@render children()}
