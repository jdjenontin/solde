<script lang="ts">
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import { goto } from '$app/navigation';
	import ChevronLeft from '@lucide/svelte/icons/chevron-left';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import { Button } from '#lib/components/ui/button/index.js';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import { api, errorMessage } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';
	import { currentMonth, formatDate, monthDateRange, monthLabel, shiftMonth } from '#lib/date.js';
	import { monthPace } from '#lib/envelope.js';
	import { formatCentimes, parseAmountToCentimes } from '#lib/money.js';
	import EnvelopeTable, { type Filter } from '#lib/features/budget/EnvelopeTable.svelte';
	import EnvelopePanel from '#lib/features/budget/EnvelopePanel.svelte';
	import MoveMoneyDialog, { READY_TO_ASSIGN } from '#lib/features/budget/MoveMoneyDialog.svelte';
	import { budgetTabs } from '#lib/features/budget/tabs.js';
	import { shell } from '#lib/state/shell.svelte.js';
	import { cn } from '#lib/utils.js';

	type BudgetCategoryRead = components['schemas']['BudgetCategoryRead'];
	type BudgetMonthRead = components['schemas']['BudgetMonthRead'];
	type GoalRead = components['schemas']['GoalRead'];
	type PayeeRead = components['schemas']['PayeeRead'];

	// A plain (no thousands grouping) editable form of centimes — grouping only
	// matters for display, and would fight the user while typing.
	function centsToPlain(cents: number): string {
		const sign = cents < 0 ? '-' : '';
		const abs = Math.abs(cents);
		return `${sign}${Math.floor(abs / 100)},${String(abs % 100).padStart(2, '0')}`;
	}

	let month = $state(page.url.searchParams.get('month') ?? currentMonth());
	let budget = $state<BudgetMonthRead | null>(null);
	let income = $state(0);
	let goals = $state<GoalRead[]>([]);
	let payees = $state<PayeeRead[]>([]);
	let loading = $state(true);
	let error = $state<string | null>(null);
	let editing = $state<Record<string, string>>({});
	let filter = $state<Filter>((page.url.searchParams.get('filter') as Filter | null) ?? 'all');
	let selectedId = $state<string | null>(page.url.searchParams.get('category'));

	let moveOpen = $state(page.url.searchParams.has('move'));
	let moveFrom = $state('');
	let moveTo = $state('');
	let moveAmount = $state('');

	function sync(data: BudgetMonthRead) {
		budget = data;
		editing = Object.fromEntries(data.categories.map((c) => [c.category_id, centsToPlain(c.assigned)]));
	}

	async function load() {
		loading = !budget;
		error = null;
		const { from, to } = monthDateRange(month);
		const [b, inc] = await Promise.all([
			api.GET('/api/v1/budget/{month}', { params: { path: { month } } }),
			api.GET('/api/v1/transactions', { params: { query: { type: 'INCOME', date_from: from, date_to: to, limit: 200 } } })
		]);
		if (b.error) error = errorMessage(b.error, 'Impossible de charger le budget.');
		else if (b.data) sync(b.data);
		income = (inc.data?.data ?? []).reduce((s, t) => s + t.amount, 0);
		loading = false;
	}

	onMount(async () => {
		const [g, p] = await Promise.all([api.GET('/api/v1/goals'), api.GET('/api/v1/payees', { params: { query: {} } })]);
		goals = g.data ?? [];
		payees = p.data ?? [];
		await load();
	});

	function changeMonth(next: string) {
		month = next;
		goto(`/budget${next === currentMonth() ? '' : `?month=${next}`}`, { replace: true, shallow: true });
		load();
	}

	async function commitAssigned(category: BudgetCategoryRead) {
		const cents = parseAmountToCentimes(editing[category.category_id] ?? '');
		if (cents === null) {
			editing[category.category_id] = centsToPlain(category.assigned);
			return;
		}
		if (cents === category.assigned) return;
		await assign(category.category_id, cents);
	}

	async function assign(categoryId: string, cents: number) {
		const { data, error: apiError } = await api.PUT('/api/v1/budget/{month}/categories/{category_id}', {
			params: { path: { month, category_id: categoryId } },
			body: { assigned_amount: cents }
		});
		if (apiError || !data) {
			error = errorMessage(apiError, 'Impossible de mettre à jour l’allocation.');
			const c = budget?.categories.find((x) => x.category_id === categoryId);
			if (c) editing[categoryId] = centsToPlain(c.assigned);
			return;
		}
		sync(data);
	}

	function openMove(opts: { from?: string; to?: string; amount?: number } = {}) {
		moveFrom = opts.from ?? '';
		moveTo = opts.to ?? '';
		moveAmount = opts.amount ? centsToPlain(opts.amount) : '';
		moveOpen = true;
	}

	function moved(next: BudgetMonthRead) {
		sync(next);
		shell.refreshUnread();
	}

	const pace = $derived(monthPace(month));
	const daysLeft = $derived.by(() => {
		if (pace === null) return null;
		const now = new Date();
		return new Date(now.getFullYear(), now.getMonth() + 1, 0).getDate() - now.getDate() + 1;
	});

	const groups = $derived(budget?.categories.filter((c) => c.parent_id === null) ?? []);
	const childrenByGroup = $derived.by(() => {
		const map = new Map<string, BudgetCategoryRead[]>();
		for (const c of budget?.categories ?? []) {
			if (c.parent_id === null) continue;
			map.set(c.parent_id, [...(map.get(c.parent_id) ?? []), c]);
		}
		return map;
	});
	const leaves = $derived((budget?.categories ?? []).filter((c) => !childrenByGroup.has(c.category_id)));
	const selected = $derived(budget?.categories.find((c) => c.category_id === selectedId) ?? null);
	const payeeName = $derived(new Map(payees.map((p) => [p.id, p.name])));

	const notes = $derived(
		Object.fromEntries(
			goals
				.filter((g) => g.status === 'ACTIVE')
				.map((g) => [
					g.category_id,
					`${formatCentimes(g.progress)} sur ${formatCentimes(g.target_amount)}${g.target_date ? ` · ${formatDate(g.target_date)}` : ''}`
				])
		)
	);

	// The banner shows one problem with its fix: the most overspent envelope,
	// and where the money could come from.
	const worst = $derived(leaves.filter((c) => c.available < 0).sort((a, b) => a.available - b.available)[0] ?? null);
	const coverFrom = $derived.by(() => {
		if (!worst) return null;
		const need = -worst.available;
		// A sibling first (Loisirs covers Restaurants before the loan envelope
		// does), then the roomiest everyday envelope. Savings never volunteer.
		const sibling = (c: BudgetCategoryRead) => (c.parent_id !== null && c.parent_id === worst.parent_id ? 1 : 0);
		return (
			leaves
				.filter((c) => !c.rollover_enabled && c.available >= need && c.category_id !== worst.category_id)
				.sort((a, b) => sibling(b) - sibling(a) || b.available - a.available)[0] ?? null
		);
	});

	// "Reste par groupe": what is *left*, biggest first — the question the page exists to answer.
	const slices = $derived(
		groups
			.map((g) => ({ id: g.category_id, name: g.name, left: g.rollup_available }))
			.filter((s) => s.left > 0)
			.sort((a, b) => b.left - a.left)
	);
	const sliceTotal = $derived(slices.reduce((s, x) => s + x.left, 0));
	const sliceShades = ['bg-primary', 'bg-primary/70', 'bg-primary/45', 'bg-neutral-bar', 'bg-neutral-bar/70', 'bg-neutral-bar/45'];

	const rta = $derived(budget?.ready_to_assign ?? 0);
	const rtaHint = $derived(rta > 0 ? 'à répartir' : rta < 0 ? 'trop affecté' : 'budget équilibré');
</script>

<div class="flex flex-col gap-5">
	<PageHeader title="Budget" tabs={budgetTabs}>
		{#snippet actions()}
			<Button variant="outline" size="icon" aria-label="Mois précédent" onclick={() => changeMonth(shiftMonth(month, -1))}><ChevronLeft class="size-[18px]" /></Button>
			<div class="min-w-36 text-center">
				<div class="text-base font-semibold">{monthLabel(month)}</div>
				{#if daysLeft !== null}<div class="text-muted-foreground text-xs">{daysLeft} {daysLeft > 1 ? 'jours restants' : 'jour restant'}</div>{/if}
			</div>
			<Button variant="outline" size="icon" aria-label="Mois suivant" onclick={() => changeMonth(shiftMonth(month, 1))}><ChevronRight class="size-[18px]" /></Button>
			{#if month !== currentMonth()}<Button variant="outline" onclick={() => changeMonth(currentMonth())}>Aujourd’hui</Button>{/if}
		{/snippet}
	</PageHeader>

	{#if error}<p role="alert" class="text-destructive text-sm">{error}</p>{/if}

	{#if loading}
		<div class="bg-card h-40 animate-pulse rounded-2xl border" aria-hidden="true"></div>
	{:else if budget}
		<section aria-label="Synthèse du mois" class="flex flex-wrap gap-4">
			<div class="bg-inverse text-inverse-foreground flex flex-[1_1_300px] flex-col gap-3.5 rounded-2xl px-6 py-5">
				<div class="text-inverse-muted text-[13px]">À affecter</div>
				<div class="flex flex-wrap items-baseline gap-2.5">
					<span class={cn('text-[44px] leading-none font-semibold tracking-tight', rta < 0 && 'text-negative')}>{formatCentimes(rta)}</span>
					<span class="text-inverse-muted text-[13px]">{rtaHint}</span>
				</div>
				<div class="flex flex-wrap gap-2">
					<Button class="bg-inverse-foreground text-inverse hover:bg-inverse-foreground/90" disabled={rta <= 0} onclick={() => openMove({ from: READY_TO_ASSIGN })}>Répartir…</Button>
					<Button variant="outline" class="border-inverse-border text-inverse-foreground hover:bg-inverse-border bg-transparent" onclick={() => openMove()}>Déplacer de l’argent</Button>
				</div>
			</div>
			<div class="bg-card flex flex-[2_1_420px] flex-col gap-3.5 rounded-2xl border px-6 py-5">
				<div class="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2">
					<div>
						<div class="text-muted-foreground text-[13px]">Reste à dépenser</div>
						<div class="mt-0.5 text-3xl font-semibold tracking-tight">{formatCentimes(budget.total_available)}</div>
					</div>
					<dl class="flex flex-wrap gap-x-7 gap-y-1.5">
						<div><dt class="text-muted-foreground text-xs">Revenus</dt><dd class="mt-0.5 text-[15px] font-semibold">{formatCentimes(income)}</dd></div>
						<div><dt class="text-muted-foreground text-xs">Affecté</dt><dd class="mt-0.5 text-[15px] font-semibold">{formatCentimes(budget.total_assigned)}</dd></div>
						<div><dt class="text-muted-foreground text-xs">Dépensé</dt><dd class="mt-0.5 text-[15px] font-semibold">{formatCentimes(Math.max(0, -budget.total_activity))}</dd></div>
					</dl>
				</div>
				{#if slices.length}
					<div>
						<div class="text-muted-foreground mb-1.5 text-xs">Reste par groupe</div>
						<div role="img" aria-label={`Reste par groupe : ${slices.map((s) => `${s.name} ${formatCentimes(s.left)}`).join(', ')}`} class="flex h-2.5 gap-0.5">
							{#each slices as s, i (s.id)}
								<div class={cn('min-w-1.5 first:rounded-l last:rounded-r', sliceShades[Math.min(i, sliceShades.length - 1)])} style={`flex: ${s.left} 1 0`}></div>
							{/each}
						</div>
						<div class="text-subtle-foreground mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs">
							{#each slices as s, i (s.id)}
								<span class="inline-flex items-center gap-1.5"><span class={cn('size-2 rounded-sm', sliceShades[Math.min(i, sliceShades.length - 1)])}></span>{s.name} {formatCentimes(s.left)}</span>
							{/each}
						</div>
						{#if sliceTotal !== budget.total_available}
							<div class="text-muted-foreground mt-1 text-xs">Hors répartition : {formatCentimes(budget.total_available - sliceTotal)} (groupes dépassés)</div>
						{/if}
					</div>
				{/if}
			</div>
		</section>

		{#if worst}
			<section aria-label="À traiter" class="bg-warning-bg border-warning-border flex flex-wrap items-center gap-x-4 gap-y-3 rounded-xl border px-4.5 py-3.5">
				<CircleAlert class="text-negative size-5 shrink-0" />
				<p class="text-warning-foreground flex-[1_1_260px] text-sm"><strong>{worst.name} dépasse de {formatCentimes(-worst.available)}.</strong> Couvrez-le maintenant pour démarrer le mois suivant à zéro.</p>
				<div class="flex flex-wrap gap-2">
					{#if coverFrom}
						<Button size="sm" variant="outline" class="border-warning-border text-warning-foreground" onclick={() => openMove({ from: coverFrom!.category_id, to: worst!.category_id, amount: -worst!.available })}>Depuis {coverFrom.name} · {formatCentimes(coverFrom.available)}</Button>
					{/if}
					{#if rta >= -worst.available}
						<Button size="sm" variant="outline" class="border-warning-border text-warning-foreground" onclick={() => openMove({ from: READY_TO_ASSIGN, to: worst!.category_id, amount: -worst!.available })}>Depuis À affecter</Button>
					{:else}
						<Button size="sm" variant="outline" class="border-warning-border text-warning-foreground" onclick={() => openMove({ to: worst!.category_id, amount: -worst!.available })}>Choisir d’où…</Button>
					{/if}
				</div>
			</section>
		{/if}

		{#if groups.length === 0}
			<p class="text-muted-foreground text-sm">Aucune catégorie de dépense — créez-en depuis <a href="/budget/categories" class="underline">Catégories</a>.</p>
		{:else}
			<div class="flex flex-wrap items-start gap-5">
				<div class="min-w-0 flex-[999_1_640px]">
					<EnvelopeTable {groups} {childrenByGroup} {pace} {notes} {selectedId} bind:editing bind:filter onCommit={commitAssigned} onSelect={(c) => (selectedId = selectedId === c.category_id ? null : c.category_id)} />
				</div>
				{#if selected}
					<div class="min-w-0 flex-[1_1_320px] lg:sticky lg:top-6">
						<EnvelopePanel
							{month}
							envelope={selected}
							groupName={selected.parent_id ? (budget.categories.find((c) => c.category_id === selected.parent_id)?.name ?? null) : null}
							daysLeft={daysLeft}
							{payeeName}
							onClose={() => (selectedId = null)}
							onMove={(id) => openMove({ to: id })}
							onAssign={(cents) => assign(selected.category_id, cents)}
							onChanged={load}
						/>
					</div>
				{/if}
			</div>
		{/if}
	{/if}
</div>

<MoveMoneyDialog bind:open={moveOpen} {month} {budget} bind:from={moveFrom} bind:to={moveTo} bind:amount={moveAmount} onMoved={moved} />
