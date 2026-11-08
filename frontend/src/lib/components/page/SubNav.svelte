<script lang="ts" module>
	export interface SubNavItem {
		href: string;
		label: string;
		/** Prefixes that also light this tab (`/budget/tags` lives under Catégories). */
		match?: string[];
	}
</script>

<script lang="ts">
	import { page } from '$app/state';
	import { cn } from '#lib/utils.js';

	let { items, label = 'Sous-sections' }: { items: SubNavItem[]; label?: string } = $props();

	function current(item: SubNavItem): boolean {
		const path = page.url.pathname;
		return [item.href, ...(item.match ?? [])].some((p) => path === p);
	}
</script>

<nav aria-label={label} class="bg-secondary flex gap-0.5 overflow-x-auto rounded-[10px] p-[3px]">
	{#each items as item (item.href)}
		<a
			href={item.href}
			aria-current={current(item) ? 'page' : undefined}
			class={cn(
				'flex h-8 shrink-0 items-center rounded-lg px-3 text-[13px] whitespace-nowrap',
				current(item) ? 'bg-card text-foreground font-semibold shadow-xs' : 'text-subtle-foreground hover:text-foreground'
			)}>{item.label}</a
		>
	{/each}
</nav>
