<script lang="ts">
	import { onMount } from 'svelte';
	import Ellipsis from '@lucide/svelte/icons/ellipsis';
	import Lock from '@lucide/svelte/icons/lock';
	import Plus from '@lucide/svelte/icons/plus';
	import ChevronUp from '@lucide/svelte/icons/chevron-up';
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Switch } from '#lib/components/ui/switch/index.js';
	import * as Popover from '#lib/components/ui/popover/index.js';
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import SearchSelect from '#lib/components/SearchSelect.svelte';
	import { categoryOptions } from '#lib/features/budget/category-options.js';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import CategoryForm from '#lib/features/budget/CategoryForm.svelte';
	import { budgetTabs } from '#lib/features/budget/tabs.js';
	import { categoryTypes } from '#lib/features/budget/schema.js';
	import { api, errorMessage } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';
	import { cn } from '#lib/utils.js';

	type CategoryRead = components['schemas']['CategoryRead'];
	type CategoryTypeValue = (typeof categoryTypes)[number];

	let categories = $state<CategoryRead[]>([]);
	let loading = $state(true);
	let error = $state<string | null>(null);
	let showArchived = $state(false);
	let busy = $state(false);
	let openMenu = $state<string | null>(null);

	let formOpen = $state(false);
	let formKey = $state(0);
	let editing = $state<CategoryRead | null>(null);
	let defaultParentId = $state<string | null>(null);
	let defaultType = $state<CategoryTypeValue | null>(null);
	let canReparent = $state(true);

	let merging = $state<CategoryRead | null>(null);
	let mergeInto = $state('');

	async function load() {
		const { data, error: apiError } = await api.GET('/api/v1/categories', { params: { query: { include_archived: showArchived } } });
		if (apiError) error = errorMessage(apiError, 'Impossible de charger les catégories.');
		else categories = data ?? [];
		loading = false;
	}
	onMount(load);

	const groups = $derived(categories.filter((c) => c.parent_id === null));
	const childrenOf = $derived.by(() => {
		const map = new Map<string, CategoryRead[]>();
		for (const c of categories) if (c.parent_id) map.set(c.parent_id, [...(map.get(c.parent_id) ?? []), c]);
		return map;
	});

	async function patch(category: CategoryRead, body: components['schemas']['CategoryUpdate'], fallback: string) {
		openMenu = null;
		const { error: apiError } = await api.PATCH('/api/v1/categories/{category_id}', { params: { path: { category_id: category.id } }, body });
		// The server explains the refusals worth explaining (a group with
		// children kept out of the budget, a goal's category, the system one).
		if (apiError) error = errorMessage(apiError, fallback);
		await load();
	}

	// CAT-5: one call with the siblings in their new order.
	async function move(siblings: CategoryRead[], index: number, delta: number) {
		openMenu = null;
		const target = index + delta;
		if (target < 0 || target >= siblings.length) return;
		const ids = siblings.map((c) => c.id);
		[ids[index], ids[target]] = [ids[target], ids[index]];
		busy = true;
		const { error: apiError } = await api.POST('/api/v1/categories/reorder', { body: { ids } });
		busy = false;
		if (apiError) error = errorMessage(apiError, 'Impossible de réordonner.');
		await load();
	}

	const mergeTargets = $derived(
		merging
			? categories.filter(
					(c) =>
						c.id !== merging!.id &&
						c.type === merging!.type &&
						!c.is_archived &&
						!c.system_kind &&
						c.exclude_from_budget === merging!.exclude_from_budget &&
						!childrenOf.has(c.id)
				)
			: []
	);

	async function confirmMerge() {
		if (!merging || !mergeInto) return;
		busy = true;
		const { error: apiError } = await api.POST('/api/v1/categories/{category_id}/merge', {
			params: { path: { category_id: mergeInto } },
			body: { source_category_ids: [merging.id] }
		});
		busy = false;
		if (apiError) error = errorMessage(apiError, 'Impossible de fusionner ces catégories.');
		merging = null;
		mergeInto = '';
		await load();
	}

	function openForm(opts: { category?: CategoryRead; parent?: CategoryRead; type?: CategoryTypeValue; group?: boolean }) {
		openMenu = null;
		editing = opts.category ?? null;
		defaultParentId = opts.parent?.id ?? null;
		defaultType = (opts.parent?.type as CategoryTypeValue) ?? opts.type ?? null;
		canReparent = !opts.group && !opts.parent;
		formKey++;
		formOpen = true;
	}

	const sectionOrder: CategoryTypeValue[] = ['EXPENSE', 'INCOME'];
	const sectionLabel: Record<CategoryTypeValue, string> = { EXPENSE: 'Dépenses', INCOME: 'Revenus' };
	const dot = (c: CategoryRead) => c.color ?? 'var(--neutral-bar)';
</script>

{#snippet menu(c: CategoryRead, siblings: CategoryRead[], index: number, isGroup: boolean)}
	<Popover.Root open={openMenu === c.id} onOpenChange={(o) => (openMenu = o ? c.id : null)}>
		<Popover.Trigger>
			{#snippet child({ props })}
				<Button {...props} variant="ghost" size="icon-sm" aria-label={`Actions pour ${c.name}`}><Ellipsis class="size-4" /></Button>
			{/snippet}
		</Popover.Trigger>
		<Popover.Content class="w-56 p-1" align="end">
			<button type="button" class="hover:bg-muted w-full rounded-md px-2.5 py-2 text-left text-sm" onclick={() => openForm({ category: c, group: isGroup })}>Modifier…</button>
			<button type="button" disabled={index === 0 || busy} class="hover:bg-muted flex w-full items-center gap-2 rounded-md px-2.5 py-2 text-left text-sm disabled:opacity-40" onclick={() => move(siblings, index, -1)}><ChevronUp class="size-4" />Monter</button>
			<button type="button" disabled={index === siblings.length - 1 || busy} class="hover:bg-muted flex w-full items-center gap-2 rounded-md px-2.5 py-2 text-left text-sm disabled:opacity-40" onclick={() => move(siblings, index, 1)}><ChevronDown class="size-4" />Descendre</button>
			{#if !c.system_kind}
				{#if !isGroup || !childrenOf.has(c.id)}
					<button type="button" class="hover:bg-muted w-full rounded-md px-2.5 py-2 text-left text-sm" onclick={() => { openMenu = null; merging = c; mergeInto = ''; }}>Fusionner dans…</button>
				{/if}
				{#if c.type === 'EXPENSE'}
					<button type="button" class="hover:bg-muted w-full rounded-md px-2.5 py-2 text-left text-sm" onclick={() => patch(c, { exclude_from_budget: !c.exclude_from_budget }, 'Impossible de modifier la catégorie.')}>{c.exclude_from_budget ? 'Remettre dans le budget' : 'Exclure du budget'}</button>
				{/if}
				<button type="button" class="hover:bg-muted w-full rounded-md px-2.5 py-2 text-left text-sm" onclick={() => patch(c, { is_archived: !c.is_archived }, 'Impossible d’archiver la catégorie.')}>{c.is_archived ? 'Désarchiver' : 'Archiver'}</button>
			{/if}
		</Popover.Content>
	</Popover.Root>
{/snippet}

{#snippet badges(c: CategoryRead)}
	{#if c.system_kind}<span class="bg-accent text-subtle-foreground inline-flex items-center gap-1 rounded-full px-1.5 py-0.5 text-[11px] font-medium"><Lock class="size-2.5" />Système</span>{/if}
	{#if c.exclude_from_budget}<span class="bg-accent text-subtle-foreground rounded-full px-1.5 py-0.5 text-[11px] font-medium">Hors budget</span>{/if}
	{#if c.is_archived}<span class="bg-accent text-muted-foreground rounded-full px-1.5 py-0.5 text-[11px] font-medium">Archivée</span>{/if}
{/snippet}

<div class="flex flex-col gap-5">
	<PageHeader title="Catégories" tabs={budgetTabs}>
		{#snippet actions()}
			<label class="text-subtle-foreground flex items-center gap-2 text-[13px]"><Switch bind:checked={showArchived} onCheckedChange={() => load()} />Afficher les archivées</label>
		{/snippet}
	</PageHeader>

	{#if error}<p role="alert" class="text-destructive text-sm">{error}</p>{/if}

	{#if loading}
		<div class="bg-card h-64 animate-pulse rounded-2xl border" aria-hidden="true"></div>
	{:else}
		{#each sectionOrder as type (type)}
			{@const typeGroups = groups.filter((g) => g.type === type)}
			<section aria-label={sectionLabel[type]} class="flex flex-col gap-3">
				<div class="flex items-center justify-between">
					<h2 class="text-muted-foreground text-[13px] font-semibold tracking-wider uppercase">{sectionLabel[type]}</h2>
					<Button variant="outline" size="sm" onclick={() => openForm({ type, group: true })}><Plus class="size-3.5" />Nouveau groupe</Button>
				</div>
				<div class="grid items-start gap-3 lg:grid-cols-2">
					{#each typeGroups as group, gi (group.id)}
						{@const children = childrenOf.get(group.id) ?? []}
						<div class={cn('bg-card overflow-hidden rounded-2xl border', group.is_archived && 'opacity-55')}>
							<div class="bg-surface-2 border-border-soft flex items-center gap-2.5 border-b px-4 py-3">
								<span class="size-2.5 shrink-0 rounded-full" style={`background: ${dot(group)}`}></span>
								<span class="flex flex-1 flex-wrap items-center gap-2 text-[15px] font-semibold">{group.name}{@render badges(group)}</span>
								{#if !group.is_archived && !group.system_kind}
									<Button variant="ghost" size="sm" class="text-positive" onclick={() => openForm({ parent: group })}><Plus class="size-3.5" />Sous-catégorie</Button>
								{/if}
								{@render menu(group, typeGroups, gi, true)}
							</div>
							{#each children as child, ci (child.id)}
								<div class={cn('border-border-soft flex min-h-12 items-center gap-3 border-t py-1 pr-3 pl-9 first:border-t-0', child.is_archived && 'opacity-55')}>
									<span class="flex min-w-0 flex-1 flex-wrap items-center gap-x-2 gap-y-1 text-sm">{child.name}{@render badges(child)}</span>
									{#if child.type === 'EXPENSE' && !child.exclude_from_budget && !child.system_kind && !child.is_archived}
										<label class="text-subtle-foreground flex items-center gap-1.5 text-xs">Report<Switch checked={child.rollover_enabled} onCheckedChange={(v) => patch(child, { rollover_enabled: v }, 'Impossible de modifier le report.')} /></label>
									{/if}
									{@render menu(child, children, ci, false)}
								</div>
							{:else}
								<p class="text-muted-foreground px-4 py-3 text-[13px]">Groupe sans sous-catégorie : il sert lui-même d’enveloppe.</p>
							{/each}
						</div>
					{/each}
				</div>
			</section>
		{/each}
	{/if}
</div>

{#key formKey}
	<CategoryForm bind:open={formOpen} category={editing} {defaultParentId} {defaultType} {groups} {canReparent} onSaved={() => { formOpen = false; load(); }} />
{/key}

<Dialog.Root open={merging !== null} onOpenChange={(o) => { if (!o) merging = null; }}>
	<Dialog.Content>
		<Dialog.Header>
			<Dialog.Title>Fusionner « {merging?.name} »</Dialog.Title>
			<Dialog.Description>
				Ses transactions, lignes ventilées, échéances, catégories par défaut des bénéficiaires, actions de règles et montants affectés (additionnés mois par mois) passent dans la catégorie choisie. « {merging?.name} » est ensuite supprimée. Irréversible.
			</Dialog.Description>
		</Dialog.Header>
		<SearchSelect bind:value={mergeInto} options={categoryOptions(categories, mergeTargets)} placeholder="Choisir la catégorie qui reste" class="w-full" />
		<Dialog.Footer>
			<Button variant="outline" onclick={() => (merging = null)}>Annuler</Button>
			<Button variant="inverse" disabled={!mergeInto || busy} onclick={confirmMerge}>Fusionner</Button>
		</Dialog.Footer>
	</Dialog.Content>
</Dialog.Root>
