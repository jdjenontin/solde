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
	import { formatCentimes, parseAmountToCentimes } from '#lib/money.js';
	import { formatDate } from '#lib/date.js';

	type AccountRead = components['schemas']['AccountRead'];
	type LoanRead = components['schemas']['LoanRead'];

	// ACC-8 — the loan's terms, and everything the server derives from them
	// (schedule, payoff date, remaining interest). Nothing here is stored but
	// the terms; the projection restarts from the valuation-corrected balance.
	let { account }: { account: AccountRead } = $props();

	let loan = $state<LoanRead | null>(null);
	let loaded = $state(false);
	let editing = $state(false);
	let saving = $state(false);
	let error = $state<string | null>(null);
	let showSchedule = $state(false);

	let lender = $state('');
	let rateText = $state('');
	let termText = $state('');
	let paymentText = $state('');
	let startDate = $state(new Date().toISOString().slice(0, 10));

	const payment = $derived(parseAmountToCentimes(paymentText));
	// The rate stays a string on the wire (Decimal server-side): normalise the
	// French comma, never go through a float.
	const rate = $derived(/^\d{1,3}(?:[.,]\d{1,3})?$/.test(rateText.trim()) ? rateText.trim().replace(',', '.') : null);
	const term = $derived(termText.trim() === '' ? null : Number(termText));
	const canSave = $derived(payment !== null && payment > 0 && rate !== null && (term === null || term > 0));

	const percentFormatter = new Intl.NumberFormat('fr-FR', { style: 'percent', minimumFractionDigits: 2, maximumFractionDigits: 3 });
	function formatRate(value: string): string {
		// Display only: the Decimal string → a percentage label.
		return percentFormatter.format(Number(value) / 100);
	}

	function startEditing() {
		lender = loan?.lender ?? '';
		rateText = loan ? loan.interest_rate.replace('.', ',') : '';
		termText = loan?.term_months != null ? String(loan.term_months) : '';
		paymentText = loan ? (loan.monthly_payment / 100).toFixed(2).replace('.', ',') : '';
		startDate = loan?.start_date ?? new Date().toISOString().slice(0, 10);
		editing = true;
	}

	async function load() {
		const { data, error: apiError, response } = await api.GET('/api/v1/accounts/{account_id}/loan', {
			params: { path: { account_id: account.id } }
		});
		if (apiError && response.status !== 404) {
			error = errorMessage(apiError, 'Impossible de charger le prêt.');
		}
		loan = data ?? null;
		loaded = true;
	}

	async function save() {
		if (!canSave || payment === null || rate === null) return;
		saving = true;
		error = null;
		const { data, error: apiError } = await api.PUT('/api/v1/accounts/{account_id}/loan', {
			params: { path: { account_id: account.id } },
			body: {
				lender: lender.trim() || null,
				interest_rate: rate,
				term_months: term,
				monthly_payment: payment,
				start_date: startDate
			}
		});
		if (apiError || !data) {
			error = errorMessage(apiError, "Impossible d'enregistrer les conditions du prêt.");
		} else {
			loan = data;
			editing = false;
		}
		saving = false;
	}

	onMount(load);
</script>

<Card.Root>
	<Card.Header>
		<div class="flex flex-wrap items-center justify-between gap-2">
			<div>
				<Card.Title>Prêt</Card.Title>
				<Card.Description>
					Conditions du prêt et tableau d'amortissement calculé à partir du capital restant dû.
				</Card.Description>
			</div>
			{#if loaded && !editing}
				<Button variant="outline" size="sm" onclick={startEditing}>
					{loan ? 'Modifier les conditions' : 'Renseigner les conditions'}
				</Button>
			{/if}
		</div>
	</Card.Header>
	<Card.Content class="flex flex-col gap-4">
		{#if error}
			<p class="text-destructive text-sm">{error}</p>
		{/if}

		{#if editing}
			<form
				class="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3"
				onsubmit={(event) => {
					event.preventDefault();
					save();
				}}
			>
				<div class="flex flex-col gap-1.5">
					<Label for="loan-lender">Prêteur (optionnel)</Label>
					<Input id="loan-lender" bind:value={lender} />
				</div>
				<div class="flex flex-col gap-1.5">
					<Label for="loan-rate">Taux annuel (%)</Label>
					<Input id="loan-rate" class="text-right" inputmode="decimal" placeholder="4,500" bind:value={rateText} />
				</div>
				<div class="flex flex-col gap-1.5">
					<Label for="loan-term">Durée (mois, optionnel)</Label>
					<Input id="loan-term" class="text-right" inputmode="numeric" placeholder="240" bind:value={termText} />
				</div>
				<div class="flex flex-col gap-1.5">
					<Label for="loan-payment">Mensualité (capital + intérêts)</Label>
					<MoneyInput id="loan-payment" class="text-right" placeholder="0,00" bind:value={paymentText} />
				</div>
				<div class="flex flex-col gap-1.5">
					<Label for="loan-start">Première échéance</Label>
					<DatePicker id="loan-start" bind:value={startDate} />
				</div>
				<div class="flex items-end justify-end gap-2">
					<Button type="button" variant="outline" size="sm" onclick={() => (editing = false)}>Annuler</Button>
					<Button type="submit" size="sm" disabled={saving || !canSave}>
						{saving ? 'Enregistrement…' : 'Enregistrer'}
					</Button>
				</div>
			</form>
		{:else if loan}
			<dl class="grid grid-cols-2 gap-x-6 gap-y-2 text-sm sm:grid-cols-4">
				<div>
					<dt class="text-muted-foreground">Capital restant dû</dt>
					<dd class="text-lg font-semibold tabular-nums">{formatCentimes(loan.outstanding)}</dd>
				</div>
				<div>
					<dt class="text-muted-foreground">Fin prévue</dt>
					<dd class="text-lg font-semibold tabular-nums">{loan.payoff_date ? formatDate(loan.payoff_date) : '—'}</dd>
				</div>
				<div>
					<dt class="text-muted-foreground">Échéances restantes</dt>
					<dd class="text-lg font-semibold tabular-nums">{loan.payments_remaining}</dd>
				</div>
				<div>
					<dt class="text-muted-foreground">Intérêts restants</dt>
					<dd class="text-lg font-semibold tabular-nums">{formatCentimes(loan.remaining_interest)}</dd>
				</div>
			</dl>
			<p class="text-muted-foreground text-xs">
				{loan.lender ? `${loan.lender} · ` : ''}{formatRate(loan.interest_rate)} · {formatCentimes(loan.monthly_payment)}/mois
				{loan.term_months ? ` · ${loan.term_months} mois` : ''} · depuis le {formatDate(loan.start_date)}
			</p>

			{#if loan.schedule.length > 0}
				<div>
					<Button variant="ghost" size="sm" onclick={() => (showSchedule = !showSchedule)}>
						{showSchedule ? "Masquer le tableau d'amortissement" : "Voir les 12 prochaines échéances"}
					</Button>
					{#if showSchedule}
						<div class="mt-2 overflow-x-auto rounded-xl border">
							<Table.Root>
								<Table.Header>
									<Table.Row>
										<Table.Head>Date</Table.Head>
										<Table.Head class="text-right">Échéance</Table.Head>
										<Table.Head class="text-right">Capital</Table.Head>
										<Table.Head class="text-right">Intérêts</Table.Head>
										<Table.Head class="text-right">Restant dû</Table.Head>
									</Table.Row>
								</Table.Header>
								<Table.Body>
									{#each loan.schedule.slice(0, 12) as row (row.date)}
										<Table.Row>
											<Table.Cell class="tabular-nums whitespace-nowrap">{formatDate(row.date)}</Table.Cell>
											<Table.Cell class="text-right"><Amount cents={row.payment} /></Table.Cell>
											<Table.Cell class="text-right"><Amount cents={row.principal} /></Table.Cell>
											<Table.Cell class="text-right"><Amount cents={row.interest} class="text-muted-foreground" /></Table.Cell>
											<Table.Cell class="text-right"><Amount cents={row.balance_after} /></Table.Cell>
										</Table.Row>
									{/each}
								</Table.Body>
							</Table.Root>
						</div>
					{/if}
				</div>
			{/if}
		{:else if loaded}
			<p class="text-muted-foreground text-sm">
				Aucune condition renseignée : le compte suit simplement le grand livre.
			</p>
		{/if}
	</Card.Content>
</Card.Root>
