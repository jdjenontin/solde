<script lang="ts">
	import Bell from '@lucide/svelte/icons/bell';
	import Search from '@lucide/svelte/icons/search';
	import Logo from '#lib/components/Logo.svelte';
	import { shell } from '#lib/state/shell.svelte.js';
	import { cn } from '#lib/utils.js';

	let { class: className }: { class?: string } = $props();
</script>

<header class={cn('flex items-center gap-2 px-4 pt-4', className)}>
	<a href="/" class="flex flex-1 items-center gap-2">
		<Logo size={24} />
		<span class="text-base font-bold tracking-tight">Solde</span>
	</a>
	<button
		type="button"
		aria-label="Rechercher"
		class="bg-card text-subtle-foreground grid size-11 place-items-center rounded-xl border"
		onclick={() => (shell.commandOpen = true)}
	>
		<Search class="size-[18px]" />
	</button>
	<button
		type="button"
		aria-label={shell.unreadCount ? `Notifications, ${shell.unreadCount} non lues` : 'Notifications'}
		class="bg-card text-subtle-foreground relative grid size-11 place-items-center rounded-xl border"
		onclick={() => (shell.notificationsOpen = true)}
	>
		<Bell class="size-[18px]" />
		{#if shell.unreadCount}
			<span class="bg-negative-strong absolute top-2 right-2 size-2 rounded-full" aria-hidden="true"></span>
		{/if}
	</button>
</header>
