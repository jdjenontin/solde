<script lang="ts">
	import { onMount } from 'svelte';
	import Plus from '@lucide/svelte/icons/plus';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as AlertDialog from '#lib/components/ui/alert-dialog/index.js';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import GoalCard, { monthlyNeed } from '#lib/features/goals/GoalCard.svelte';
	import GoalForm from '#lib/features/goals/GoalForm.svelte';
	import MoveMoneyDialog, { READY_TO_ASSIGN } from '#lib/features/budget/MoveMoneyDialog.svelte';
	import { budgetTabs } from '#lib/features/budget/tabs.js';
	import { api, errorMessage } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';
	import { currentMonth } from '#lib/date.js';
	import { formatCentimes } from '#lib/money.js';
	import { cn } from '#lib/utils.js';

	type GoalRead = components['schemas']['GoalRead'];
	type BudgetMonthRead = components['schemas']['BudgetMonthRead'];
	type Status = GoalRead['status'];

	const month = currentMonth();
	let goals = $state<GoalRead[]>([]);
	let budget = $state<BudgetMonthRead | null>(null);
	let loading = $state(true);
	let error = $state<string | null>(null);
	let tab = $state<Status>('ACTIVE');

	let formOpen = $state(false);
	let formKey = $state(0);
	let editing = $state<GoalRead | null>(null);

	let fundOpen = $state(false);
	let fundFrom = $state(READY_TO_ASSIGN);
	let fundTo = $state('');
	let fundAmount = $state('');
	let funding = $state<GoalRead | null>(null);

	let deleting = $state<GoalRead | null>(null);

	async function load() {
		const [g, b] = await Promise.all([api.GET('/api/v1/goals'), api.GET('/api/v1/budget/{month}', { params: { path: { month } } })]);
		if (!g.data) error = 'Impossible de charger les objectifs.';
		goals = g.data ?? [];
		budget = b.data ?? null;
		loading = false;
	}
	onMount(load);

	const envelope = (goal: GoalRead) => budget?.categories.find((c) => c.category_id === goal.category_id);
	const shown = $derived(goals.filter((g) => g.status === tab));
	const active = $derived(goals.filter((g) => g.status === 'ACTIVE'));
	const saved = $derived(active.reduce((s, g) => s + g.progress, 0));
	const target = $derived(active.reduce((s, g) => s + g.target_amount, 0));
	const thisMonth = $derived(active.reduce((s, g) => s + (envelope(g)?.assigned ?? 0), 0));
	const needed = $derived(active.reduce((s, g) => s + (monthlyNeed(g) ?? 0), 0));

	function openFund(goal: GoalRead) {
		funding = goal;
		fundFrom = READY_TO_ASSIGN;
		fundTo = goal.category_id;
		fundAmount = '';
		fundOpen = true;
	}

	async function setStatus(goal: GoalRead, status: Status) {
		const { error: apiError } = await api.PATCH('/api/v1/goals/{goal_id}', { params: { path: { goal_id: goal.id } }, body: { status } });
		if (apiError) error = errorMessage(apiError, 'Impossible de modifier l’objectif.');
		await load();
	}

	async function confirmDelete() {
		if (!deleting) return;
		const { error: apiError } = await api.DELETE('/api/v1/goals/{goal_id}', { params: { path: { goal_id: deleting.id } } });
		if (apiError) error = errorMessage(apiError, 'Impossible de supprimer l’objectif.');
		deleting = null;
		await load();
	}

	const tabs: { value: Status; label: string }[] = [
		{ value: 'ACTIVE', label: 'Actifs' },
		{ value: 'COMPLETED', label: 'Atteints' },
		{ value: 'ARCHIVED', label: 'Archivés' }
	];
</script>

<div class="flex flex-col gap-5">
	<PageHeader title="Objectifs" tabs={budgetTabs}>
		{#snippet actions()}
			<Button variant="inverse" onclick={() => { editing = null; formKey++; formOpen = true; }}><Plus class="size-4" />Nouvel objectif</Button>
		{/snippet}
	</PageHeader>

	{#if error}<p role="alert" class="text-destructive text-sm">{error}</p>{/if}

	<section aria-label="Synthèse" class="bg-card flex flex-wrap items-center gap-x-10 gap-y-4 rounded-2xl border px-6 py-5">
		<div>
			<div class="text-muted-foreground text-[13px]">Mis de côté</div>
			<div class="text-3xl font-semibold tracking-tight">{formatCentimes(saved)}</div>
			<div class="text-subtle-foreground text-[13px]">sur {formatCentimes(target)} visés{target ? ` · ${Math.round((saved / target) * 100)} %` : ''}</div>
		</div>
		<div>
			<div class="text-muted-foreground text-[13px]">Ce mois</div>
			<div class="text-xl font-semibold">{formatCentimes(thisMonth)} provisionnés</div>
			<div class="text-subtle-foreground text-[13px]">{formatCentimes(needed)} nécessaires pour tenir toutes les dates</div>
		</div>
		<p class="text-subtle-foreground flex-[1_1_280px] text-[13px] leading-relaxed">
			Provisionner un objectif déplace de l’argent du budget vers son enveloppe. <strong class="text-foreground">Vos comptes ne bougent pas</strong> : l’argent reste où il est, il est simplement réservé.
		</p>
	</section>

	<div role="tablist" aria-label="Statut" class="flex gap-1">
		{#each tabs as t (t.value)}
			<button type="button" role="tab" aria-selected={tab === t.value} class={cn('h-[34px] rounded-lg px-3 text-[13px]', tab === t.value ? 'bg-foreground text-background font-medium' : 'text-subtle-foreground hover:bg-muted')} onclick={() => (tab = t.value)}>
				{t.label} · {goals.filter((g) => g.status === t.value).length}
			</button>
		{/each}
	</div>

	{#if loading}
		<div class="grid gap-3.5 sm:grid-cols-2 xl:grid-cols-3" aria-hidden="true">{#each [0, 1, 2] as n (n)}<div class="bg-card h-56 animate-pulse rounded-2xl border"></div>{/each}</div>
	{:else if shown.length === 0}
		<p class="text-muted-foreground text-sm">
			{tab === 'ACTIVE' ? 'Aucun objectif en cours — créez-en un, puis provisionnez-le.' : 'Rien ici pour l’instant.'}
		</p>
	{:else}
		<div class="grid gap-3.5 sm:grid-cols-2 xl:grid-cols-3">
			{#each shown as goal (goal.id)}
				<GoalCard
					{goal}
					envelopeName={envelope(goal)?.name ?? goal.name}
					assignedThisMonth={envelope(goal)?.assigned ?? 0}
					onFund={openFund}
					onEdit={(g) => { editing = g; formKey++; formOpen = true; }}
					onStatus={setStatus}
					onDelete={(g) => (deleting = g)}
				/>
			{/each}
		</div>
	{/if}
</div>

{#key formKey}
	<GoalForm bind:open={formOpen} goal={editing} onSaved={() => { formOpen = false; load(); }} />
{/key}

<MoveMoneyDialog
	bind:open={fundOpen}
	{month}
	{budget}
	title={funding ? `Provisionner ${funding.name}` : 'Provisionner'}
	bind:from={fundFrom}
	bind:to={fundTo}
	bind:amount={fundAmount}
	suggestions={funding
		? [
				{ label: 'Mensualité nécessaire', cents: monthlyNeed(funding) ?? 0 },
				{ label: 'Pour finir', cents: Math.max(0, funding.target_amount - funding.progress) }
			]
		: []}
	onMoved={() => load()}
/>

<AlertDialog.Root open={deleting !== null} onOpenChange={(o) => { if (!o) deleting = null; }}>
	<AlertDialog.Content>
		<AlertDialog.Header>
			<AlertDialog.Title>Supprimer « {deleting?.name} » ?</AlertDialog.Title>
			<AlertDialog.Description>L’objectif disparaît ; son enveloppe et l’argent qu’elle contient restent dans le budget.</AlertDialog.Description>
		</AlertDialog.Header>
		<AlertDialog.Footer>
			<AlertDialog.Cancel>Annuler</AlertDialog.Cancel>
			<AlertDialog.Action class="bg-destructive text-destructive-foreground" onclick={confirmDelete}>Supprimer</AlertDialog.Action>
		</AlertDialog.Footer>
	</AlertDialog.Content>
</AlertDialog.Root>
