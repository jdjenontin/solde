<script lang="ts">
	import { page } from '$app/state';
	import Plus from '@lucide/svelte/icons/plus';
	import Menu from '@lucide/svelte/icons/menu';
	import { sections, activeSectionId } from '#lib/nav.js';
	import { shell } from '#lib/state/shell.svelte.js';
	import { cn } from '#lib/utils.js';

	let { class: className }: { class?: string } = $props();

	const active = $derived(activeSectionId(page.url.pathname));
	const byId = Object.fromEntries(sections.map((s) => [s.id, s]));
	const [home, budget, transactions] = [byId.home, byId.budget, byId.transactions];
	// Everything not on the bar lives behind "Plus".
	const moreActive = $derived(active !== null && !['home', 'budget', 'transactions'].includes(active));

	const tabClass = (on: boolean) =>
		cn(
			'flex min-h-12 flex-col items-center justify-center gap-0.5 text-[11px]',
			on ? 'text-foreground font-semibold' : 'text-muted-foreground'
		);
</script>

<nav
	aria-label="Navigation principale"
	class={cn(
		'bg-card fixed inset-x-0 bottom-0 z-40 grid grid-cols-5 items-center border-t px-2 pt-2 pb-[max(0.5rem,env(safe-area-inset-bottom))]',
		className
	)}
>
	{#each [home, budget] as item (item.id)}
		<a href={item.href} aria-current={active === item.id ? 'page' : undefined} class={tabClass(active === item.id)}>
			<item.icon class="size-[22px]" />{item.label}
		</a>
	{/each}
	<a
		href="/transactions?new=1"
		aria-label="Nouvelle transaction"
		class="bg-primary text-primary-foreground grid size-13 place-items-center justify-self-center rounded-2xl"
	>
		<Plus class="size-6" />
	</a>
	<a
		href={transactions.href}
		aria-current={active === 'transactions' ? 'page' : undefined}
		class={tabClass(active === 'transactions')}
	>
		<transactions.icon class="size-[22px]" />{transactions.label}
	</a>
	<button type="button" class={cn(tabClass(moreActive), 'relative')} onclick={() => (shell.moreOpen = true)}>
		<Menu class="size-[22px]" />Plus
		{#if shell.importDraft}
			<span class="bg-primary absolute top-1 left-1/2 ml-2 size-2 rounded-full" aria-hidden="true"></span>
		{/if}
	</button>
</nav>
