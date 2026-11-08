<script lang="ts">
	import { onMount } from 'svelte';
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import Search from '@lucide/svelte/icons/search';
	import X from '@lucide/svelte/icons/x';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Checkbox } from '#lib/components/ui/checkbox/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import * as Select from '#lib/components/ui/select/index.js';
	import SearchSelect from '#lib/components/SearchSelect.svelte';
	import { categoryOptions } from '#lib/features/budget/category-options.js';
	import * as AlertDialog from '#lib/components/ui/alert-dialog/index.js';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import { transactionTabs } from '#lib/features/transactions/tabs.js';
	import { api, errorCode, errorMessage } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';
	import { formatDate } from '#lib/date.js';
	import { cn } from '#lib/utils.js';

	type PayeeRead = components['schemas']['PayeeRead'];
	type PayeeAliasRead = components['schemas']['PayeeAliasRead'];
	type CategoryRead = components['schemas']['CategoryRead'];

	let payees = $state<PayeeRead[]>([]);
	let categories = $state<CategoryRead[]>([]);
	let loading = $state(true);
	let error = $state<string | null>(null);
	let notice = $state<string | null>(null);
	let filter = $state('');

	let selectedIds = $state<string[]>([]);
	let mergeTargetId = $state('');
	let merging = $state(false);
	let confirmOpen = $state(false);

	let openId = $state<string | null>(null);
	let aliases = $state<PayeeAliasRead[]>([]);
	let newPattern = $state('');
	let newMatch = $state<'CONTAINS' | 'EXACT'>('CONTAINS');
	let aliasError = $state<string | null>(null);
	let names = $state<Record<string, string>>({});

	const byName = (a: { name: string }, b: { name: string }) => a.name.localeCompare(b.name, 'fr');
	const categoryName = $derived(new Map(categories.map((c) => [c.id, c.name])));
	const parents = $derived(new Set(categories.map((c) => c.parent_id).filter(Boolean)));
	const leaves = $derived(categories.filter((c) => !parents.has(c.id) && !c.is_archived));
	const defaultChoices = $derived([{ value: '', label: 'Aucune' }, ...categoryOptions(categories, leaves)]);
	const shown = $derived(filter.trim() ? payees.filter((p) => p.name.toLowerCase().includes(filter.trim().toLowerCase())) : payees);
	const selected = $derived(payees.filter((p) => selectedIds.includes(p.id)));
	const mergeTarget = $derived(selected.find((p) => p.id === mergeTargetId) ?? null);
	const movedCount = $derived(selected.filter((p) => p.id !== mergeTargetId).reduce((s, p) => s + p.transaction_count, 0));

	// Built here, not inline: French agreement differs on every clause between
	// one source and several, and a half-agreed sentence in an irreversible
	// confirm reads as a bug.
	const mergeSummary = $derived.by(() => {
		const n = selectedIds.length - 1;
		const target = mergeTarget?.name ?? '';
		const clause =
			n === 1
				? `1 bénéficiaire sera fusionné dans « ${target} » : ses ${movedCount} transactions lui seront réattribuées, son nom deviendra un alias, puis il sera supprimé.`
				: `${n} bénéficiaires seront fusionnés dans « ${target} » : leurs ${movedCount} transactions lui seront réattribuées, leurs noms deviendront des alias, puis ils seront supprimés.`;
		return `${clause} Irréversible.`;
	});

	async function load() {
		const [p, c] = await Promise.all([api.GET('/api/v1/payees', { params: { query: {} } }), api.GET('/api/v1/categories', { params: { query: { include_archived: false } } })]);
		if (p.error) error = errorMessage(p.error, 'Impossible de charger les bénéficiaires.');
		payees = (p.data ?? []).sort(byName);
		categories = c.data ?? [];
		names = Object.fromEntries(payees.map((x) => [x.id, x.name]));
		loading = false;
	}
	onMount(() => {
		load();
		const focus = (e: Event) => {
			e.preventDefault();
			document.getElementById('payee-filter')?.focus();
		};
		window.addEventListener('solde:focus-search', focus);
		return () => window.removeEventListener('solde:focus-search', focus);
	});

	function toggleSelect(id: string) {
		selectedIds = selectedIds.includes(id) ? selectedIds.filter((x) => x !== id) : [...selectedIds, id];
		if (!selectedIds.includes(mergeTargetId)) mergeTargetId = selectedIds[0] ?? '';
	}

	async function merge() {
		const sources = selectedIds.filter((id) => id !== mergeTargetId);
		if (!mergeTargetId || !sources.length) return;
		merging = true;
		const { data, error: apiError } = await api.POST('/api/v1/payees/{payee_id}/merge', { params: { path: { payee_id: mergeTargetId } }, body: { source_payee_ids: sources } });
		merging = false;
		if (apiError) return void (error = errorMessage(apiError, 'Impossible de fusionner les bénéficiaires.'));
		const moved = data?.transactions_repointed ?? 0;
		notice = `${sources.length} bénéficiaire${sources.length > 1 ? 's' : ''} fusionné${sources.length > 1 ? 's' : ''} — ${moved} transaction${moved > 1 ? 's' : ''} réattribuée${moved > 1 ? 's' : ''}.`;
		selectedIds = [];
		mergeTargetId = '';
		await load();
	}

	async function rename(p: PayeeRead) {
		const name = (names[p.id] ?? '').trim();
		if (!name || name === p.name) return void (names[p.id] = p.name);
		const { error: apiError } = await api.PATCH('/api/v1/payees/{payee_id}', { params: { path: { payee_id: p.id } }, body: { name } });
		if (apiError) {
			// A clash is how a duplicate is discovered — merging is the fix.
			error = errorCode(apiError) === 'CONFLICT' ? `« ${name} » existe déjà : sélectionnez les deux et fusionnez-les.` : errorMessage(apiError, 'Impossible de renommer.');
			names[p.id] = p.name;
			return;
		}
		payees = payees.map((x) => (x.id === p.id ? { ...x, name } : x)).sort(byName);
	}

	async function setDefault(p: PayeeRead, categoryId: string) {
		const { error: apiError } = await api.PATCH('/api/v1/payees/{payee_id}', { params: { path: { payee_id: p.id } }, body: { default_category_id: categoryId || null } });
		if (apiError) return void (error = errorMessage(apiError, 'Impossible de modifier la catégorie par défaut.'));
		payees = payees.map((x) => (x.id === p.id ? { ...x, default_category_id: categoryId || null } : x));
	}

	async function toggleAliases(p: PayeeRead) {
		aliasError = null;
		newPattern = '';
		if (openId === p.id) return void (openId = null);
		openId = p.id;
		await loadAliases(p.id);
	}
	async function loadAliases(id: string) {
		const { data } = await api.GET('/api/v1/payees/{payee_id}/aliases', { params: { path: { payee_id: id } } });
		aliases = data ?? [];
	}
	async function addAlias(event: SubmitEvent) {
		event.preventDefault();
		if (!openId || !newPattern.trim()) return;
		const { error: apiError } = await api.POST('/api/v1/payees/{payee_id}/aliases', { params: { path: { payee_id: openId } }, body: { pattern: newPattern.trim(), match_type: newMatch } });
		if (apiError) return void (aliasError = errorCode(apiError) === 'CONFLICT' ? 'Ce libellé est déjà rattaché à un bénéficiaire.' : errorMessage(apiError, 'Impossible d’ajouter cet alias.'));
		newPattern = '';
		await loadAliases(openId);
	}
	async function removeAlias(a: PayeeAliasRead) {
		await api.DELETE('/api/v1/payees/{payee_id}/aliases/{alias_id}', { params: { path: { payee_id: a.payee_id, alias_id: a.id } } });
		await loadAliases(a.payee_id);
	}

	// What the server will store: upper-cased, accents stripped, digit runs
	// dropped — the form incoming bank labels are matched in.
	const normalised = $derived(
		newPattern
			.normalize('NFD')
			.replace(/\p{Diacritic}/gu, '')
			.toUpperCase()
			.replace(/\b\d{1,2}[/.-]\d{1,2}(?:[/.-]\d{2,4})?\b/g, ' ')
			.replace(/\d+/g, ' ')
			.replace(/\s+/g, ' ')
			.trim()
	);
	const sourceLabel: Record<string, string> = { MANUAL: 'ajouté à la main', MERGE: 'issu d’une fusion', IMPORT: 'appris à l’import' };
	const GRID = 'grid grid-cols-[20px_minmax(200px,1.4fr)_minmax(170px,1fr)_96px_120px_36px] items-center gap-3.5';
</script>

<div class="flex flex-col gap-4">
	<PageHeader title="Bénéficiaires" tabs={transactionTabs} description="Un bénéficiaire regroupe tous les libellés bancaires d’un même commerçant. Les alias font le lien : à l’import, un libellé qui correspond devient ce bénéficiaire, et sa catégorie par défaut est proposée.">
		{#snippet actions()}
			<label class="border-input bg-card flex h-10 min-w-64 items-center gap-2 rounded-[10px] border px-3">
				<Search class="text-muted-foreground size-4" />
				<span class="sr-only">Filtrer les bénéficiaires</span>
				<input id="payee-filter" bind:value={filter} placeholder="Filtrer…" class="min-w-0 flex-1 border-0 bg-transparent p-0 text-sm outline-none focus:ring-0" />
			</label>
		{/snippet}
	</PageHeader>

	{#if error}<p role="alert" class="text-destructive text-sm">{error}</p>{/if}
	{#if notice}<p role="status" class="text-positive text-sm">{notice}</p>{/if}

	{#if selectedIds.length >= 2}
		<div role="region" aria-label="Fusion" class="bg-inverse text-inverse-foreground flex flex-wrap items-center gap-x-3.5 gap-y-2.5 rounded-xl px-4 py-3">
			<span class="text-sm font-semibold">{selectedIds.length} sélectionnés</span>
			<span class="text-inverse-muted text-[13px]">Conserver</span>
			<Select.Root type="single" bind:value={mergeTargetId}>
				<Select.Trigger class="bg-inverse-foreground text-inverse h-9 w-auto border-0 font-semibold">{mergeTarget?.name ?? 'Choisir'}</Select.Trigger>
				<Select.Content>{#each selected as p (p.id)}<Select.Item value={p.id} label={p.name} />{/each}</Select.Content>
			</Select.Root>
			<span class="text-inverse-muted flex-[1_1_200px] text-[13px]">Les autres sont fusionnés dedans : {movedCount} transactions déplacées, leurs noms deviennent des alias.</span>
			<Button size="sm" disabled={merging} onclick={() => (confirmOpen = true)}>Fusionner…</Button>
			<button type="button" class="text-inverse-muted text-[13px] hover:underline" onclick={() => { selectedIds = []; mergeTargetId = ''; }}>Désélectionner</button>
		</div>
	{/if}

	<section aria-label="Liste des bénéficiaires" class="bg-card overflow-hidden rounded-2xl border">
		{#if loading}
			<div class="flex flex-col gap-2 p-4" aria-hidden="true">{#each [0, 1, 2, 3] as n (n)}<div class="bg-muted h-10 animate-pulse rounded-lg"></div>{/each}</div>
		{:else}
			<div class="overflow-x-auto">
				<div class="min-w-[860px]">
					<div class={cn(GRID, 'text-muted-foreground border-b px-4 py-2.5 text-xs font-medium')}>
						<span></span><span>Nom</span><span>Catégorie par défaut</span><span class="text-right">Transactions</span><span>Dernière fois</span><span></span>
					</div>
					{#each shown as p (p.id)}
						<div class={cn('border-border-soft border-b', selectedIds.includes(p.id) && 'bg-primary-tint')}>
							<div class={cn(GRID, 'min-h-13 px-4 py-1')}>
								<Checkbox checked={selectedIds.includes(p.id)} onCheckedChange={() => toggleSelect(p.id)} aria-label={`Sélectionner ${p.name}`} />
								<Input bind:value={names[p.id]} aria-label={`Nom de ${p.name}`} class="hover:border-input focus:border-ring h-9 border-transparent bg-transparent font-medium" onblur={() => rename(p)} onkeydown={(e: KeyboardEvent) => { if (e.key === 'Enter') (e.currentTarget as HTMLInputElement).blur(); if (e.key === 'Escape') { names[p.id] = p.name; (e.currentTarget as HTMLInputElement).blur(); } }} />
								<SearchSelect value={p.default_category_id ?? ''} onValueChange={(v) => setDefault(p, v)} options={defaultChoices} aria-label={`Catégorie par défaut de ${p.name}`} class={cn('h-9 w-full', p.default_category_id ? 'border-primary-border bg-primary-tint text-positive' : 'text-muted-foreground')}>
									{#snippet display()}<span class="truncate">{p.default_category_id ? (categoryName.get(p.default_category_id) ?? '—') : 'Aucune'}</span>{/snippet}
								</SearchSelect>
								<span class="text-right text-[13px]">{p.transaction_count}</span>
								<span class="text-muted-foreground text-[13px]">{p.last_used ? formatDate(p.last_used) : '—'}</span>
								<Button variant="ghost" size="icon-sm" aria-expanded={openId === p.id} aria-label={`Alias de ${p.name}`} onclick={() => toggleAliases(p)}><ChevronDown class={cn('size-4 transition-transform', openId === p.id && 'rotate-180')} /></Button>
							</div>
							{#if openId === p.id}
								<div class="bg-surface-2 border-border-soft flex flex-wrap gap-5 border-t py-3.5 pr-4 pl-12">
									<div class="min-w-0 flex-[2_1_360px]">
										<div class="text-subtle-foreground mb-1.5 text-xs font-semibold">Alias de {p.name}</div>
										{#each aliases as a (a.id)}
											<div class="border-border-soft flex items-center gap-2.5 border-t py-2">
												<span class="flex-1 font-mono text-xs">{a.pattern}</span>
												<span class="text-muted-foreground text-xs">{a.match_type === 'EXACT' ? 'Identique' : 'Contient'}</span>
												<span class="text-muted-foreground text-xs">{sourceLabel[a.source] ?? a.source}</span>
												<button type="button" aria-label={`Supprimer l’alias ${a.pattern}`} class="text-destructive hover:bg-warning-bg grid size-7 place-items-center rounded-md" onclick={() => removeAlias(a)}><X class="size-3.5" /></button>
											</div>
										{:else}
											<p class="text-muted-foreground text-[13px]">Aucun alias : seul le nom exact est reconnu à l’import.</p>
										{/each}
									</div>
									<form onsubmit={addAlias} class="bg-card flex flex-[1_1_280px] flex-col gap-2 rounded-xl border p-3.5">
										<div class="text-[13px] font-semibold">Ajouter un alias</div>
										<label class="text-subtle-foreground flex flex-col gap-1 text-xs">Libellé tel qu’il apparaît sur le relevé<Input bind:value={newPattern} placeholder="CB CARREFOUR EXP 75011" /></label>
										{#if normalised}<div class="text-muted-foreground text-xs">Enregistré comme <span class="text-foreground font-mono">{normalised}</span></div>{/if}
										<div role="radiogroup" aria-label="Correspondance" class="flex gap-3.5 text-[13px]">
											<label class="flex items-center gap-1.5"><input type="radio" bind:group={newMatch} value="CONTAINS" />Contient</label>
											<label class="flex items-center gap-1.5"><input type="radio" bind:group={newMatch} value="EXACT" />Identique</label>
										</div>
										{#if aliasError}<p role="alert" class="text-destructive text-xs">{aliasError}</p>{/if}
										<Button type="submit" size="sm" variant="inverse" class="self-start" disabled={!newPattern.trim()}>Ajouter</Button>
									</form>
								</div>
							{/if}
						</div>
					{:else}
						<p class="text-muted-foreground py-8 text-center text-sm">{filter ? 'Aucun bénéficiaire ne correspond.' : 'Aucun bénéficiaire pour l’instant : ils se créent à la saisie et à l’import.'}</p>
					{/each}
				</div>
			</div>
		{/if}
	</section>
	<p class="text-muted-foreground text-xs">Pas de suppression : un bénéficiaire disparaît en étant fusionné, pour que ses transactions ne perdent jamais leur nom.</p>
</div>

<AlertDialog.Root bind:open={confirmOpen}>
	<AlertDialog.Content>
		<AlertDialog.Header>
			<AlertDialog.Title>Fusionner les bénéficiaires ?</AlertDialog.Title>
			<AlertDialog.Description>{mergeSummary}</AlertDialog.Description>
		</AlertDialog.Header>
		<AlertDialog.Footer>
			<AlertDialog.Cancel>Annuler</AlertDialog.Cancel>
			<AlertDialog.Action onclick={() => { confirmOpen = false; merge(); }}>Fusionner</AlertDialog.Action>
		</AlertDialog.Footer>
	</AlertDialog.Content>
</AlertDialog.Root>
