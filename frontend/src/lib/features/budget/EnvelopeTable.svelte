<script lang="ts">
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import Repeat from '@lucide/svelte/icons/repeat';
	import Plus from '@lucide/svelte/icons/plus';
	import MoneyInput from '#lib/components/MoneyInput.svelte';
	import MoneyPill from '#lib/components/MoneyPill.svelte';
	import StatePill from '#lib/components/StatePill.svelte';
	import EnvelopeBar from '#lib/components/EnvelopeBar.svelte';
	import { formatCentimes } from '#lib/money.js';
	import { cn } from '#lib/utils.js';
	import { envelopeKind, type EnvelopeKind } from '#lib/envelope.js';
	import type { components } from '#lib/api/schema.js';

	type BudgetCategoryRead = components['schemas']['BudgetCategoryRead'];

	export type Filter = 'all' | 'watch' | 'over';

	let {
		groups,
		childrenByGroup,
		pace = null,
		editing = $bindable(),
		filter = $bindable('all'),
		selectedId = null,
		notes = {},
		onCommit,
		onSelect
	}: {
		groups: BudgetCategoryRead[];
		childrenByGroup: Map<string, BudgetCategoryRead[]>;
		/** How far through the month today is (0…1), or `null` for a closed or
		 *  future month — see `#lib/envelope.js`. */
		pace?: number | null;
		editing: Record<string, string>;
		filter?: Filter;
		selectedId?: string | null;
		/** A second line under an envelope's name, by category id (a goal's
		 *  progress, a bill's due date). */
		notes?: Record<string, string>;
		onCommit: (row: BudgetCategoryRead) => void;
		onSelect?: (row: BudgetCategoryRead) => void;
	} = $props();

	type Envelope = { category: BudgetCategoryRead; label: string; isGroupOwn: boolean; kind: EnvelopeKind };
	type Block = { group: BudgetCategoryRead; standalone: boolean; envelopes: Envelope[] };

	let sortByRest = $state(false);
	let collapsed = $state<Record<string, boolean>>({});

	// A group can hold money directly (a transaction categorised to the group,
	// or a move into it), but normally holds none — so its own row only appears
	// when it isn't empty, rather than a row of zeros under every group.
	function hasOwnMoney(group: BudgetCategoryRead): boolean {
		return group.assigned !== 0 || group.activity !== 0 || group.available !== 0;
	}

	function envelopeOf(c: BudgetCategoryRead, label: string, isGroupOwn = false): Envelope {
		return { category: c, label, isGroupOwn, kind: envelopeKind(c.available, c.activity, { pace, rolloverEnabled: c.rollover_enabled }) };
	}

	function envelopesOf(group: BudgetCategoryRead, children: BudgetCategoryRead[]): Envelope[] {
		if (children.length === 0) return [envelopeOf(group, group.name)];
		const own = hasOwnMoney(group) ? [envelopeOf(group, 'Hors sous-catégorie', true)] : [];
		return [...own, ...children.map((c) => envelopeOf(c, c.name))];
	}

	const allEnvelopes = $derived(groups.flatMap((g) => envelopesOf(g, childrenByGroup.get(g.category_id) ?? [])));
	const counts = $derived({
		all: allEnvelopes.length,
		watch: allEnvelopes.filter((e) => e.kind === 'over' || e.kind === 'pace').length,
		over: allEnvelopes.filter((e) => e.kind === 'over').length
	});

	function passes(e: Envelope): boolean {
		if (filter === 'over') return e.kind === 'over';
		if (filter === 'watch') return e.kind === 'over' || e.kind === 'pace';
		return true;
	}

	const blocks = $derived.by<Block[]>(() => {
		const out: Block[] = [];
		for (const group of groups) {
			const children = childrenByGroup.get(group.category_id) ?? [];
			let envelopes = envelopesOf(group, children).filter(passes);
			if (envelopes.length === 0) continue;
			if (sortByRest) envelopes = [...envelopes].sort((a, b) => a.category.available - b.category.available);
			out.push({ group, standalone: children.length === 0, envelopes });
		}
		return out;
	});

	// Collapsing is a browsing convenience; while a filter is on it would hide
	// the very rows the filter surfaced, so it steps aside.
	const collapsible = $derived(filter === 'all');
	const isCollapsed = (id: string) => collapsible && collapsed[id] === true;

	const FILTERS: { value: Filter; label: string; count: () => number }[] = [
		{ value: 'all', label: 'Toutes', count: () => counts.all },
		{ value: 'watch', label: 'À surveiller', count: () => counts.watch },
		{ value: 'over', label: 'Dépassées', count: () => counts.over }
	];

	const GRID = 'grid grid-cols-[minmax(200px,1.5fr)_minmax(120px,1.2fr)_112px_108px_118px] items-center gap-4';
	const noteFor = (e: Envelope) =>
		notes[e.category.category_id] ??
		(e.kind === 'over' ? `Dépasse de ${formatCentimes(-e.category.available)}` : e.category.rollover_enabled ? 'Report activé' : '');
</script>

<section aria-label="Enveloppes" class="bg-card min-w-0 overflow-hidden rounded-2xl border">
	<div class="flex flex-wrap items-center justify-between gap-2 border-b px-3 py-2.5">
		<div role="group" aria-label="Filtrer" class="flex flex-wrap gap-1">
			{#each FILTERS as f (f.value)}
				<button
					type="button"
					aria-pressed={filter === f.value}
					class={cn('h-[34px] rounded-lg px-3 text-[13px]', filter === f.value ? 'bg-foreground text-background font-medium' : 'text-subtle-foreground hover:bg-muted')}
					onclick={() => (filter = f.value)}>{f.label} · {f.count()}</button
				>
			{/each}
		</div>
		<label class="text-subtle-foreground flex min-h-[34px] items-center gap-2 text-[13px]">
			<input type="checkbox" bind:checked={sortByRest} class="border-input size-4 rounded" />Trier par reste croissant
		</label>
	</div>

	{#if blocks.length === 0}
		<p class="text-muted-foreground py-8 text-center text-sm">
			{filter === 'over' ? 'Aucune enveloppe dépassée. ' : filter === 'watch' ? 'Rien à surveiller pour l’instant.' : 'Aucune enveloppe.'}
		</p>
	{:else}
		<!-- Desktop: aligned columns are what make a budget scannable. -->
		<div class="hidden overflow-x-auto md:block">
			<div class="min-w-[740px]">
				<div class={cn(GRID, 'text-muted-foreground border-b px-4 py-3 text-xs font-medium')}>
					<span>Enveloppe</span>
					<span class="flex items-center gap-1.5">Utilisé ce mois
						{#if pace !== null}<span class="inline-flex items-center gap-1"><span class="bg-foreground h-3 w-0.5 rounded-full"></span>aujourd’hui</span>{/if}
					</span>
					<span class="text-right">Affecté</span>
					<span class="text-right">Dépensé</span>
					<span class="text-right">Reste</span>
				</div>
				{#each blocks as block (block.group.category_id)}
					{#if !block.standalone}
						<div class={cn(GRID, 'bg-surface-2 border-border-soft border-b px-4 pt-3.5 pb-2')}>
							<span class="flex items-center gap-2">
								<button
									type="button"
									aria-expanded={!isCollapsed(block.group.category_id)}
									disabled={!collapsible}
									class="text-subtle-foreground flex min-h-7 items-center gap-1.5 text-xs font-semibold tracking-wider uppercase"
									onclick={() => (collapsed[block.group.category_id] = !collapsed[block.group.category_id])}
								>
									<ChevronDown class={cn('size-3.5 transition-transform', isCollapsed(block.group.category_id) && '-rotate-90')} />{block.group.name}
								</button>
								{#if block.envelopes.some((e) => e.category.rollover_enabled)}
									<span title="Le reste est reporté au mois suivant" class="bg-accent text-subtle-foreground inline-flex items-center gap-1 rounded-full px-1.5 py-0.5 text-[11px] font-medium"><Repeat class="size-2.5" />Report</span>
								{/if}
							</span>
							<span></span>
							<span class="text-muted-foreground text-right text-[13px]">{formatCentimes(block.group.rollup_assigned)}</span>
							<span class="text-muted-foreground text-right text-[13px]">{formatCentimes(block.group.rollup_activity)}</span>
							<span class="text-subtle-foreground text-right text-[13px] font-semibold">{formatCentimes(block.group.rollup_available)}</span>
						</div>
					{/if}
					{#if !isCollapsed(block.group.category_id)}
						{#each block.envelopes as e (e.category.category_id + (e.isGroupOwn ? ':own' : ''))}
							{@render row(e)}
						{/each}
					{/if}
				{/each}
			</div>
		</div>

		<!-- Mobile: one card per group, leading with what's left. -->
		<div class="flex flex-col md:hidden">
			{#each blocks as block (block.group.category_id)}
				{#if !block.standalone}
					<div class="bg-surface-2 border-border-soft flex items-baseline justify-between border-b px-4 py-2.5">
						<span class="text-subtle-foreground text-xs font-semibold tracking-wider uppercase">{block.group.name}</span>
						<span class="text-[15px] font-semibold">{formatCentimes(block.group.rollup_available)}</span>
					</div>
				{/if}
				{#each block.envelopes as e (e.category.category_id + (e.isGroupOwn ? ':own' : ''))}
					<button type="button" class="border-border-soft block w-full border-b px-4 py-3 text-left" onclick={() => onSelect?.(e.category)}>
						<span class="flex items-center justify-between gap-2 text-sm">
							<span class="flex items-center gap-1.5">{e.label}<StatePill kind={e.kind} /></span>
							<MoneyPill cents={e.category.available} />
						</span>
						<EnvelopeBar class="mt-2" available={e.category.available} activity={e.category.activity} {pace} rolloverEnabled={e.category.rollover_enabled} />
						<span class="text-muted-foreground mt-1 block text-xs">{formatCentimes(-e.category.activity)} dépensés sur {formatCentimes(e.category.available - e.category.activity)}</span>
					</button>
				{/each}
			{/each}
		</div>
	{/if}

	<div class="px-4 py-3.5">
		<a href="/budget/categories" class="text-subtle-foreground hover:bg-muted inline-flex h-9 items-center gap-2 rounded-lg border border-dashed border-input px-2.5 text-[13px]"><Plus class="size-3.5" />Nouvelle enveloppe</a>
	</div>
</section>

{#snippet row(e: Envelope)}
	{@const c = e.category}
	{@const note = noteFor(e)}
	<div
		class={cn(GRID, 'border-border-soft cursor-pointer border-b px-4 py-2.5', selectedId === c.category_id ? 'bg-primary-tint' : 'hover:bg-surface-2')}
		role="button"
		tabindex="0"
		aria-pressed={selectedId === c.category_id}
		aria-label={`Détail de ${e.label}`}
		onclick={(ev) => {
			if (!(ev.target as HTMLElement).closest('input')) onSelect?.(c);
		}}
		onkeydown={(ev) => {
			if ((ev.key === 'Enter' || ev.key === ' ') && !(ev.target as HTMLElement).closest('input')) {
				ev.preventDefault();
				onSelect?.(c);
			}
		}}
	>
		<div class="min-w-0">
			<div class="flex items-center gap-2 text-sm font-medium"><span class="truncate">{e.label}</span><StatePill kind={e.kind} /></div>
			{#if note}<div class={cn('mt-0.5 truncate text-xs', e.kind === 'over' ? 'text-negative' : 'text-muted-foreground')}>{note}</div>{/if}
		</div>
		<EnvelopeBar available={c.available} activity={c.activity} {pace} rolloverEnabled={c.rollover_enabled} />
		<MoneyInput
			bind:value={editing[c.category_id]}
			aria-label={`Montant affecté à ${e.label}`}
			class="bg-muted h-8 justify-self-end border-transparent text-right"
			onblur={() => onCommit(c)}
			onkeydown={(ev: KeyboardEvent) => {
				if (ev.key === 'Enter') (ev.currentTarget as HTMLInputElement).blur();
			}}
		/>
		<span class="text-muted-foreground text-right text-sm">{formatCentimes(c.activity)}</span>
		<span class="text-right"><MoneyPill cents={c.available} /></span>
	</div>
{/snippet}
