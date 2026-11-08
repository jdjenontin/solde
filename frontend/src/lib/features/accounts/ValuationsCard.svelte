<script lang="ts">
	import { onMount } from 'svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import * as Card from '#lib/components/ui/card/index.js';
	import * as Table from '#lib/components/ui/table/index.js';
	import Amount from '#lib/components/Amount.svelte';
	import DatePicker from '#lib/components/DatePicker.svelte';
	import MoneyInput from '#lib/components/MoneyInput.svelte';
	import { api, errorMessage } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';
	import { parseAmountToCentimes } from '#lib/money.js';
	import { formatDate } from '#lib/date.js';

	type AccountRead = components['schemas']['AccountRead'];
	type ValuationRead = components['schemas']['ValuationRead'];

	// ACC-7 — "the ledger can't see it": a dated fact about an off-budget
	// account (market value, outstanding capital). The balance is still
	// derived — latest fact plus the ledger after it — so deleting one simply
	// falls back. The card is only rendered for off-budget accounts.
	let {
		account,
		onChanged
	}: {
		account: AccountRead;
		/** Balances moved: the parent re-reads the account. */
		onChanged: () => void;
	} = $props();

	let valuations = $state<ValuationRead[]>([]);
	let error = $state<string | null>(null);
	let saving = $state(false);
	let deleting = $state<string | null>(null);

	let date = $state(new Date().toISOString().slice(0, 10));
	let valueText = $state('');
	let note = $state('');

	// The user types the magnitude; the sign follows the account, which is
	// what the API enforces (a liability's valuation is its outstanding capital).
	const value = $derived.by(() => {
		const cents = parseAmountToCentimes(valueText);
		if (cents === null) return null;
		return account.is_liability ? -Math.abs(cents) : Math.abs(cents);
	});

	async function load() {
		const { data, error: apiError } = await api.GET('/api/v1/accounts/{account_id}/valuations', {
			params: { path: { account_id: account.id } }
		});
		if (apiError) error = errorMessage(apiError, 'Impossible de charger les valorisations.');
		else valuations = data ?? [];
	}

	async function save() {
		if (value === null) return;
		saving = true;
		error = null;
		const { error: apiError } = await api.POST('/api/v1/accounts/{account_id}/valuations', {
			params: { path: { account_id: account.id } },
			body: { date, value, note: note.trim() || null }
		});
		if (apiError) {
			error = errorMessage(apiError, "Impossible d'enregistrer la valorisation.");
		} else {
			valueText = '';
			note = '';
			await load();
			onChanged();
		}
		saving = false;
	}

	async function remove(valuation: ValuationRead) {
		deleting = valuation.id;
		error = null;
		const { error: apiError } = await api.DELETE(
			'/api/v1/accounts/{account_id}/valuations/{valuation_id}',
			{ params: { path: { account_id: account.id, valuation_id: valuation.id } } }
		);
		if (apiError) {
			error = errorMessage(apiError, 'Impossible de supprimer cette valorisation.');
		} else {
			await load();
			onChanged();
		}
		deleting = null;
	}

	onMount(load);
</script>

<Card.Root>
	<Card.Header>
		<Card.Title>Valorisations</Card.Title>
		<Card.Description>
			{account.is_liability
				? 'Le capital restant dû indiqué par le prêteur, à une date donnée.'
				: 'La valeur indiquée par votre établissement, à une date donnée.'}
			Le solde repart de la dernière valorisation, puis ajoute les opérations qui la suivent.
		</Card.Description>
	</Card.Header>
	<Card.Content class="flex flex-col gap-4">
		<form
			class="flex flex-wrap items-end gap-3"
			onsubmit={(event) => {
				event.preventDefault();
				save();
			}}
		>
			<div class="flex flex-col gap-1.5">
				<Label for="valuation-date">Date</Label>
				<DatePicker id="valuation-date" bind:value={date} />
			</div>
			<div class="flex flex-col gap-1.5">
				<Label for="valuation-value">{account.is_liability ? 'Capital restant dû' : 'Valeur'}</Label>
				<MoneyInput id="valuation-value" class="w-36 text-right" bind:value={valueText} placeholder="0,00" />
			</div>
			<div class="flex flex-col gap-1.5">
				<Label for="valuation-note">Note (optionnel)</Label>
				<Input id="valuation-note" class="w-48" bind:value={note} />
			</div>
			<Button type="submit" size="sm" disabled={saving || value === null}>
				{saving ? 'Enregistrement…' : 'Enregistrer'}
			</Button>
		</form>

		{#if error}
			<p class="text-destructive text-sm">{error}</p>
		{/if}

		{#if valuations.length > 0}
			<Table.Root>
				<Table.Header>
					<Table.Row>
						<Table.Head>Date</Table.Head>
						<Table.Head class="text-right">Valeur</Table.Head>
						<Table.Head>Note</Table.Head>
						<Table.Head class="text-right"></Table.Head>
					</Table.Row>
				</Table.Header>
				<Table.Body>
					{#each valuations as valuation (valuation.id)}
						<Table.Row>
							<Table.Cell class="tabular-nums whitespace-nowrap">{formatDate(valuation.date)}</Table.Cell>
							<Table.Cell class="text-right"><Amount cents={valuation.value} tone="balance" /></Table.Cell>
							<Table.Cell class="text-muted-foreground">{valuation.note ?? ''}</Table.Cell>
							<Table.Cell class="text-right">
								<Button
									variant="ghost"
									size="sm"
									disabled={deleting === valuation.id}
									onclick={() => remove(valuation)}
								>
									Supprimer
								</Button>
							</Table.Cell>
						</Table.Row>
					{/each}
				</Table.Body>
			</Table.Root>
		{:else}
			<p class="text-muted-foreground text-sm">Aucune valorisation : le solde suit le grand livre.</p>
		{/if}
	</Card.Content>
</Card.Root>
