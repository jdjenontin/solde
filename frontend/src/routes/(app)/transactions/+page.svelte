<script lang="ts">
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import { goto } from '$app/navigation';
	import Plus from '@lucide/svelte/icons/plus';
	import X from '@lucide/svelte/icons/x';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import * as AlertDialog from '#lib/components/ui/alert-dialog/index.js';
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import TransactionFilters from '#lib/features/transactions/TransactionFilters.svelte';
	import TransactionTable, { type SortKey } from '#lib/features/transactions/TransactionTable.svelte';
	import TransactionForm from '#lib/features/transactions/TransactionForm.svelte';
	import TransferForm from '#lib/features/transactions/TransferForm.svelte';
	import BulkStatusBar from '#lib/features/transactions/BulkStatusBar.svelte';
	import { transactionTabs } from '#lib/features/transactions/tabs.js';
	import { amountInCategory, filtersFromUrl, filtersToSearch, sameFilters, clean, type TxnFilters } from '#lib/features/transactions/filters.js';
	import { api, errorCode, errorMessage } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';
	import { nextStatus, type transactionStatuses } from '#lib/features/transactions/schema.js';
	import { formatCentimes } from '#lib/money.js';
	import { shell } from '#lib/state/shell.svelte.js';
	import { cn } from '#lib/utils.js';

	type TransactionRead = components['schemas']['TransactionRead'];
	type TransferRead = components['schemas']['TransferRead'];
	type AccountRead = components['schemas']['AccountRead'];
	type CategoryRead = components['schemas']['CategoryRead'];
	type TagRead = components['schemas']['TagRead'];
	type PayeeRead = components['schemas']['PayeeRead'];
	type SavedSearchRead = components['schemas']['SavedSearchRead'];
	type TransactionStatus = (typeof transactionStatuses)[number];

	let accounts = $state<AccountRead[]>([]);
	let categories = $state<CategoryRead[]>([]);
	let tags = $state<TagRead[]>([]);
	let payees = $state<PayeeRead[]>([]);
	let saved = $state<SavedSearchRead[]>([]);

	let filters = $state<TxnFilters>(filtersFromUrl(page.url.searchParams));
	let transactions = $state<TransactionRead[]>([]);
	let nextCursor = $state<string | null>(null);
	let loading = $state(true);
	let loadingMore = $state(false);
	let error = $state<string | null>(null);

	let formOpen = $state(false);
	let formKey = $state(0);
	let editing = $state<TransactionRead | null>(null);
	let prefill = $state<TransactionRead | null>(null);
	let transferOpen = $state(false);
	let transferKey = $state(0);
	let editingTransfer = $state<TransferRead | null>(null);

	let selectedIds = $state<string[]>([]);
	let bulkPending = $state(false);

	let confirm = $state<{ message: string; action: () => void } | null>(null);
	let saveOpen = $state(false);
	let saveName = $state('');
	let saveError = $state<string | null>(null);

	const accountNameById = $derived(new Map(accounts.map((a) => [a.id, a.name])));
	const payeeNameById = $derived(new Map(payees.map((p) => [p.id, p.name])));
	const categoryNameById = $derived(new Map(categories.map((c) => [c.id, c.name])));

	// Under a category filter a split row counts for its lines in that category.
	const shown = (t: TransactionRead) => amountInCategory(t, filters.category_id);

	let sortKey = $state<SortKey>('date');
	let sortDir = $state<'asc' | 'desc'>('desc');

	// Sorts only the loaded window — the register is paginated by date on the
	// server, so re-sorting is a view over that window, not a re-query.
	const sorted = $derived.by(() => {
		const label = (t: TransactionRead) => (t.payee_id ? (payeeNameById.get(t.payee_id) ?? '') : (t.description ?? ''));
		const cat = (t: TransactionRead) => (t.type === 'TRANSFER' ? 'Virement' : t.category_id ? (categoryNameById.get(t.category_id) ?? '') : '');
		const list = [...transactions];
		list.sort((a, b) => {
			const cmp =
				sortKey === 'date'
					? a.date.localeCompare(b.date)
					: sortKey === 'amount'
						? shown(a) - shown(b)
						: sortKey === 'status'
							? a.status.localeCompare(b.status)
							: sortKey === 'account'
								? (accountNameById.get(a.account_id) ?? '').localeCompare(accountNameById.get(b.account_id) ?? '')
								: sortKey === 'description'
									? label(a).localeCompare(label(b))
									: cat(a).localeCompare(cat(b));
			return sortDir === 'asc' ? cmp : -cmp;
		});
		return list;
	});

	const outflow = $derived(transactions.filter((t) => shown(t) < 0 && t.type !== 'TRANSFER').reduce((s, t) => s + shown(t), 0));
	const inflow = $derived(transactions.filter((t) => shown(t) > 0 && t.type !== 'TRANSFER').reduce((s, t) => s + shown(t), 0));
	const selectedTotal = $derived(transactions.filter((t) => selectedIds.includes(t.id)).reduce((s, t) => s + shown(t), 0));
	const activeSaved = $derived(saved.find((s) => sameFilters(s.filters as TxnFilters, filters)) ?? null);
	const hasFilters = $derived(Object.keys(clean(filters)).length > 0);

	function transferCounterpart(t: TransactionRead): string | null {
		const other = transactions.find((x) => x.transfer_group_id === t.transfer_group_id && x.id !== t.id);
		return other ? (accountNameById.get(other.account_id) ?? null) : null;
	}

	async function loadReference() {
		const [a, c, t, p, s] = await Promise.all([
			api.GET('/api/v1/accounts', { params: { query: {} } }),
			api.GET('/api/v1/categories', { params: { query: { include_archived: false } } }),
			api.GET('/api/v1/tags', { params: { query: {} } }),
			api.GET('/api/v1/payees', { params: { query: {} } }),
			api.GET('/api/v1/saved-searches')
		]);
		accounts = a.data ?? [];
		categories = c.data ?? [];
		tags = t.data ?? [];
		payees = p.data ?? [];
		saved = s.data ?? [];
	}

	async function load(reset = true) {
		if (reset) {
			loading = !transactions.length;
			nextCursor = null;
			// A reset replaces the window the selection was made against.
			selectedIds = [];
		} else loadingMore = true;
		error = null;
		const { data, error: apiError } = await api.GET('/api/v1/transactions', {
			params: { query: { ...filters, cursor: reset ? undefined : (nextCursor ?? undefined), limit: 50 } }
		});
		if (apiError) error = errorMessage(apiError, 'Impossible de charger les transactions.');
		else if (data) {
			transactions = reset ? data.data : [...transactions, ...data.data];
			nextCursor = data.next_cursor ?? null;
		}
		loading = false;
		loadingMore = false;
	}

	function setFilters(next: TxnFilters) {
		filters = clean(next);
		goto(`/transactions${filtersToSearch(filters)}`, { replace: true, shallow: true });
		load(true);
	}

	// A palette jump or a deep link lands on this page with new params while it
	// is already mounted: follow them.
	let lastSearch = page.url.search;
	$effect(() => {
		const search = page.url.search;
		if (search === lastSearch) return;
		lastSearch = search;
		handleActions();
		const next = filtersFromUrl(page.url.searchParams);
		if (!sameFilters(next, filters)) {
			filters = next;
			load(true);
		}
	});

	async function handleActions() {
		const params = page.url.searchParams;
		if (params.has('new')) openCreate();
		else if (params.has('transfer')) openTransfer(null);
		const open = params.get('open');
		if (open) {
			const { data } = await api.GET('/api/v1/transactions/{transaction_id}', { params: { path: { transaction_id: open } } });
			if (data) openEdit(data);
		}
		if (params.has('new') || params.has('transfer') || open) {
			const rest = new URLSearchParams(params.toString());
			['new', 'transfer', 'open'].forEach((k) => rest.delete(k));
			const s = rest.toString();
			lastSearch = s ? `?${s}` : '';
			goto(`/transactions${lastSearch}`, { replace: true, shallow: true });
		}
	}

	onMount(async () => {
		await loadReference();
		await load();
		handleActions();
	});

	function openCreate() {
		editing = null;
		prefill = null;
		formKey++;
		formOpen = true;
	}
	function openTransfer(transfer: TransferRead | null) {
		editingTransfer = transfer;
		transferKey++;
		transferOpen = true;
	}
	async function openEdit(t: TransactionRead) {
		// A leg is edited as its pair, through /transfers.
		if (t.type === 'TRANSFER') {
			const { data, error: apiError } = await api.GET('/api/v1/transfers/{transfer_group_id}', { params: { path: { transfer_group_id: t.transfer_group_id! } } });
			if (apiError || !data) return void (error = errorMessage(apiError, 'Impossible d’ouvrir le virement.'));
			return openTransfer(data);
		}
		editing = t;
		prefill = null;
		formKey++;
		formOpen = true;
	}
	function duplicate(t: TransactionRead) {
		editing = null;
		prefill = t;
		formKey++;
	}

	function saved_() {
		formOpen = false;
		// A save may have created a payee or tag inline — refresh the lookups.
		loadReference();
		load(true);
		shell.refreshAccounts();
	}

	async function cycleStatus(t: TransactionRead) {
		const { error: apiError } = await api.PATCH('/api/v1/transactions/{transaction_id}', {
			params: { path: { transaction_id: t.id } },
			body: { status: nextStatus[t.status] }
		});
		if (apiError) {
			error = errorMessage(apiError, 'Impossible de changer le statut (une ligne verrouillée par un rapprochement ne bouge pas).');
			return;
		}
		transactions = transactions.map((x) => (x.id === t.id ? { ...x, status: nextStatus[t.status] } : x));
	}

	async function bulk(body: Omit<components['schemas']['TransactionBulkUpdate'], 'ids'>, fallback: string) {
		bulkPending = true;
		const { error: apiError } = await api.PATCH('/api/v1/transactions', { body: { ids: selectedIds, ...body } });
		bulkPending = false;
		if (apiError) {
			error = errorMessage(apiError, fallback);
			return;
		}
		await load(true);
		shell.refreshAccounts();
	}

	function bulkDelete() {
		const n = selectedIds.length;
		confirm = {
			message: `Supprimer ${n} transaction${n > 1 ? 's' : ''} ? Les virements et les lignes rapprochées sont refusés : tout ou rien.`,
			action: async () => {
				const { error: apiError } = await api.POST('/api/v1/transactions/bulk-delete', { body: { ids: selectedIds } });
				if (apiError) error = errorMessage(apiError, 'Suppression refusée : retirez les virements et les lignes rapprochées de la sélection.');
				await load(true);
				shell.refreshAccounts();
			}
		};
	}

	function deleteOne(t: TransactionRead) {
		confirm = {
			message: 'Supprimer cette transaction ?',
			action: async () => {
				formOpen = false;
				const { error: apiError } = await api.DELETE('/api/v1/transactions/{transaction_id}', { params: { path: { transaction_id: t.id } } });
				if (apiError) error = errorMessage(apiError, 'Impossible de supprimer la transaction.');
				await load(true);
				shell.refreshAccounts();
			}
		};
	}

	function deleteTransfer(transfer: TransferRead) {
		confirm = {
			message: 'Supprimer ce virement ? Ses deux lignes disparaissent.',
			action: async () => {
				transferOpen = false;
				const { error: apiError } = await api.DELETE('/api/v1/transfers/{transfer_group_id}', { params: { path: { transfer_group_id: transfer.transfer_group_id } } });
				if (apiError) error = errorMessage(apiError, 'Impossible de supprimer le virement.');
				await load(true);
				shell.refreshAccounts();
			}
		};
	}

	async function saveSearch(event: SubmitEvent) {
		event.preventDefault();
		saveError = null;
		const { data, error: apiError } = await api.POST('/api/v1/saved-searches', { body: { name: saveName.trim(), filters: clean(filters), sort_order: saved.length } });
		if (apiError || !data) {
			saveError = errorCode(apiError) === 'CONFLICT' ? 'Une recherche porte déjà ce nom.' : errorMessage(apiError, 'Impossible d’enregistrer.');
			return;
		}
		saved = [...saved, data];
		saveOpen = false;
		saveName = '';
	}

	function removeSaved(s: SavedSearchRead) {
		confirm = {
			message: `Supprimer la recherche « ${s.name} » ? Les transactions ne changent pas.`,
			action: async () => {
				await api.DELETE('/api/v1/saved-searches/{search_id}', { params: { path: { search_id: s.id } } });
				saved = saved.filter((x) => x.id !== s.id);
			}
		};
	}
</script>

<div class="flex flex-col gap-4">
	<PageHeader title="Transactions" tabs={transactionTabs}>
		{#snippet actions()}
			<Button variant="outline" onclick={() => openTransfer(null)}>Nouveau virement</Button>
			<Button onclick={openCreate}>Nouvelle transaction<kbd class="ml-1 rounded bg-white/20 px-1.5 font-mono text-[11px]">N</kbd></Button>
		{/snippet}
	</PageHeader>

	<div role="group" aria-label="Recherches enregistrées" class="flex flex-wrap items-center gap-1.5">
		<button type="button" aria-pressed={!hasFilters} class={cn('h-8 rounded-full px-3 text-[13px]', !hasFilters ? 'bg-foreground text-background font-medium' : 'bg-card text-subtle-foreground border')} onclick={() => setFilters({})}>Tout</button>
		{#each saved as s (s.id)}
			{@const on = activeSaved?.id === s.id}
			<span class={cn('inline-flex h-8 items-center rounded-full text-[13px]', on ? 'bg-foreground text-background font-medium' : 'bg-card text-subtle-foreground border')}>
				<button type="button" aria-pressed={on} class="h-full pr-2 pl-3" onclick={() => setFilters(s.filters as TxnFilters)}>{s.name}</button>
				<button type="button" aria-label={`Supprimer la recherche ${s.name}`} class="grid size-6 place-items-center rounded-full opacity-60 hover:opacity-100" onclick={() => removeSaved(s)}><X class="size-3" /></button>
			</span>
		{/each}
		{#if hasFilters && !activeSaved}
			<button type="button" class="text-positive border-input h-8 rounded-full border border-dashed px-2.5 text-[13px]" onclick={() => (saveOpen = true)}><Plus class="-mt-0.5 inline size-3.5" /> Enregistrer cette recherche</button>
		{/if}
	</div>

	<TransactionFilters {filters} {accounts} {categories} {tags} {payees} onChange={setFilters} />

	<div class="text-subtle-foreground flex flex-wrap justify-between gap-2 px-1 text-[13px]">
		<span>{transactions.length}{nextCursor ? '+' : ''} transaction{transactions.length > 1 ? 's' : ''} · sorties {formatCentimes(outflow)} · entrées {formatCentimes(inflow)}</span>
		<span class="text-muted-foreground">Triées par {sortKey === 'date' ? 'date' : sortKey} {sortDir === 'asc' ? '↑' : '↓'}</span>
	</div>

	{#if error}<p role="alert" class="text-destructive text-sm">{error}</p>{/if}

	{#if selectedIds.length > 0}
		<BulkStatusBar
			count={selectedIds.length}
			total={selectedTotal}
			pending={bulkPending}
			{categories}
			{tags}
			onStatus={(status: TransactionStatus) => bulk({ status }, 'Impossible de mettre à jour les statuts.')}
			onCategory={(category_id) => bulk({ category_id }, 'Catégorie refusée pour au moins une ligne (type différent, virement ou ventilée) : rien n’a changé.')}
			onTag={(id, add) => bulk(add ? { add_tag_ids: [id] } : { remove_tag_ids: [id] }, 'Impossible de modifier les étiquettes.')}
			onDelete={bulkDelete}
			onClear={() => (selectedIds = [])}
		/>
	{/if}

	<section aria-label="Registre" class="bg-card overflow-hidden rounded-2xl border max-md:border-0 max-md:bg-transparent">
		{#if loading}
			<div class="flex flex-col gap-2 p-4" aria-hidden="true">{#each [0, 1, 2, 3, 4] as n (n)}<div class="bg-muted h-10 animate-pulse rounded-lg"></div>{/each}</div>
		{:else if transactions.length === 0}
			<p class="text-muted-foreground py-10 text-center text-sm">{hasFilters ? 'Aucune transaction ne correspond à ces filtres.' : 'Aucune transaction pour l’instant.'}</p>
		{:else}
			<TransactionTable
				transactions={sorted}
				{categories}
				{tags}
				{payeeNameById}
				accountNameById={filters.account_id ? null : accountNameById}
				categoryId={filters.category_id}
				{transferCounterpart}
				{sortKey}
				{sortDir}
				onSort={(key) => {
					if (sortKey === key) sortDir = sortDir === 'asc' ? 'desc' : 'asc';
					else {
						sortKey = key;
						sortDir = 'asc';
					}
				}}
				{selectedIds}
				onToggleSelect={(id) => (selectedIds = selectedIds.includes(id) ? selectedIds.filter((x) => x !== id) : [...selectedIds, id])}
				onToggleSelectAll={() => (selectedIds = selectedIds.length === transactions.length ? [] : transactions.map((t) => t.id))}
				onCycleStatus={cycleStatus}
				onOpen={openEdit}
			/>
			{#if nextCursor}
				<div class="flex justify-center p-3.5"><Button variant="outline" onclick={() => load(false)} disabled={loadingMore}>{loadingMore ? 'Chargement…' : 'Charger plus'}</Button></div>
			{/if}
		{/if}
	</section>
</div>

{#key formKey}
	<TransactionForm
		bind:open={formOpen}
		transaction={editing}
		{prefill}
		defaultAccountId={filters.account_id ?? null}
		{accounts}
		{categories}
		{tags}
		{payeeNameById}
		onSaved={saved_}
		onDelete={deleteOne}
		onDuplicate={duplicate}
	/>
{/key}

{#key transferKey}
	<TransferForm
		bind:open={transferOpen}
		transfer={editingTransfer}
		{accounts}
		onSaved={() => { transferOpen = false; load(true); shell.refreshAccounts(); }}
		onDelete={deleteTransfer}
	/>
{/key}

<Dialog.Root bind:open={saveOpen}>
	<Dialog.Content>
		<Dialog.Header>
			<Dialog.Title>Enregistrer cette recherche</Dialog.Title>
			<Dialog.Description>Elle apparaîtra au-dessus du registre, en un clic.</Dialog.Description>
		</Dialog.Header>
		<form onsubmit={saveSearch} class="flex flex-col gap-3">
			<label class="flex flex-col gap-1.5 text-xs font-medium">Nom<Input bind:value={saveName} required placeholder="Ex. Remboursables ce trimestre" /></label>
			{#if saveError}<p role="alert" class="text-destructive text-sm">{saveError}</p>{/if}
			<Dialog.Footer>
				<Button type="button" variant="outline" onclick={() => (saveOpen = false)}>Annuler</Button>
				<Button type="submit" disabled={!saveName.trim()}>Enregistrer</Button>
			</Dialog.Footer>
		</form>
	</Dialog.Content>
</Dialog.Root>

<AlertDialog.Root open={confirm !== null} onOpenChange={(o) => { if (!o) confirm = null; }}>
	<AlertDialog.Content>
		<AlertDialog.Header>
			<AlertDialog.Title>Confirmer</AlertDialog.Title>
			<AlertDialog.Description>{confirm?.message}</AlertDialog.Description>
		</AlertDialog.Header>
		<AlertDialog.Footer>
			<AlertDialog.Cancel>Annuler</AlertDialog.Cancel>
			<AlertDialog.Action class="bg-destructive text-destructive-foreground" onclick={() => { confirm?.action(); confirm = null; }}>Supprimer</AlertDialog.Action>
		</AlertDialog.Footer>
	</AlertDialog.Content>
</AlertDialog.Root>
