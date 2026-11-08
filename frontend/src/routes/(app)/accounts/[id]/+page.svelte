<script lang="ts">
	import { page } from '$app/state';
	import Search from '@lucide/svelte/icons/search';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as AlertDialog from '#lib/components/ui/alert-dialog/index.js';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import Amount from '#lib/components/Amount.svelte';
	import DateRangePicker from '#lib/components/DateRangePicker.svelte';
	import TransactionTable from '#lib/features/transactions/TransactionTable.svelte';
	import TransactionForm from '#lib/features/transactions/TransactionForm.svelte';
	import TransferForm from '#lib/features/transactions/TransferForm.svelte';
	import BulkStatusBar from '#lib/features/transactions/BulkStatusBar.svelte';
	import AccountForm from '#lib/features/accounts/AccountForm.svelte';
	import ValuationsCard from '#lib/features/accounts/ValuationsCard.svelte';
	import LoanCard from '#lib/features/accounts/LoanCard.svelte';
	import ReconciliationsCard from '#lib/features/accounts/ReconciliationsCard.svelte';
	import AdjustmentDialog from '#lib/features/accounts/AdjustmentDialog.svelte';
	import DebtPayoffCard from '#lib/features/accounts/DebtPayoffCard.svelte';
	import FlowsCard from '#lib/features/accounts/FlowsCard.svelte';
	import { api, errorMessage } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';
	import { accountTypeLabels } from '#lib/features/accounts/schema.js';
	import { nextStatus, type transactionStatuses } from '#lib/features/transactions/schema.js';
	import { formatCentimes } from '#lib/money.js';
	import { formatDate } from '#lib/date.js';
	import { shell } from '#lib/state/shell.svelte.js';

	type AccountRead = components['schemas']['AccountRead'];
	type TransactionRead = components['schemas']['TransactionRead'];
	type TransferRead = components['schemas']['TransferRead'];
	type CategoryRead = components['schemas']['CategoryRead'];
	type TagRead = components['schemas']['TagRead'];
	type PayeeRead = components['schemas']['PayeeRead'];
	type TransactionStatus = (typeof transactionStatuses)[number];

	const accountId = $derived(page.params.id!);

	let account = $state<AccountRead | null>(null);
	let accounts = $state<AccountRead[]>([]);
	let categories = $state<CategoryRead[]>([]);
	let tags = $state<TagRead[]>([]);
	let payees = $state<PayeeRead[]>([]);
	let transactions = $state<TransactionRead[]>([]);
	let nextCursor = $state<string | null>(null);
	let loading = $state(true);
	let loadingMore = $state(false);
	let error = $state<string | null>(null);

	let q = $state('');
	let dateFrom = $state('');
	let dateTo = $state('');

	let formOpen = $state(false);
	let formKey = $state(0);
	let transferOpen = $state(false);
	let transferKey = $state(0);
	let editingTransfer = $state<TransferRead | null>(null);
	let editing = $state<TransactionRead | null>(null);
	let accountFormOpen = $state(false);
	let adjustOpen = $state(false);
	let selectedIds = $state<string[]>([]);
	let bulkPending = $state(false);
	let confirm = $state<{ title: string; message: string; label: string; action: () => void } | null>(null);
	let refreshKey = $state(0);

	const payeeNameById = $derived(new Map(payees.map((p) => [p.id, p.name])));
	const pending = $derived(account ? account.balance - account.cleared_balance : 0);

	async function loadAccount() {
		const { data, error: apiError } = await api.GET('/api/v1/accounts/{account_id}', { params: { path: { account_id: accountId } } });
		if (apiError) error = errorMessage(apiError, 'Impossible de charger le compte.');
		else account = data ?? null;
	}

	async function loadTransactions(reset = true) {
		if (reset) {
			loading = !transactions.length;
			nextCursor = null;
			selectedIds = [];
		} else loadingMore = true;
		const { data, error: apiError } = await api.GET('/api/v1/transactions', {
			params: {
				query: {
					account_id: accountId,
					date_from: dateFrom || undefined,
					date_to: dateTo || undefined,
					q: q.trim() || undefined,
					cursor: reset ? undefined : (nextCursor ?? undefined),
					limit: 50
				}
			}
		});
		if (apiError) error = errorMessage(apiError, 'Impossible de charger les transactions.');
		else if (data) {
			transactions = reset ? data.data : [...transactions, ...data.data];
			nextCursor = data.next_cursor ?? null;
		}
		loading = false;
		loadingMore = false;
	}

	async function refreshAll() {
		await Promise.all([loadAccount(), loadTransactions(true), shell.refreshAccounts()]);
		refreshKey++;
	}

	$effect(() => {
		void accountId;
		transactions = [];
		(async () => {
			const [c, t, p, a] = await Promise.all([
				api.GET('/api/v1/categories', { params: { query: { include_archived: false } } }),
				api.GET('/api/v1/tags', { params: { query: {} } }),
				api.GET('/api/v1/payees', { params: { query: {} } }),
				api.GET('/api/v1/accounts', { params: { query: {} } })
			]);
			categories = c.data ?? [];
			tags = t.data ?? [];
			payees = p.data ?? [];
			accounts = a.data ?? [];
			await Promise.all([loadAccount(), loadTransactions(true)]);
		})();
	});

	async function cycleStatus(t: TransactionRead) {
		const { error: apiError } = await api.PATCH('/api/v1/transactions/{transaction_id}', { params: { path: { transaction_id: t.id } }, body: { status: nextStatus[t.status] } });
		if (apiError) return void (error = errorMessage(apiError, 'Statut refusé : une ligne verrouillée par un rapprochement ne bouge pas.'));
		await refreshAll();
	}

	async function bulk(body: Omit<components['schemas']['TransactionBulkUpdate'], 'ids'>, fallback: string) {
		bulkPending = true;
		const { error: apiError } = await api.PATCH('/api/v1/transactions', { body: { ids: selectedIds, ...body } });
		bulkPending = false;
		if (apiError) error = errorMessage(apiError, fallback);
		await refreshAll();
	}

	function bulkDelete() {
		confirm = {
			title: 'Supprimer la sélection ?',
			message: `${selectedIds.length} transaction(s). Tout ou rien : les virements et les lignes rapprochées sont refusés.`,
			label: 'Supprimer',
			action: async () => {
				const { error: apiError } = await api.POST('/api/v1/transactions/bulk-delete', { body: { ids: selectedIds } });
				if (apiError) error = errorMessage(apiError, 'Suppression refusée.');
				await refreshAll();
			}
		};
	}

	function archive() {
		if (!account) return;
		const a = account;
		confirm = {
			title: a.is_active ? `Archiver ${a.name} ?` : `Réactiver ${a.name} ?`,
			message: a.is_active ? 'Son historique est conservé ; il sort des totaux et des listes actives.' : 'Il revient dans les totaux et les listes.',
			label: a.is_active ? 'Archiver' : 'Réactiver',
			action: async () => {
				await api.PATCH('/api/v1/accounts/{account_id}', { params: { path: { account_id: a.id } }, body: { is_active: !a.is_active } });
				await refreshAll();
			}
		};
	}
</script>

<div class="flex flex-col gap-5">
	{#if account}
		<PageHeader
			title={account.name}
			back={{ href: '/accounts', label: 'Comptes' }}
			description={`${accountTypeLabels[account.type]}${account.account_number ? ` · •••• ${account.account_number.replace(/\s/g, '').slice(-4)}` : ''} · ${account.on_budget ? 'budgété' : 'hors budget'}${account.is_active ? '' : ' · archivé'}`}
		>
			{#snippet actions()}
				<Button variant="outline" onclick={() => (accountFormOpen = true)}>Modifier</Button>
				<Button variant="outline" onclick={() => (adjustOpen = true)}>Ajustement de solde</Button>
				{#if account!.type !== 'LOAN' && account!.type !== 'INVESTMENT'}
					<Button href={`/accounts/${account!.id}/reconcile`}>Rapprocher avec un relevé</Button>
				{/if}
				<Button variant="outline" onclick={archive}>{account!.is_active ? 'Archiver' : 'Réactiver'}</Button>
			{/snippet}
		</PageHeader>

		<section aria-label="Soldes" class="grid gap-3 sm:grid-cols-3">
			<div class="bg-inverse text-inverse-foreground rounded-2xl px-5 py-4.5">
				<div class="text-inverse-muted text-[13px]">Solde</div>
				<div class={`text-3xl font-semibold tracking-tight ${account.balance < 0 && !account.is_liability ? 'text-inverse-negative' : ''}`}>{formatCentimes(account.balance)}</div>
				<div class="text-inverse-muted text-xs">{account.latest_valuation_date ? `valorisé le ${formatDate(account.latest_valuation_date)} + mouvements depuis` : 'tout compris, en attente incluses'}</div>
			</div>
			<div class="bg-card rounded-2xl border px-5 py-4.5">
				<div class="text-muted-foreground text-[13px]">Pointé</div>
				<div class="text-2xl font-semibold"><Amount cents={account.cleared_balance} tone={account.is_liability ? 'plain' : 'balance'} /></div>
				<div class="text-muted-foreground text-xs">{pending ? `sans ${formatCentimes(pending)} en attente` : 'rien en attente'}</div>
			</div>
			<div class="bg-card rounded-2xl border px-5 py-4.5">
				<div class="text-muted-foreground text-[13px]">Rapproché</div>
				<div class="text-2xl font-semibold"><Amount cents={account.reconciled_balance} tone={account.is_liability ? 'plain' : 'balance'} /></div>
				<div class="text-muted-foreground text-xs">{account.last_reconciled_on ? `au relevé du ${formatDate(account.last_reconciled_on)}` : 'jamais rapproché'}</div>
			</div>
		</section>
	{/if}

	{#if error}<p role="alert" class="text-destructive text-sm">{error}</p>{/if}

	<div class="flex flex-wrap items-start gap-5">
		<div class="flex min-w-0 flex-[999_1_600px] flex-col gap-4">
			{#if account?.type === 'LOAN'}
				{#key refreshKey}<LoanCard {account} />{/key}
			{/if}
			{#if selectedIds.length}
				<BulkStatusBar
					count={selectedIds.length}
					total={transactions.filter((t) => selectedIds.includes(t.id)).reduce((s, t) => s + t.amount, 0)}
					pending={bulkPending}
					{categories}
					{tags}
					onStatus={(status: TransactionStatus) => bulk({ status }, 'Impossible de mettre à jour les statuts.')}
					onCategory={(category_id) => bulk({ category_id }, 'Catégorie refusée pour au moins une ligne : rien n’a changé.')}
					onTag={(id, add) => bulk(add ? { add_tag_ids: [id] } : { remove_tag_ids: [id] }, 'Impossible de modifier les étiquettes.')}
					onDelete={bulkDelete}
					onClear={() => (selectedIds = [])}
				/>
			{/if}
			<section aria-label="Registre du compte" class="bg-card overflow-hidden rounded-2xl border max-md:border-0 max-md:bg-transparent">
				<div class="flex flex-wrap items-center gap-2 border-b p-3 max-md:border-0 max-md:px-0">
					<form class="border-input flex h-9 flex-[1_1_200px] items-center gap-2 rounded-[10px] border px-2.5" onsubmit={(e) => { e.preventDefault(); loadTransactions(true); }}>
						<Search class="text-muted-foreground size-4" />
						<label for="acct-q" class="sr-only">Rechercher dans ce compte</label>
						<input id="acct-q" bind:value={q} onblur={() => loadTransactions(true)} placeholder="Rechercher dans ce compte" class="min-w-0 flex-1 border-0 bg-transparent p-0 text-[13px] outline-none focus:ring-0" />
					</form>
					<DateRangePicker bind:from={dateFrom} bind:to={dateTo} placeholder="Toute la période" onChange={() => loadTransactions(true)} />
				</div>
				{#if loading}
					<div class="flex flex-col gap-2 p-4" aria-hidden="true">{#each [0, 1, 2, 3] as n (n)}<div class="bg-muted h-10 animate-pulse rounded-lg"></div>{/each}</div>
				{:else if transactions.length === 0}
					<p class="text-muted-foreground py-10 text-center text-sm">Aucune transaction sur ce compte.</p>
				{:else}
					<TransactionTable
						{transactions}
						{categories}
						{tags}
						{payeeNameById}
						showRunningBalance={!q && !dateFrom && !dateTo}
						showTags={false}
						{selectedIds}
						onToggleSelect={(id) => (selectedIds = selectedIds.includes(id) ? selectedIds.filter((x) => x !== id) : [...selectedIds, id])}
						onToggleSelectAll={() => (selectedIds = selectedIds.length === transactions.length ? [] : transactions.map((t) => t.id))}
						onCycleStatus={cycleStatus}
						onOpen={async (t) => {
							// A leg is edited as its pair, through /transfers.
							if (t.type === 'TRANSFER') {
								const { data } = await api.GET('/api/v1/transfers/{transfer_group_id}', { params: { path: { transfer_group_id: t.transfer_group_id! } } });
								if (!data) return;
								editingTransfer = data;
								transferKey++;
								transferOpen = true;
								return;
							}
							editing = t;
							formKey++;
							formOpen = true;
						}}
					/>
					{#if nextCursor}<div class="flex justify-center p-3.5"><Button variant="outline" disabled={loadingMore} onclick={() => loadTransactions(false)}>{loadingMore ? 'Chargement…' : 'Charger plus'}</Button></div>{/if}
				{/if}
			</section>
		</div>

		{#if account}
			<aside class="flex min-w-0 flex-[1_1_320px] flex-col gap-4">
				{#if account.type === 'LOAN'}<DebtPayoffCard />{/if}
				{#if !account.on_budget}
					{#key refreshKey}<ValuationsCard {account} onChanged={refreshAll} />{/key}
					{#if account.type === 'INVESTMENT'}{#key refreshKey}<FlowsCard accountId={account.id} />{/key}{/if}
				{/if}
				{#if account.type !== 'LOAN' && account.type !== 'INVESTMENT'}
					{#key refreshKey}<ReconciliationsCard accountId={account.id} onChanged={refreshAll} />{/key}
				{/if}
				<section aria-label="Informations" class="bg-card rounded-2xl border p-4.5">
					<h2 class="mb-2.5 text-[15px] font-semibold">Informations</h2>
					<dl class="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3.5 gap-y-2 text-[13px]">
						<dt class="text-muted-foreground">Type</dt><dd>{accountTypeLabels[account.type]}</dd>
						<dt class="text-muted-foreground">Ouvert le</dt><dd>{formatDate(account.opening_date)}</dd>
						<dt class="text-muted-foreground">Solde d’ouverture</dt><dd>{formatCentimes(account.opening_balance)}</dd>
						<dt class="text-muted-foreground">Budget</dt><dd>{account.on_budget ? 'Inclus dans les enveloppes' : 'Hors budget'}</dd>
						<dt class="text-muted-foreground">Dernier import</dt><dd>{account.last_imported_at ? formatDate(account.last_imported_at) : '—'}</dd>
						{#if account.description}<dt class="text-muted-foreground">Note</dt><dd>{account.description}</dd>{/if}
					</dl>
				</section>
			</aside>
		{/if}
	</div>
</div>

{#if account}
	{#key formKey}
		<TransactionForm
			bind:open={formOpen}
			transaction={editing}
			defaultAccountId={account.id}
			accounts={accounts.length ? accounts : [account]}
			{categories}
			{tags}
			{payeeNameById}
			onSaved={() => { formOpen = false; refreshAll(); }}
			onDelete={(t) => {
				confirm = {
					title: 'Supprimer cette transaction ?',
					message: `${payeeNameById.get(t.payee_id ?? '') ?? t.description ?? ''} · ${formatCentimes(t.amount)}`,
					label: 'Supprimer',
					action: async () => {
						formOpen = false;
						await api.DELETE('/api/v1/transactions/{transaction_id}', { params: { path: { transaction_id: t.id } } });
						await refreshAll();
					}
				};
			}}
		/>
	{/key}
	{#key transferKey}
		<TransferForm
			bind:open={transferOpen}
			transfer={editingTransfer}
			accounts={accounts.length ? accounts : [account]}
			onSaved={() => { transferOpen = false; refreshAll(); }}
			onDelete={(transfer) => {
				confirm = {
					title: 'Supprimer ce virement ?',
					message: `${formatCentimes(transfer.amount)} · ses deux lignes disparaissent.`,
					label: 'Supprimer',
					action: async () => {
						transferOpen = false;
						await api.DELETE('/api/v1/transfers/{transfer_group_id}', { params: { path: { transfer_group_id: transfer.transfer_group_id } } });
						await refreshAll();
					}
				};
			}}
		/>
	{/key}
	<AccountForm bind:open={accountFormOpen} {account} onSaved={() => { accountFormOpen = false; refreshAll(); }} />
	<AdjustmentDialog bind:open={adjustOpen} {account} onSaved={refreshAll} />
{/if}

<AlertDialog.Root open={confirm !== null} onOpenChange={(o) => { if (!o) confirm = null; }}>
	<AlertDialog.Content>
		<AlertDialog.Header>
			<AlertDialog.Title>{confirm?.title}</AlertDialog.Title>
			<AlertDialog.Description>{confirm?.message}</AlertDialog.Description>
		</AlertDialog.Header>
		<AlertDialog.Footer>
			<AlertDialog.Cancel>Annuler</AlertDialog.Cancel>
			<AlertDialog.Action onclick={() => { confirm?.action(); confirm = null; }}>{confirm?.label}</AlertDialog.Action>
		</AlertDialog.Footer>
	</AlertDialog.Content>
</AlertDialog.Root>
