<script lang="ts">
	import { page } from '$app/state';
	import { mode, toggleMode } from 'mode-watcher';
	import Moon from '@lucide/svelte/icons/moon';
	import Sun from '@lucide/svelte/icons/sun';
	import LogOut from '@lucide/svelte/icons/log-out';
	import * as Sheet from '#lib/components/ui/sheet/index.js';
	import { sections, settingsSection, activeSectionId } from '#lib/nav.js';
	import { shell } from '#lib/state/shell.svelte.js';
	import { cn } from '#lib/utils.js';

	let { onLogout }: { onLogout: () => void } = $props();

	const active = $derived(activeSectionId(page.url.pathname));
	const items = [...sections.filter((s) => !['home', 'budget', 'transactions'].includes(s.id)), settingsSection];

	// Close on navigation — the sheet is a menu, not a place to stay.
	$effect(() => {
		void page.url.pathname;
		shell.moreOpen = false;
	});
</script>

<Sheet.Root bind:open={shell.moreOpen}>
	<Sheet.Content side="bottom" class="rounded-t-2xl px-4 pt-5 pb-8">
		<Sheet.Header class="p-0">
			<Sheet.Title>Plus</Sheet.Title>
		</Sheet.Header>
		<nav aria-label="Autres sections" class="grid grid-cols-2 gap-2">
			{#each items as item (item.id)}
				<a
					href={item.href}
					aria-current={active === item.id ? 'page' : undefined}
					class={cn(
						'flex min-h-14 items-center gap-3 rounded-xl border px-3 text-sm font-medium',
						active === item.id ? 'bg-accent' : 'bg-card'
					)}
				>
					<item.icon class="size-5" />
					<span class="flex-1">{item.label}</span>
					{#if item.id === 'import' && shell.importDraft}
						<span class="bg-primary text-primary-foreground rounded-full px-2 text-[11px] font-semibold"
							>{shell.importDraft.rows}</span
						>
					{/if}
				</a>
			{/each}
		</nav>
		<div class="flex gap-2">
			<button type="button" class="flex min-h-12 flex-1 items-center justify-center gap-2 rounded-xl border text-sm" onclick={toggleMode}>
				{#if mode.current === 'dark'}<Sun class="size-4" />Thème clair{:else}<Moon class="size-4" />Thème sombre{/if}
			</button>
			<button type="button" class="flex min-h-12 flex-1 items-center justify-center gap-2 rounded-xl border text-sm" onclick={onLogout}>
				<LogOut class="size-4" />Se déconnecter
			</button>
		</div>
	</Sheet.Content>
</Sheet.Root>
