<script lang="ts">
	import { goto } from '$app/navigation';
	import Search from '@lucide/svelte/icons/search';
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import { api } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';
	import { sections, settingsSection } from '#lib/nav.js';
	import { shell } from '#lib/state/shell.svelte.js';
	import { formatCentimes } from '#lib/money.js';
	import { formatDate } from '#lib/date.js';
	import { cn } from '#lib/utils.js';

	type SearchRead = components['schemas']['SearchRead'];

	interface Item {
		id: string;
		label: string;
		sub?: string;
		right?: string;
		key?: string;
		href: string;
	}

	let q = $state('');
	let results = $state<SearchRead | null>(null);
	let selected = $state(0);
	let timer: ReturnType<typeof setTimeout> | undefined;

	const actions: Item[] = [
		{ id: 'a:new', label: 'Nouvelle transaction', key: 'N', href: '/transactions?new=1' },
		{ id: 'a:transfer', label: 'Nouveau virement', href: '/transactions?transfer=1' },
		{ id: 'a:move', label: 'Déplacer de l’argent', sub: 'Entre deux enveloppes', key: 'M', href: '/budget?move=1' },
		{ id: 'a:import', label: 'Importer un relevé', sub: 'OFX ou CSV', key: 'I', href: '/import' }
	];
	const pages: Item[] = [...sections, settingsSection].map((s) => ({
		id: `p:${s.id}`,
		label: s.label,
		key: 'key' in s ? `G ${s.key.toUpperCase()}` : undefined,
		href: s.href
	}));

	const matches = (text: string) => text.toLowerCase().includes(q.trim().toLowerCase());

	const groups = $derived.by(() => {
		const out: { name: string; items: Item[] }[] = [];
		const r = results;
		if (q.trim() && r) {
			if (r.categories.length)
				out.push({
					name: 'Enveloppes',
					items: r.categories.map((c) => ({ id: `c:${c.id}`, label: c.name, sub: 'Budget', href: `/budget?category=${c.id}` }))
				});
			if (r.accounts.length)
				out.push({
					name: 'Comptes',
					items: r.accounts.map((a) => ({ id: `ac:${a.id}`, label: a.name, href: `/accounts/${a.id}` }))
				});
			if (r.payees.length)
				out.push({
					name: 'Bénéficiaires',
					items: r.payees.map((p) => ({
						id: `py:${p.id}`,
						label: p.name,
						sub: 'Voir ses transactions',
						href: `/transactions?payee_id=${p.id}`
					}))
				});
			if (r.transactions.length)
				out.push({
					name: 'Transactions',
					items: [
						...r.transactions.map((t) => ({
							id: `t:${t.id}`,
							label: t.description ?? 'Transaction',
							sub: formatDate(t.date),
							right: formatCentimes(t.amount),
							href: `/transactions?open=${t.id}`
						})),
						{ id: 't:all', label: `Toutes les transactions « ${q.trim()} »`, sub: 'Registre filtré', href: `/transactions?q=${encodeURIComponent(q.trim())}` }
					]
				});
		}
		const acts = actions.filter((a) => !q.trim() || matches(a.label));
		if (acts.length) out.push({ name: 'Actions', items: acts });
		const pg = pages.filter((p) => !q.trim() || matches(p.label));
		if (pg.length) out.push({ name: 'Aller à', items: pg });
		return out;
	});
	const flat = $derived(groups.flatMap((g) => g.items));

	$effect(() => {
		const term = q.trim();
		clearTimeout(timer);
		selected = 0;
		if (!term) {
			results = null;
			return;
		}
		timer = setTimeout(async () => {
			const { data } = await api.GET('/api/v1/search', { params: { query: { q: term, limit: 5 } } });
			if (data && q.trim() === term) results = data;
		}, 150);
	});

	$effect(() => {
		if (!shell.commandOpen) q = '';
	});

	function open(item: Item | undefined) {
		if (!item) return;
		shell.commandOpen = false;
		goto(item.href);
	}

	function onkeydown(event: KeyboardEvent) {
		if (event.key === 'ArrowDown') {
			selected = Math.min(flat.length - 1, selected + 1);
			event.preventDefault();
		} else if (event.key === 'ArrowUp') {
			selected = Math.max(0, selected - 1);
			event.preventDefault();
		} else if (event.key === 'Enter') {
			open(flat[selected]);
			event.preventDefault();
		}
	}
</script>

<Dialog.Root bind:open={shell.commandOpen}>
	<Dialog.Content
		showCloseButton={false}
		class="top-[12vh] max-w-[calc(100%-2rem)] translate-y-0 gap-0 overflow-hidden p-0 sm:max-w-xl"
	>
		<Dialog.Title class="sr-only">Palette de commandes</Dialog.Title>
		<div class="flex items-center gap-3 border-b px-4 py-3.5">
			<Search class="text-muted-foreground size-[18px]" />
			<input
				bind:value={q}
				{onkeydown}
				role="combobox"
				aria-expanded="true"
				aria-controls="cmd-list"
				aria-activedescendant={flat[selected] ? `cmd-${flat[selected].id}` : undefined}
				aria-label="Rechercher une page, une transaction ou une action"
				placeholder="Rechercher une enveloppe, un compte, une transaction…"
				class="flex-1 border-0 bg-transparent p-0 text-base outline-none focus:ring-0"
			/>
			<kbd class="text-muted-foreground rounded border px-1.5 font-mono text-[11px]">Échap</kbd>
		</div>
		<div id="cmd-list" role="listbox" aria-label="Résultats" class="max-h-[60vh] overflow-y-auto p-2">
			{#each groups as group (group.name)}
				<div role="group" aria-label={group.name} class="py-1.5">
					<div class="text-muted-foreground px-2.5 py-1 text-[11px] font-semibold tracking-wider uppercase">{group.name}</div>
					{#each group.items as item (item.id)}
						{@const index = flat.indexOf(item)}
						<button
							type="button"
							id={`cmd-${item.id}`}
							role="option"
							aria-selected={index === selected}
							class={cn(
								'flex min-h-11 w-full items-center gap-3 rounded-lg px-2.5 py-1 text-left',
								index === selected && 'bg-primary-tint'
							)}
							onmouseenter={() => (selected = index)}
							onclick={() => open(item)}
						>
							<span class="min-w-0 flex-1">
								<span class="block truncate text-sm">{item.label}</span>
								{#if item.sub}<span class="text-muted-foreground block text-xs">{item.sub}</span>{/if}
							</span>
							{#if item.right}<span class="text-sm font-semibold">{item.right}</span>{/if}
							{#if item.key}<kbd class="text-subtle-foreground rounded border px-1.5 font-mono text-[11px]">{item.key}</kbd>{/if}
						</button>
					{/each}
				</div>
			{:else}
				<p class="text-muted-foreground px-3 py-6 text-center text-sm">Aucun résultat.</p>
			{/each}
		</div>
		<div class="bg-surface-2 text-muted-foreground flex gap-4 border-t px-4 py-2.5 text-xs">
			<span>↑ ↓ naviguer</span><span>↵ ouvrir</span><span class="ml-auto">N nouvelle · G puis B/T/A… pour aller</span>
		</div>
	</Dialog.Content>
</Dialog.Root>
