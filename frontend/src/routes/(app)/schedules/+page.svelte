<script lang="ts">
	import { onMount } from 'svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Badge } from '#lib/components/ui/badge/index.js';
	import * as Card from '#lib/components/ui/card/index.js';
	import * as AlertDialog from '#lib/components/ui/alert-dialog/index.js';
	import Amount from '#lib/components/Amount.svelte';
	import ScheduleForm from '#lib/features/schedules/ScheduleForm.svelte';
	import UpcomingBills from '#lib/features/schedules/UpcomingBills.svelte';
	import SubscriptionsList from '#lib/features/schedules/SubscriptionsList.svelte';
	import RecurringSuggestions from '#lib/features/schedules/RecurringSuggestions.svelte';
	import { api, errorMessage } from '#lib/api/client.js';
	import { formatDate } from '#lib/date.js';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import Plus from '@lucide/svelte/icons/plus';
	import type { components } from '#lib/api/schema.js';

	type ScheduleRead = components['schemas']['ScheduleRead'];
	type UpcomingRead = components['schemas']['UpcomingRead'];
	type UpcomingOccurrence = components['schemas']['UpcomingOccurrence'];
	type AccountRead = components['schemas']['AccountRead'];
	type CategoryRead = components['schemas']['CategoryRead'];
	type SubscriptionsRead = components['schemas']['SubscriptionsRead'];
	type RecurringSuggestionsRead = components['schemas']['RecurringSuggestionsRead'];
	type RecurringSuggestionRead = components['schemas']['RecurringSuggestionRead'];

	let schedules = $state<ScheduleRead[]>([]);
	let upcomingReport = $state<UpcomingRead | null>(null);
	let accounts = $state<AccountRead[]>([]);
	let categories = $state<CategoryRead[]>([]);
	let subscriptionsReport = $state<SubscriptionsRead | null>(null);
	let suggestionsReport = $state<RecurringSuggestionsRead | null>(null);
	let dismissedSuggestion = $state<RecurringSuggestionRead | null>(null);
	let loading = $state(true);
	let error = $state<string | null>(null);
	let pendingKey = $state<string | null>(null);

	let dialogOpen = $state(false);
	let dialogKey = $state(0);
	let editing = $state<ScheduleRead | null>(null);
	let seeded = $state<RecurringSuggestionRead | null>(null);

	let confirmDeleteOpen = $state(false);
	let deleting = $state<ScheduleRead | null>(null);

	const accountNameById = $derived(new Map(accounts.map((a) => [a.id, a.name])));
	const categoryNameById = $derived(new Map(categories.map((c) => [c.id, c.name])));

	async function loadAll() {
		const [
			schedulesRes,
			upcomingRes,
			accountsRes,
			categoriesRes,
			subscriptionsRes,
			suggestionsRes
		] = await Promise.all([
			api.GET('/api/v1/schedules', { params: { query: {} } }),
			api.GET('/api/v1/schedules/upcoming', { params: { query: {} } }),
			api.GET('/api/v1/accounts', { params: { query: { active: true } } }),
			api.GET('/api/v1/categories', { params: { query: { include_archived: false } } }),
			api.GET('/api/v1/reports/subscriptions'),
			// REC-4: derived from the ledger on every load, so a schedule created
			// below simply stops appearing here.
			api.GET('/api/v1/schedules/suggestions', { params: { query: {} } })
		]);

		if (schedulesRes.error || upcomingRes.error) {
			error = errorMessage(
				schedulesRes.error ?? upcomingRes.error,
				'Impossible de charger les échéances.'
			);
		}
		schedules = schedulesRes.data ?? [];
		upcomingReport = upcomingRes.data ?? null;
		accounts = accountsRes.data ?? [];
		categories = categoriesRes.data ?? [];
		subscriptionsReport = subscriptionsRes.data ?? null;
		suggestionsReport = suggestionsRes.data ?? null;
	}

	onMount(async () => {
		loading = true;
		// Auto-post schedules are posted by the server's own sweep.
		await loadAll();
		loading = false;
	});

	function openCreate() {
		editing = null;
		seeded = null;
		dialogKey++;
		dialogOpen = true;
	}

	function acceptSuggestion(suggestion: RecurringSuggestionRead) {
		editing = null;
		seeded = suggestion;
		dialogKey++;
		dialogOpen = true;
	}

	async function dismissSuggestion(suggestion: RecurringSuggestionRead) {
		const { error: apiError } = await api.POST(
			'/api/v1/schedules/suggestions/{signature}/dismiss',
			{ params: { path: { signature: suggestion.signature } } }
		);
		if (apiError) {
			error = errorMessage(apiError, 'Impossible d’ignorer cette suggestion.');
			return;
		}
		dismissedSuggestion = suggestion;
		await loadAll();
	}

	async function restoreSuggestion(suggestion: RecurringSuggestionRead) {
		const { error: apiError } = await api.DELETE(
			'/api/v1/schedules/suggestions/{signature}/dismiss',
			{ params: { path: { signature: suggestion.signature } } }
		);
		if (apiError) {
			error = errorMessage(apiError, 'Impossible de rétablir cette suggestion.');
			return;
		}
		dismissedSuggestion = null;
		await loadAll();
	}

	function openEdit(schedule: ScheduleRead) {
		editing = schedule;
		seeded = null;
		dialogKey++;
		dialogOpen = true;
	}

	async function handleSaved() {
		dialogOpen = false;
		// A saved suggestion is now a declared schedule, so it drops out of the
		// suggestions list on its own — and the undo prompt with it.
		seeded = null;
		dismissedSuggestion = null;
		await loadAll();
	}

	async function confirmOccurrence(occurrence: UpcomingOccurrence) {
		pendingKey = `${occurrence.schedule_id}|${occurrence.date}`;
		error = null;
		const { error: apiError } = await api.POST('/api/v1/schedules/{schedule_id}/post', {
			params: { path: { schedule_id: occurrence.schedule_id } },
			body: { date: occurrence.date }
		});
		if (apiError) {
			error = errorMessage(apiError, "Impossible d'enregistrer l'échéance.");
		}
		pendingKey = null;
		await loadAll();
	}

	async function skipOccurrence(occurrence: UpcomingOccurrence) {
		pendingKey = `${occurrence.schedule_id}|${occurrence.date}`;
		error = null;
		const { error: apiError } = await api.POST('/api/v1/schedules/{schedule_id}/skips', {
			params: { path: { schedule_id: occurrence.schedule_id } },
			body: { date: occurrence.date }
		});
		if (apiError) error = errorMessage(apiError, 'Impossible de sauter l’échéance.');
		pendingKey = null;
		await loadAll();
	}

	async function restoreOccurrence(occurrence: UpcomingOccurrence) {
		pendingKey = `${occurrence.schedule_id}|${occurrence.date}`;
		error = null;
		const { error: apiError } = await api.DELETE('/api/v1/schedules/{schedule_id}/skips/{occurrence_date}', {
			params: { path: { schedule_id: occurrence.schedule_id, occurrence_date: occurrence.date } }
		});
		if (apiError) error = errorMessage(apiError, 'Impossible de rétablir l’échéance.');
		pendingKey = null;
		await loadAll();
	}

	async function togglePause(schedule: ScheduleRead) {
		const { error: apiError } = await api.PATCH('/api/v1/schedules/{schedule_id}', {
			params: { path: { schedule_id: schedule.id } },
			body: { is_active: !schedule.is_active }
		});
		if (apiError) {
			error = errorMessage(apiError, 'Impossible de mettre à jour l’échéance.');
			return;
		}
		await loadAll();
	}

	function requestDelete(schedule: ScheduleRead) {
		deleting = schedule;
		confirmDeleteOpen = true;
	}

	async function runDelete() {
		if (!deleting) return;
		const { error: apiError } = await api.DELETE('/api/v1/schedules/{schedule_id}', {
			params: { path: { schedule_id: deleting.id } }
		});
		if (apiError) {
			error = errorMessage(apiError, 'Impossible de supprimer l’échéance.');
		}
		confirmDeleteOpen = false;
		deleting = null;
		await loadAll();
	}
</script>

<div class="flex flex-col gap-5">
	<PageHeader
		title="Échéances"
		description="Revenus, factures et abonnements qui reviennent. Rien n’entre dans le registre avant confirmation, sauf les échéances automatiques (enregistrées seules le jour J)."
	>
		{#snippet actions()}
			<Button variant="inverse" onclick={openCreate} disabled={accounts.length === 0}><Plus class="size-4" />Nouvelle échéance</Button>
		{/snippet}
	</PageHeader>

	{#if error}<p role="alert" class="text-destructive text-sm">{error}</p>{/if}

	{#if loading}
		<div class="bg-card h-64 animate-pulse rounded-2xl border" aria-hidden="true"></div>
	{:else}
		<div class="flex flex-wrap items-start gap-5">
		<div class="flex min-w-0 flex-[999_1_600px] flex-col gap-4">
		<UpcomingBills
			report={upcomingReport}
			{accountNameById}
			{categoryNameById}
			{pendingKey}
			onConfirm={confirmOccurrence}
			onSkip={skipOccurrence}
			onRestore={restoreOccurrence}
		/>

		{@render allSchedules()}
		</div>
		<aside class="flex min-w-0 flex-[1_1_340px] flex-col gap-4">
		<div id="detected" class="scroll-mt-6">
		<RecurringSuggestions
			report={suggestionsReport}
			{categoryNameById}
			dismissed={dismissedSuggestion}
			onAccept={acceptSuggestion}
			onDismiss={dismissSuggestion}
			onRestore={restoreSuggestion}
		/>

		</div>
		<div id="subscriptions" class="scroll-mt-6"><SubscriptionsList report={subscriptionsReport} {categoryNameById} /></div>
		</aside>
		</div>
	{/if}
</div>

{#snippet allSchedules()}
		<Card.Root>
			<Card.Header>
				<Card.Title>Toutes les échéances · {schedules.length}</Card.Title>
			</Card.Header>
			<Card.Content class="flex flex-col gap-2">
				{#if schedules.length === 0}
					<p class="text-muted-foreground text-sm">
						Aucune échéance. Créez-en une pour vos loyers, abonnements ou salaires.
					</p>
				{:else}
					{#each schedules as schedule (schedule.id)}
						<div
							class="flex flex-wrap items-center justify-between gap-3 border-b pb-3 last:border-0 last:pb-0"
							class:opacity-60={!schedule.is_active}
						>
							<div class="flex min-w-0 flex-col gap-0.5">
								<div class="flex items-center gap-2">
									<span class="truncate font-medium">{schedule.description ?? 'Sans libellé'}</span>
									{#if !schedule.is_active}<Badge variant="outline">En pause</Badge>{/if}
									{#if schedule.auto_post}<Badge variant="secondary">Automatique</Badge>{/if}
								</div>
								<span class="text-muted-foreground text-xs">
									{schedule.rrule_label} · {accountNameById.get(schedule.account_id) ?? ''}
									{#if schedule.next_due_date}
										· prochaine le {formatDate(schedule.next_due_date)}
									{:else}
										· terminée
									{/if}
								</span>
							</div>
							<div class="flex items-center gap-2">
								<Amount cents={schedule.amount} tone="signed" class="font-medium" />
								<Button variant="ghost" size="sm" onclick={() => togglePause(schedule)}>
									{schedule.is_active ? 'Mettre en pause' : 'Reprendre'}
								</Button>
								<Button variant="ghost" size="sm" onclick={() => openEdit(schedule)}>
									Modifier
								</Button>
								<Button variant="ghost" size="sm" onclick={() => requestDelete(schedule)}>
									Supprimer
								</Button>
							</div>
						</div>
					{/each}
				{/if}
			</Card.Content>
		</Card.Root>
{/snippet}

{#key dialogKey}
	<ScheduleForm
		bind:open={dialogOpen}
		schedule={editing}
		seed={seeded}
		{accounts}
		{categories}
		onSaved={handleSaved}
	/>
{/key}

<AlertDialog.Root bind:open={confirmDeleteOpen}>
	<AlertDialog.Content>
		<AlertDialog.Header>
			<AlertDialog.Title>Supprimer cette échéance ?</AlertDialog.Title>
			<AlertDialog.Description>
				Les transactions déjà enregistrées à partir de cette échéance sont conservées : seul le
				modèle est supprimé.
			</AlertDialog.Description>
		</AlertDialog.Header>
		<AlertDialog.Footer>
			<AlertDialog.Cancel>Annuler</AlertDialog.Cancel>
			<AlertDialog.Action onclick={runDelete}>Supprimer</AlertDialog.Action>
		</AlertDialog.Footer>
	</AlertDialog.Content>
</AlertDialog.Root>
