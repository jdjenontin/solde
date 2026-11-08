<script lang="ts">
	import type { Snippet } from 'svelte';
	import SubNav, { type SubNavItem } from './SubNav.svelte';

	let {
		title,
		eyebrow,
		description,
		tabs,
		actions,
		back
	}: {
		title: string;
		/** A small line above the title (a date, a type). */
		eyebrow?: string;
		description?: string;
		/** The section's sub-pages (Budget › Mois · Catégories · …). */
		tabs?: SubNavItem[];
		actions?: Snippet;
		back?: { href: string; label: string };
	} = $props();
</script>

<header class="flex flex-col gap-2">
	{#if back}
		<a href={back.href} class="text-positive self-start text-[13px] hover:underline">← {back.label}</a>
	{/if}
	<div class="flex flex-wrap items-center justify-between gap-4">
		<div class="flex min-w-0 flex-wrap items-center gap-x-5 gap-y-2">
			<div class="min-w-0">
				{#if eyebrow}<div class="text-muted-foreground text-[13px]">{eyebrow}</div>{/if}
				<h1 class="text-2xl font-semibold tracking-tight">{title}</h1>
			</div>
			{#if tabs}<SubNav items={tabs} />{/if}
		</div>
		{#if actions}<div class="flex flex-wrap items-center gap-2">{@render actions()}</div>{/if}
	</div>
	{#if description}<p class="text-muted-foreground max-w-3xl text-sm">{description}</p>{/if}
</header>
