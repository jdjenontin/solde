<script lang="ts">
	import * as Sheet from '#lib/components/ui/sheet/index.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import * as Select from '#lib/components/ui/select/index.js';
	import DatePicker from '#lib/components/DatePicker.svelte';
	import MoneyInput from '#lib/components/MoneyInput.svelte';
	import { defaults, superForm } from 'sveltekit-superforms';
	import { zod4 } from 'sveltekit-superforms/adapters';
	import { transferFormSchema } from './schema';
	import { api, errorMessage } from '#lib/api/client.js';
	import { parseAmountToCentimes } from '#lib/money.js';
	import { todayIso } from '#lib/date.js';
	import type { components } from '#lib/api/schema.js';

	type TransferRead = components['schemas']['TransferRead'];
	type AccountRead = components['schemas']['AccountRead'];

	// Keyed by the caller, like TransactionForm: `transfer` seeds the form
	// once, so a new transfer to edit means a fresh instance.
	let {
		open = $bindable(false),
		transfer = null,
		accounts,
		onSaved,
		onDelete = null
	}: {
		open?: boolean;
		transfer?: TransferRead | null;
		accounts: AccountRead[];
		onSaved: (transfer: TransferRead) => void;
		onDelete?: ((transfer: TransferRead) => void) | null;
	} = $props();

	let serverError = $state<string | null>(null);

	// A reconciled leg freezes the pair; undo the reconciliation to edit it.
	const locked = transfer?.locked ?? false;
	const activeAccounts = $derived(
		accounts.filter((a) => a.is_active || a.id === transfer?.from_account_id || a.id === transfer?.to_account_id)
	);

	const { form, errors, enhance, submitting } = superForm(
		defaults(
			{
				from_account_id: transfer?.from_account_id ?? '',
				to_account_id: transfer?.to_account_id ?? '',
				amount: transfer ? (transfer.amount / 100).toFixed(2).replace('.', ',') : '',
				date: transfer?.date ?? todayIso(),
				note: transfer?.note ?? ''
			},
			zod4(transferFormSchema)
		),
		{
			id: 'transfer-form',
			warnings: { duplicateId: false },
			SPA: true,
			validators: zod4(transferFormSchema),
			async onUpdate({ form: submittedForm }) {
				if (!submittedForm.valid) return;
				serverError = null;

				const amount = Math.abs(parseAmountToCentimes(submittedForm.data.amount)!);

				const body = {
					from_account_id: submittedForm.data.from_account_id,
					to_account_id: submittedForm.data.to_account_id,
					amount,
					date: submittedForm.data.date,
					note: submittedForm.data.note?.trim() || null
				};
				const { data, error: apiError } = transfer
					? await api.PATCH('/api/v1/transfers/{transfer_group_id}', {
							params: { path: { transfer_group_id: transfer.transfer_group_id } },
							body
						})
					: await api.POST('/api/v1/transfers', { body });

				if (apiError || !data) {
					serverError = errorMessage(apiError, "Impossible d'enregistrer le virement.");
					return;
				}
				onSaved(data);
			}
		}
	);

	function accountLabel(id: string): string {
		return accounts.find((a) => a.id === id)?.name ?? 'Choisir un compte';
	}
</script>

<Sheet.Root bind:open>
	<Sheet.Content class="flex flex-col gap-0 p-0 sm:max-w-md">
		<form method="POST" use:enhance class="flex flex-1 flex-col overflow-hidden">
			<Sheet.Header>
				<Sheet.Title>{transfer ? 'Modifier le virement' : 'Nouveau virement'}</Sheet.Title>
				<Sheet.Description>
					{transfer
						? locked
							? 'Rapproché : verrouillé. Annulez le rapprochement du compte pour le modifier.'
							: 'Les deux lignes du grand livre changent ensemble ; leurs statuts sont conservés.'
						: "Déplace de l'argent entre deux comptes — les deux lignes du grand livre sont créées et liées automatiquement."}
				</Sheet.Description>
			</Sheet.Header>

			<div class="flex flex-1 flex-col gap-4 overflow-y-auto p-4">
				<div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
					<div class="flex flex-col gap-1.5">
						<Label>Depuis</Label>
						<Select.Root type="single" bind:value={$form.from_account_id}>
							<Select.Trigger class="w-full">{accountLabel($form.from_account_id)}</Select.Trigger>
							<Select.Content class="max-h-60">
								{#each activeAccounts as account (account.id)}
									<Select.Item value={account.id} label={account.name} />
								{/each}
							</Select.Content>
						</Select.Root>
						{#if $errors.from_account_id}
							<p class="text-destructive text-sm">{$errors.from_account_id}</p>
						{/if}
					</div>
					<div class="flex flex-col gap-1.5">
						<Label>Vers</Label>
						<Select.Root type="single" bind:value={$form.to_account_id}>
							<Select.Trigger class="w-full">{accountLabel($form.to_account_id)}</Select.Trigger>
							<Select.Content class="max-h-60">
								{#each activeAccounts as account (account.id)}
									<Select.Item value={account.id} label={account.name} />
								{/each}
							</Select.Content>
						</Select.Root>
						{#if $errors.to_account_id}
							<p class="text-destructive text-sm">{$errors.to_account_id}</p>
						{/if}
					</div>
				</div>

				<div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
					<div class="flex flex-col gap-1.5">
						<Label for="transfer-amount">Montant</Label>
						<MoneyInput id="transfer-amount" bind:value={$form.amount} placeholder="0,00" />
						{#if $errors.amount}<p class="text-destructive text-sm">{$errors.amount}</p>{/if}
					</div>
					<div class="flex flex-col gap-1.5">
						<Label for="transfer-date">Date</Label>
						<DatePicker id="transfer-date" bind:value={$form.date} />
						{#if $errors.date}<p class="text-destructive text-sm">{$errors.date}</p>{/if}
					</div>
				</div>

				<div class="flex flex-col gap-1.5">
					<Label for="transfer-note">Note (optionnel)</Label>
					<Input id="transfer-note" bind:value={$form.note} />
				</div>

				{#if serverError}<p class="text-destructive text-sm">{serverError}</p>{/if}
			</div>

			<Sheet.Footer class="flex-row items-center gap-2 border-t">
				{#if transfer && onDelete && !locked}
					<Button type="button" variant="destructive" onclick={() => onDelete(transfer)}>Supprimer</Button>
				{/if}
				<span class="flex-1"></span>
				<Button type="button" variant="outline" onclick={() => (open = false)}>Annuler</Button>
				<Button type="submit" disabled={$submitting || locked}>
					{$submitting ? 'Enregistrement…' : 'Enregistrer'}
				</Button>
			</Sheet.Footer>
		</form>
	</Sheet.Content>
</Sheet.Root>
