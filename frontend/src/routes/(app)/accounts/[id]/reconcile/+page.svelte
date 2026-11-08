<script lang="ts">
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Checkbox } from '#lib/components/ui/checkbox/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import * as AlertDialog from '#lib/components/ui/alert-dialog/index.js';
	import Amount from '#lib/components/Amount.svelte';
	import DatePicker from '#lib/components/DatePicker.svelte';
	import MoneyInput from '#lib/components/MoneyInput.svelte';
	import { api, errorMessage } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';
	import { formatCentimes, parseAmountToCentimes } from '#lib/money.js';
	import { formatDate, todayIso } from '#lib/date.js';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import { cn } from '#lib/utils.js';
	import { transactionStatusLabels } from '#lib/features/transactions/schema.js';
	import CircleCheck from '@lucide/svelte/icons/circle-check';

	type AccountRead = components['schemas']['AccountRead'];
	type PayeeRead = components['schemas']['PayeeRead'];
	type ReconcilePreview = components['schemas']['ReconcilePreview'];
	type ReconciliationRead = components['schemas']['ReconciliationRead'];

	// TXN-4b — the monthly close. The server does the arithmetic on preview
	// and re-verifies it on submit; this page only holds the ticks and shows
	// the live difference. Nothing is written until it is exactly zero.

	const accountId = $derived(page.params.id!);

	let account = $state<AccountRead | null>(null);
	let payees = $state<PayeeRead[]>([]);
	let history = $state<ReconciliationRead[]>([]);
	let error = $state<string | null>(null);

	let statementDate = $state(todayIso());
	let statementBalanceText = $state('');
	let preview = $state<ReconcilePreview | null>(null);
	let previewing = $state(false);
	let ticked = $state<Set<string>>(new Set());
	let closing = $state(false);
	let adjusting = $state(false);
	let undoing = $state<string | null>(null);
	let confirmUndo = $state<ReconciliationRead | null>(null);
	let closed = $state<ReconciliationRead | null>(null);

	const payeeNameById = $derived(new Map(payees.map((p) => [p.id, p.name])));
	const statementBalance = $derived(parseAmountToCentimes(statementBalanceText));
	const tickedTotal = $derived(
		preview ? preview.candidates.reduce((sum, c) => sum + (ticked.has(c.id) ? c.amount : 0), 0) : 0
	);
	const difference = $derived(
		preview && statementBalance !== null
			? statementBalance - preview.reconciled_balance - tickedTotal
			: null
	);
	const balanced = $derived(difference === 0);
	const dateTooEarly = $derived(
		preview?.latest_statement_date != null && statementDate <= preview.latest_statement_date
	);

	async function loadAccount() {
		const [accountRes, payeesRes, historyRes] = await Promise.all([
			api.GET('/api/v1/accounts/{account_id}', { params: { path: { account_id: accountId } } }),
			api.GET('/api/v1/payees', { params: { query: {} } }),
			api.GET('/api/v1/accounts/{account_id}/reconciliations', {
				params: { path: { account_id: accountId } }
			})
		]);
		if (accountRes.error) {
			error = errorMessage(accountRes.error, 'Impossible de charger le compte.');
			return;
		}
		account = accountRes.data ?? null;
		payees = payeesRes.data ?? [];
		history = historyRes.data ?? [];
	}

	async function loadPreview() {
		if (statementBalance === null) {
			error = 'Indiquez le solde de fin de relevé.';
			return;
		}
		previewing = true;
		error = null;
		closed = null;
		const { data, error: apiError } = await api.GET('/api/v1/accounts/{account_id}/reconcile', {
			params: {
				path: { account_id: accountId },
				query: { statement_date: statementDate, statement_balance: statementBalance }
			}
		});
		if (apiError || !data) {
			error = errorMessage(apiError, "Impossible de préparer le rapprochement.");
		} else {
			preview = data;
			ticked = new Set(data.candidates.filter((c) => c.suggested).map((c) => c.id));
		}
		previewing = false;
	}

	function toggle(id: string) {
		const next = new Set(ticked);
		if (next.has(id)) next.delete(id);
		else next.add(id);
		ticked = next;
	}

	function toggleAll() {
		if (!preview) return;
		ticked =
			ticked.size === preview.candidates.length
				? new Set()
				: new Set(preview.candidates.map((c) => c.id));
	}

	async function close() {
		if (!preview || statementBalance === null || !balanced) return;
		closing = true;
		error = null;
		const { data, error: apiError } = await api.POST(
			'/api/v1/accounts/{account_id}/reconciliations',
			{
				params: { path: { account_id: accountId } },
				body: {
					statement_date: statementDate,
					statement_balance: statementBalance,
					transaction_ids: [...ticked]
				}
			}
		);
		if (apiError || !data) {
			error = errorMessage(apiError, 'La clôture a été refusée.');
		} else {
			closed = data;
			preview = null;
			ticked = new Set();
			await loadAccount();
		}
		closing = false;
	}

	/** "The ledger should have seen it": post the difference as an adjustment
	 * dated on the statement, then re-run the preview — it now balances with
	 * the adjustment ticked. */
	async function createAdjustment() {
		if (difference === null || difference === 0) return;
		adjusting = true;
		error = null;
		const { error: apiError } = await api.POST('/api/v1/accounts/{account_id}/adjustments', {
			params: { path: { account_id: accountId } },
			body: {
				date: statementDate,
				amount: difference,
				note: `Rapprochement du ${formatDate(statementDate)}`
			}
		});
		if (apiError) {
			error = errorMessage(apiError, "Impossible de créer l'ajustement.");
		} else {
			await loadPreview();
		}
		adjusting = false;
	}

	async function undo(reconciliation: ReconciliationRead) {
		undoing = reconciliation.id;
		error = null;
		const { error: apiError } = await api.DELETE(
			'/api/v1/accounts/{account_id}/reconciliations/{reconciliation_id}',
			{ params: { path: { account_id: accountId, reconciliation_id: reconciliation.id } } }
		);
		if (apiError) {
			error = errorMessage(apiError, "Impossible d'annuler cette clôture.");
		} else {
			closed = null;
			preview = null;
			await loadAccount();
		}
		undoing = null;
	}

	onMount(loadAccount);
</script>

<div class="flex flex-col gap-5">
	<PageHeader
		title={`Rapprocher ${account?.name ?? ''} avec un relevé`}
		back={{ href: `/accounts/${accountId}`, label: account?.name ?? 'Compte' }}
		description="Cochez ce qui figure sur le relevé. Quand l’écart tombe à zéro, la période est verrouillée. Le solde ne bouge pas : seuls les statuts changent."
	/>

	{#if error}<p role="alert" class="text-destructive text-sm">{error}</p>{/if}

	{#if closed}
		<div role="status" class="bg-positive-bg text-positive flex flex-wrap items-center justify-between gap-3 rounded-xl px-4 py-3 text-sm">
			<span class="flex items-center gap-2"><CircleCheck class="size-4" />Relevé du <strong>{formatDate(closed.statement_date)}</strong> clôturé : {closed.transaction_count} opération{closed.transaction_count > 1 ? 's' : ''} rapprochée{closed.transaction_count > 1 ? 's' : ''} à {formatCentimes(closed.statement_balance)}.</span>
			<Button variant="outline" size="sm" onclick={() => (confirmUndo = closed)}>Annuler cette clôture</Button>
		</div>
	{/if}

	<form
		class="bg-card flex flex-wrap items-end gap-4 rounded-2xl border p-4.5"
		onsubmit={(event) => {
			event.preventDefault();
			loadPreview();
		}}
	>
		<div class="flex flex-[1_1_180px] flex-col gap-1.5"><Label for="statement-date">Date du relevé</Label><DatePicker id="statement-date" bind:value={statementDate} /></div>
		<div class="flex flex-[1_1_180px] flex-col gap-1.5"><Label for="statement-balance">Solde final du relevé</Label><MoneyInput id="statement-balance" class="text-right" bind:value={statementBalanceText} allowNegative placeholder="0,00" /></div>
		<Button type="submit" disabled={previewing || statementBalance === null}>{previewing ? 'Calcul…' : preview ? 'Recalculer' : 'Préparer'}</Button>
		<p class="text-muted-foreground flex-[2_1_260px] pb-2.5 text-[13px]">
			{#if history[0]}Dernier rapprochement : <strong class="text-foreground">{formatDate(history[0].statement_date)}</strong>, {formatCentimes(history[0].statement_balance)}. La date doit être postérieure.{:else}Premier rapprochement de ce compte.{/if}
		</p>
	</form>

	{#if preview}
		<section aria-label="Écart" class="bg-card flex flex-wrap items-center gap-x-4.5 gap-y-3 rounded-2xl border px-6 py-5 text-sm">
			<div><div class="text-muted-foreground text-xs">Déjà rapproché</div><div class="text-xl font-semibold">{formatCentimes(preview.reconciled_balance)}</div></div>
			<span class="text-muted-foreground text-xl" aria-hidden="true">+</span>
			<div><div class="text-muted-foreground text-xs">Cochées ({ticked.size})</div><div class="text-xl font-semibold">{formatCentimes(tickedTotal)}</div></div>
			<span class="text-muted-foreground text-xl" aria-hidden="true">=</span>
			<div><div class="text-muted-foreground text-xs">Calculé</div><div class="text-xl font-semibold">{formatCentimes(preview.reconciled_balance + tickedTotal)}</div></div>
			<span class="text-muted-foreground">vs relevé {formatCentimes(statementBalance ?? 0)}</span>
			<div class={cn('ml-auto rounded-xl border px-4 py-2.5', balanced ? 'bg-positive-bg border-primary-border' : 'bg-warning-bg border-warning-border')}>
				<div class={cn('text-xs', balanced ? 'text-positive' : 'text-warning-foreground')}>Écart</div>
				<div class={cn('text-[26px] font-semibold', balanced ? 'text-positive' : 'text-negative')}>{formatCentimes(difference ?? 0)}</div>
			</div>
		</section>

		{#if dateTooEarly}<p role="alert" class="text-destructive text-sm">La date du relevé doit être postérieure à la dernière clôture ({formatDate(preview.latest_statement_date!)}).</p>{/if}

		<div class="flex flex-wrap items-start gap-5">
			<section aria-label="Opérations candidates" class="bg-card min-w-0 flex-[999_1_560px] overflow-hidden rounded-2xl border">
				<div class="flex items-center justify-between gap-2 border-b px-4 py-3">
					<label class="flex items-center gap-2.5 text-[15px] font-semibold">
						<Checkbox checked={preview.candidates.length > 0 && ticked.size === preview.candidates.length} indeterminate={ticked.size > 0 && ticked.size < preview.candidates.length} onCheckedChange={toggleAll} aria-label="Tout cocher" />
						Non rapprochées jusqu’au {formatDate(preview.statement_date)}
					</label>
					<span class="text-muted-foreground text-xs">Les lignes pointées sont pré-cochées</span>
				</div>
				{#each preview.candidates as c (c.id)}
					<label class={cn('border-border-soft flex min-h-13 cursor-pointer items-center gap-3.5 border-b px-4 py-1 last:border-b-0', ticked.has(c.id) ? 'bg-card' : 'bg-surface-2')}>
						<Checkbox checked={ticked.has(c.id)} onCheckedChange={() => toggle(c.id)} aria-label={`Cocher ${c.description ?? ''}`} />
						<span class="text-muted-foreground w-20 text-[13px]">{formatDate(c.date)}</span>
						<span class="min-w-0 flex-1 truncate text-sm">{(c.payee_id && payeeNameById.get(c.payee_id)) || c.description || (c.type === 'TRANSFER' ? 'Virement' : '—')}</span>
						<span class={cn('rounded-full px-2 py-0.5 text-xs', c.status === 'PENDING' ? 'border border-dashed border-muted-foreground/60' : 'border-input border')}>{transactionStatusLabels[c.status]}</span>
						<span class="w-28 text-right text-sm font-semibold"><Amount cents={c.amount} tone={c.type === 'TRANSFER' ? 'plain' : 'signed'} /></span>
					</label>
				{:else}
					<p class="text-muted-foreground py-8 text-center text-sm">Aucune opération non rapprochée jusqu’à cette date.</p>
				{/each}
			</section>

			<aside aria-label="Clôturer" class="bg-card flex min-w-0 flex-[1_1_300px] flex-col gap-3.5 rounded-2xl border p-5">
				{#if balanced}
					<h2 class="text-base font-semibold">Tout correspond</h2>
					<p class="text-subtle-foreground text-[13px]">{ticked.size} opération{ticked.size > 1 ? 's' : ''} passeront en « Rapprochée » et seront verrouillées jusqu’à une éventuelle annulation.</p>
				{:else if difference !== null}
					<h2 class="text-base font-semibold">Il {difference > 0 ? 'manque' : 'y a'} {formatCentimes(Math.abs(difference))}{difference < 0 ? ' de trop' : ''}</h2>
					<p class="text-subtle-foreground text-[13px]">Une ligne oubliée ? Importez d’abord le relevé ou cochez ce qui manque. Sinon, créez un ajustement daté du relevé.</p>
					<Button variant="outline" disabled={adjusting || dateTooEarly} onclick={createAdjustment}>{adjusting ? 'Création…' : `Créer un ajustement de ${formatCentimes(difference)}`}</Button>
					<p class="text-muted-foreground text-xs">Un ajustement est une transaction visible, catégorie système « Ajustement de solde ».</p>
				{/if}
				<Button disabled={!balanced || closing || dateTooEarly} onclick={close}>{closing ? 'Clôture…' : balanced ? `Clôturer au ${formatDate(statementDate)}` : 'Clôturer (écart ≠ 0)'}</Button>
			</aside>
		</div>
	{/if}
</div>

<AlertDialog.Root
	open={confirmUndo !== null}
	onOpenChange={(open) => {
		if (!open) confirmUndo = null;
	}}
>
	<AlertDialog.Content>
		<AlertDialog.Header>
			<AlertDialog.Title>Annuler la clôture ?</AlertDialog.Title>
			<AlertDialog.Description>
				Les {confirmUndo?.transaction_count ?? 0} opérations du relevé du
				{confirmUndo ? formatDate(confirmUndo.statement_date) : ''} repasseront en « Pointé ».
				Les soldes ne changent pas.
			</AlertDialog.Description>
		</AlertDialog.Header>
		<AlertDialog.Footer>
			<AlertDialog.Cancel>Retour</AlertDialog.Cancel>
			<AlertDialog.Action
				variant="destructive"
				onclick={() => {
					const target = confirmUndo;
					confirmUndo = null;
					if (target) undo(target);
				}}
			>
				Annuler la clôture
			</AlertDialog.Action>
		</AlertDialog.Footer>
	</AlertDialog.Content>
</AlertDialog.Root>
