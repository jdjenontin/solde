<script lang="ts">
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import { Switch } from '#lib/components/ui/switch/index.js';
	import * as Select from '#lib/components/ui/select/index.js';
	import SearchSelect from '#lib/components/SearchSelect.svelte';
	import { categoryOptions } from '#lib/features/budget/category-options.js';
	import DatePicker from '#lib/components/DatePicker.svelte';
	import MoneyInput from '#lib/components/MoneyInput.svelte';
	import { defaults, superForm } from 'sveltekit-superforms';
	import { zod4 } from 'sveltekit-superforms/adapters';
	import {
		buildRrule,
		endModes,
		frequencies,
		frequencyLabels,
		parseRrule,
		scheduleFormSchema,
		type EndMode,
		type Frequency,
		type MonthlyMode
	} from './schema';
	import { api, errorMessage } from '#lib/api/client.js';
	import { formatDate } from '#lib/date.js';
	import { parseAmountToCentimes } from '#lib/money.js';
	import type { components } from '#lib/api/schema.js';

	type ScheduleRead = components['schemas']['ScheduleRead'];
	type AccountRead = components['schemas']['AccountRead'];
	type CategoryRead = components['schemas']['CategoryRead'];
	type RecurringSuggestionRead = components['schemas']['RecurringSuggestionRead'];

	let {
		open = $bindable(false),
		schedule = null,
		seed = null,
		accounts,
		categories,
		onSaved
	}: {
		open?: boolean;
		schedule?: ScheduleRead | null;
		/** REC-4: a detected recurrence, pre-filling a *new* schedule. It fills
		 *  the same fields an existing schedule would, so accepting a suggestion
		 *  goes through this form — and its validation — like anything else. */
		seed?: RecurringSuggestionRead | null;
		accounts: AccountRead[];
		categories: CategoryRead[];
		onSaved: (schedule: ScheduleRead) => void;
	} = $props();

	let serverError = $state<string | null>(null);

	// An edit and a suggestion fill the form from the same shape; only an edit
	// PATCHes an existing row afterwards.
	const source = schedule ?? seed;
	const existingRule = source ? parseRrule(source.rrule) : null;
	const todayIso = new Date().toISOString().slice(0, 10);

	const initialData = {
		account_id: source?.account_id ?? accounts[0]?.id ?? '',
		type: (source?.type ?? 'EXPENSE') as 'INCOME' | 'EXPENSE',
		amount: source ? (Math.abs(source.amount) / 100).toFixed(2).replace('.', ',') : '',
		category_id: source?.category_id ?? '',
		payee_name: '',
		description: source?.description ?? '',
		dtstart: source?.dtstart ?? todayIso,
		frequency: (existingRule?.frequency ?? 'MONTHLY') as Frequency,
		interval: existingRule?.interval ?? 1,
		monthly_mode: (existingRule?.monthly_mode ?? 'DAY_OF_MONTH') as MonthlyMode,
		end_mode: (existingRule?.end_mode ?? 'NEVER') as EndMode,
		end_count: existingRule?.end_count ?? 12,
		end_until: existingRule?.end_until ?? '',
		auto_post: schedule?.auto_post ?? false
	};

	const { form, errors, enhance, submitting } = superForm(
		defaults(initialData, zod4(scheduleFormSchema)),
		{
			SPA: true,
			validators: zod4(scheduleFormSchema),
			async onUpdate({ form: submittedForm }) {
				if (!submittedForm.valid) return;
				serverError = null;

				const magnitude = parseAmountToCentimes(submittedForm.data.amount);
				if (magnitude === null || magnitude === 0) {
					serverError = 'Montant invalide.';
					return;
				}
				// The form takes a positive figure and the type decides the sign,
				// so a user can never accidentally save an expense that credits
				// the account (the API would reject it anyway).
				const amount =
					submittedForm.data.type === 'EXPENSE' ? -Math.abs(magnitude) : Math.abs(magnitude);

				if (submittedForm.data.type === 'EXPENSE' && !submittedForm.data.category_id) {
					serverError = 'Une échéance de dépense doit avoir une catégorie.';
					return;
				}

				const rrule = buildRrule(submittedForm.data);
				const body = {
					account_id: submittedForm.data.account_id,
					amount,
					category_id: submittedForm.data.category_id || null,
					payee_name: submittedForm.data.payee_name || null,
					description: submittedForm.data.description || null,
					rrule,
					dtstart: submittedForm.data.dtstart,
					auto_post: submittedForm.data.auto_post
				};

				const { data, error: apiError } = schedule
					? await api.PATCH('/api/v1/schedules/{schedule_id}', {
							params: { path: { schedule_id: schedule.id } },
							body
						})
					: await api.POST('/api/v1/schedules', {
							body: {
								...body,
								type: submittedForm.data.type,
								// A detected series already knows its payee; a name typed
								// here wins, so the two can never disagree.
								payee_id: submittedForm.data.payee_name ? null : (seed?.payee_id ?? null)
							}
						});

				if (apiError || !data) {
					serverError = errorMessage(apiError, "Impossible d'enregistrer l'échéance.");
					return;
				}
				onSaved(data);
			}
		}
	);

	const expenseCategories = $derived(
		categories.filter((c) => c.parent_id !== null && c.type === $form.type && !c.exclude_from_budget)
	);
	const accountName = $derived(accounts.find((a) => a.id === $form.account_id)?.name ?? 'Choisir');
	const dayOfMonth = $derived(Number($form.dtstart.slice(8, 10) || '1'));
</script>

<Dialog.Root bind:open>
	<Dialog.Content class="max-h-[90vh] overflow-y-auto">
		<Dialog.Header>
			<Dialog.Title>{schedule ? "Modifier l'échéance" : 'Nouvelle échéance'}</Dialog.Title>
			<Dialog.Description>
				{#if seed}
					Détectée dans votre historique : {seed.occurrences} prélèvements depuis le
					{formatDate(seed.first_seen)}. Vérifiez, puis enregistrez — rien n'est créé avant.
				{:else}
					Une échéance ne crée aucune transaction tant qu'elle n'est pas confirmée — sauf si vous
					activez la validation automatique.
				{/if}
			</Dialog.Description>
		</Dialog.Header>
		<form method="POST" use:enhance class="flex flex-col gap-4">
			{#if !schedule}
				<div class="flex flex-col gap-1.5">
					<Label>Type</Label>
					<Select.Root type="single" bind:value={$form.type}>
						<Select.Trigger class="w-full">
							{$form.type === 'EXPENSE' ? 'Dépense' : 'Revenu'}
						</Select.Trigger>
						<Select.Content>
							<Select.Item value="EXPENSE" label="Dépense" />
							<Select.Item value="INCOME" label="Revenu" />
						</Select.Content>
					</Select.Root>
				</div>
			{/if}

			<div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
				<div class="flex flex-col gap-1.5">
					<Label for="schedule-amount">Montant</Label>
					<MoneyInput id="schedule-amount" name="amount" bind:value={$form.amount} placeholder="0,00" />
					{#if $errors.amount}<p class="text-destructive text-sm">{$errors.amount}</p>{/if}
				</div>
				<div class="flex flex-col gap-1.5">
					<Label>Compte</Label>
					<Select.Root type="single" bind:value={$form.account_id}>
						<Select.Trigger class="w-full">{accountName}</Select.Trigger>
						<Select.Content class="max-h-60">
							{#each accounts as account (account.id)}
								<Select.Item value={account.id} label={account.name} />
							{/each}
						</Select.Content>
					</Select.Root>
					{#if $errors.account_id}<p class="text-destructive text-sm">{$errors.account_id}</p>{/if}
				</div>
			</div>

			<div class="flex flex-col gap-1.5">
				<Label>Catégorie</Label>
				<SearchSelect bind:value={$form.category_id} options={categoryOptions(categories, expenseCategories)} class="w-full" />
			</div>

			<div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
				<div class="flex flex-col gap-1.5">
					<Label for="schedule-payee">Bénéficiaire (optionnel)</Label>
					<Input id="schedule-payee" name="payee_name" bind:value={$form.payee_name} />
				</div>
				<div class="flex flex-col gap-1.5">
					<Label for="schedule-description">Libellé</Label>
					<Input id="schedule-description" name="description" bind:value={$form.description} />
				</div>
			</div>

			<div class="border-border flex flex-col gap-4 rounded-lg border p-3">
				<div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
					<div class="flex flex-col gap-1.5">
						<Label for="schedule-dtstart">Première échéance</Label>
						<DatePicker id="schedule-dtstart" bind:value={$form.dtstart} />
						{#if $errors.dtstart}<p class="text-destructive text-sm">{$errors.dtstart}</p>{/if}
					</div>
					<div class="flex flex-col gap-1.5">
						<Label>Fréquence</Label>
						<Select.Root type="single" bind:value={$form.frequency}>
							<Select.Trigger class="w-full">
								{frequencyLabels[$form.frequency as Frequency]}
							</Select.Trigger>
							<Select.Content>
								{#each frequencies as frequency (frequency)}
									<Select.Item value={frequency} label={frequencyLabels[frequency]} />
								{/each}
							</Select.Content>
						</Select.Root>
					</div>
				</div>

				{#if $form.frequency === 'MONTHLY'}
					<div class="flex flex-col gap-1.5">
						<Label>Jour du mois</Label>
						<Select.Root type="single" bind:value={$form.monthly_mode}>
							<Select.Trigger class="w-full">
								{$form.monthly_mode === 'LAST_DAY'
									? 'Le dernier jour du mois'
									: `Le ${dayOfMonth} du mois`}
							</Select.Trigger>
							<Select.Content>
								<Select.Item value="DAY_OF_MONTH" label={`Le ${dayOfMonth} du mois`} />
								<Select.Item value="LAST_DAY" label="Le dernier jour du mois" />
							</Select.Content>
						</Select.Root>
						{#if $form.monthly_mode === 'DAY_OF_MONTH' && dayOfMonth > 28}
							<!-- RFC 5545 skips a month that has no such day, which is
							     almost never what someone scheduling rent wants. -->
							<p class="text-warning text-xs">
								Le {dayOfMonth} n'existe pas tous les mois : ces mois-là seront ignorés.
								Choisissez « le dernier jour du mois » pour ne jamais en sauter.
							</p>
						{/if}
					</div>
				{/if}

				<div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
					<div class="flex flex-col gap-1.5">
						<Label for="schedule-interval">Répéter tous les</Label>
						<Input
							id="schedule-interval"
							type="number"
							min="1"
							max="99"
							bind:value={$form.interval}
						/>
					</div>
					<div class="flex flex-col gap-1.5">
						<Label>Fin</Label>
						<Select.Root type="single" bind:value={$form.end_mode}>
							<Select.Trigger class="w-full">
								{$form.end_mode === 'NEVER'
									? 'Jamais'
									: $form.end_mode === 'COUNT'
										? 'Après N échéances'
										: "À une date"}
							</Select.Trigger>
							<Select.Content>
								{#each endModes as mode (mode)}
									<Select.Item
										value={mode}
										label={mode === 'NEVER'
											? 'Jamais'
											: mode === 'COUNT'
												? 'Après N échéances'
												: 'À une date'}
									/>
								{/each}
							</Select.Content>
						</Select.Root>
					</div>
				</div>

				{#if $form.end_mode === 'COUNT'}
					<div class="flex flex-col gap-1.5">
						<Label for="schedule-count">Nombre d'échéances</Label>
						<Input id="schedule-count" type="number" min="1" max="999" bind:value={$form.end_count} />
					</div>
				{:else if $form.end_mode === 'UNTIL'}
					<div class="flex flex-col gap-1.5">
						<Label for="schedule-until">Jusqu'au</Label>
						<DatePicker id="schedule-until" bind:value={$form.end_until} />
					</div>
				{/if}
			</div>

			<div class="flex items-start justify-between gap-4">
				<div class="flex flex-col gap-0.5">
					<Label for="schedule-auto-post">Valider automatiquement</Label>
					<span class="text-muted-foreground text-xs">
						Désactivé, l'échéance vous est proposée à confirmer et n'entre au registre qu'après
						votre accord.
					</span>
				</div>
				<Switch id="schedule-auto-post" bind:checked={$form.auto_post} />
			</div>

			{#if serverError}<p class="text-destructive text-sm">{serverError}</p>{/if}

			<Dialog.Footer>
				<Button type="button" variant="outline" onclick={() => (open = false)}>Annuler</Button>
				<Button type="submit" disabled={$submitting}>
					{$submitting ? 'Enregistrement…' : 'Enregistrer'}
				</Button>
			</Dialog.Footer>
		</form>
	</Dialog.Content>
</Dialog.Root>
