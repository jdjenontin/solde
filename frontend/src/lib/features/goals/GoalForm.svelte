<script lang="ts">
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import * as Select from '#lib/components/ui/select/index.js';
	import DatePicker from '#lib/components/DatePicker.svelte';
	import MoneyInput from '#lib/components/MoneyInput.svelte';
	import { defaults, superForm } from 'sveltekit-superforms';
	import { zod4 } from 'sveltekit-superforms/adapters';
	import { goalFormSchema, goalStatusLabels, goalStatuses } from './schema';
	import { api, errorMessage } from '#lib/api/client.js';
	import { parseAmountToCentimes } from '#lib/money.js';
	import type { components } from '#lib/api/schema.js';

	type GoalRead = components['schemas']['GoalRead'];

	let {
		open = $bindable(false),
		goal = null,
		onSaved
	}: {
		open?: boolean;
		goal?: GoalRead | null;
		onSaved: (goal: GoalRead) => void;
	} = $props();

	let serverError = $state<string | null>(null);

	const initialData = goal
		? {
				name: goal.name,
				target_amount: (goal.target_amount / 100).toFixed(2).replace('.', ','),
				target_date: goal.target_date ?? '',
				status: goal.status
			}
		: {
				name: '',
				target_amount: '',
				target_date: '',
				status: 'ACTIVE' as const
			};

	const { form, errors, enhance, submitting } = superForm(
		defaults(initialData, zod4(goalFormSchema)),
		{
			SPA: true,
			validators: zod4(goalFormSchema),
			async onUpdate({ form: submittedForm }) {
				if (!submittedForm.valid) return;
				serverError = null;

				const cents = parseAmountToCentimes(submittedForm.data.target_amount);
				if (cents === null) {
					serverError = 'Montant invalide.';
					return;
				}

				const { data, error: apiError } = goal
					? await api.PATCH('/api/v1/goals/{goal_id}', {
							params: { path: { goal_id: goal.id } },
							body: {
								target_amount: cents,
								target_date: submittedForm.data.target_date || null,
								status: submittedForm.data.status
							}
						})
					: await api.POST('/api/v1/goals', {
							body: {
								name: submittedForm.data.name,
								target_amount: cents,
								target_date: submittedForm.data.target_date || null
							}
						});

				if (apiError || !data) {
					serverError = errorMessage(apiError, "Impossible d'enregistrer l'objectif.");
					return;
				}
				onSaved(data);
			}
		}
	);
</script>

<Dialog.Root bind:open>
	<Dialog.Content>
		<Dialog.Header>
			<Dialog.Title>{goal ? "Modifier l'objectif" : 'Nouvel objectif'}</Dialog.Title>
			<Dialog.Description>
				{goal
					? "Ajustez le montant cible, l'échéance ou le statut."
					: 'Un objectif est une enveloppe budgétaire dédiée — provisionnez-la ensuite depuis sa carte.'}
			</Dialog.Description>
		</Dialog.Header>
		<form method="POST" use:enhance class="flex flex-col gap-4">
			<div class="flex flex-col gap-1.5">
				<Label for="goal-name">Nom</Label>
				{#if goal}
					<p class="text-muted-foreground text-sm">{goal.name}</p>
				{:else}
					<Input id="goal-name" name="name" bind:value={$form.name} />
					{#if $errors.name}<p class="text-destructive text-sm">{$errors.name}</p>{/if}
				{/if}
			</div>

			<div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
				<div class="flex flex-col gap-1.5">
					<Label for="goal-target-amount">Montant cible</Label>
					<MoneyInput
						id="goal-target-amount"
						name="target_amount"
						bind:value={$form.target_amount}
						placeholder="0,00"
					/>
					{#if $errors.target_amount}
						<p class="text-destructive text-sm">{$errors.target_amount}</p>
					{/if}
				</div>
				<div class="flex flex-col gap-1.5">
					<Label for="goal-target-date">Échéance (optionnel)</Label>
					<DatePicker id="goal-target-date" bind:value={$form.target_date} placeholder="Aucune échéance" />
				</div>
			</div>

			{#if goal}
				<div class="flex flex-col gap-1.5">
					<Label>Statut</Label>
					<Select.Root type="single" bind:value={$form.status}>
						<Select.Trigger class="w-full">
							{goalStatusLabels[$form.status as keyof typeof goalStatusLabels]}
						</Select.Trigger>
						<Select.Content class="max-h-60">
							{#each goalStatuses as status (status)}
								<Select.Item value={status} label={goalStatusLabels[status]} />
							{/each}
						</Select.Content>
					</Select.Root>
				</div>
			{/if}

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
