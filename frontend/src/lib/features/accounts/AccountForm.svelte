<script lang="ts">
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import { Switch } from '#lib/components/ui/switch/index.js';
	import * as Select from '#lib/components/ui/select/index.js';
	import DatePicker from '#lib/components/DatePicker.svelte';
	import MoneyInput from '#lib/components/MoneyInput.svelte';
	import { defaults, superForm } from 'sveltekit-superforms';
	import { zod4 } from 'sveltekit-superforms/adapters';
	import { accountFormSchema, accountTypeLabels, accountTypes } from './schema';
	import { api, errorMessage } from '#lib/api/client.js';
	import { parseAmountToCentimes } from '#lib/money.js';
	import type { components } from '#lib/api/schema.js';

	type AccountRead = components['schemas']['AccountRead'];

	let {
		open = $bindable(false),
		account = null,
		onSaved
	}: {
		open?: boolean;
		account?: AccountRead | null;
		onSaved: (account: AccountRead) => void;
	} = $props();

	let serverError = $state<string | null>(null);

	const initialData = account
		? {
				name: account.name,
				type: account.type,
				opening_balance: (account.opening_balance / 100).toFixed(2).replace('.', ','),
				opening_date: account.opening_date,
				on_budget: account.on_budget,
				is_liability: account.is_liability,
				description: account.description ?? ''
			}
		: {
				name: '',
				type: 'CHECKING' as const,
				opening_balance: '0,00',
				opening_date: new Date().toISOString().slice(0, 10),
				on_budget: true,
				is_liability: false,
				description: ''
			};

	const { form, errors, enhance, submitting } = superForm(
		defaults(initialData, zod4(accountFormSchema)),
		{
			SPA: true,
			validators: zod4(accountFormSchema),
			async onUpdate({ form: submittedForm }) {
				if (!submittedForm.valid) return;
				serverError = null;

				const centimes = parseAmountToCentimes(submittedForm.data.opening_balance);
				if (centimes === null) {
					serverError = 'Montant invalide.';
					return;
				}

				const body = {
					name: submittedForm.data.name,
					type: submittedForm.data.type,
					currency: 'EUR',
					opening_balance: centimes,
					opening_date: submittedForm.data.opening_date,
					account_number: null,
					on_budget: submittedForm.data.on_budget,
					is_liability: submittedForm.data.is_liability,
					description: submittedForm.data.description || null
				};

				const { data, error: apiError } = account
					? await api.PATCH('/api/v1/accounts/{account_id}', {
							params: { path: { account_id: account.id } },
							body
						})
					: await api.POST('/api/v1/accounts', { body });

				if (apiError || !data) {
					serverError = errorMessage(apiError, "Impossible d'enregistrer le compte.");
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
			<Dialog.Title>{account ? 'Modifier le compte' : 'Nouveau compte'}</Dialog.Title>
			<Dialog.Description>
				{account
					? 'Modifiez les informations du compte.'
					: "Renseignez le solde et la date d'ouverture — le solde courant se recalcule automatiquement à partir des transactions."}
			</Dialog.Description>
		</Dialog.Header>
		<form method="POST" use:enhance class="flex flex-col gap-4">
			<div class="flex flex-col gap-1.5">
				<Label for="account-name">Nom</Label>
				<Input id="account-name" name="name" bind:value={$form.name} />
				{#if $errors.name}<p class="text-destructive text-sm">{$errors.name}</p>{/if}
			</div>

			<div class="flex flex-col gap-1.5">
				<Label>Type</Label>
				<Select.Root type="single" bind:value={$form.type}>
					<Select.Trigger class="w-full">
						{accountTypeLabels[$form.type as keyof typeof accountTypeLabels] ?? 'Choisir un type'}
					</Select.Trigger>
					<Select.Content class="max-h-60">
						{#each accountTypes as type (type)}
							<Select.Item value={type} label={accountTypeLabels[type]} />
						{/each}
					</Select.Content>
				</Select.Root>
			</div>

			<div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
				<div class="flex flex-col gap-1.5">
					<Label for="account-opening-balance">Solde initial</Label>
					<MoneyInput
						id="account-opening-balance"
						name="opening_balance"
						bind:value={$form.opening_balance}
						allowNegative
						placeholder="0,00"
					/>
					{#if $errors.opening_balance}
						<p class="text-destructive text-sm">{$errors.opening_balance}</p>
					{/if}
				</div>
				<div class="flex flex-col gap-1.5">
					<Label for="account-opening-date">Date d'ouverture</Label>
					<DatePicker id="account-opening-date" bind:value={$form.opening_date} />
					{#if $errors.opening_date}
						<p class="text-destructive text-sm">{$errors.opening_date}</p>
					{/if}
				</div>
			</div>

			<div class="flex items-center justify-between">
				<Label for="account-on-budget">Inclure dans le budget</Label>
				<Switch id="account-on-budget" bind:checked={$form.on_budget} />
			</div>
			<div class="flex items-center justify-between">
				<Label for="account-is-liability">Compte de dette (carte de crédit, prêt…)</Label>
				<Switch id="account-is-liability" bind:checked={$form.is_liability} />
			</div>

			<div class="flex flex-col gap-1.5">
				<Label for="account-description">Description (optionnel)</Label>
				<Input id="account-description" name="description" bind:value={$form.description} />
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
