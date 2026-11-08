<script lang="ts">
	import { onMount } from 'svelte';
	import Search from '@lucide/svelte/icons/search';
	import X from '@lucide/svelte/icons/x';
	import SlidersHorizontal from '@lucide/svelte/icons/sliders-horizontal';
	import * as Select from '#lib/components/ui/select/index.js';
	import SearchSelect from '#lib/components/SearchSelect.svelte';
	import { categoryOptions } from '#lib/features/budget/category-options.js';
	import * as Popover from '#lib/components/ui/popover/index.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import DateRangePicker from '#lib/components/DateRangePicker.svelte';
	import MoneyInput from '#lib/components/MoneyInput.svelte';
	import { formatCentimes, parseAmountToCentimes } from '#lib/money.js';
	import { formatDate } from '#lib/date.js';
	import { cn } from '#lib/utils.js';
	import type { components } from '#lib/api/schema.js';
	import { transactionStatusLabels, transactionStatuses } from './schema';
	import { clean, type TxnFilters } from './filters';

	type AccountRead = components['schemas']['AccountRead'];
	type CategoryRead = components['schemas']['CategoryRead'];
	type TagRead = components['schemas']['TagRead'];
	type PayeeRead = components['schemas']['PayeeRead'];

	let {
		filters,
		accounts,
		categories,
		tags,
		payees,
		hideAccount = false,
		onChange
	}: {
		filters: TxnFilters;
		accounts: AccountRead[];
		categories: CategoryRead[];
		tags: TagRead[];
		payees: PayeeRead[];
		hideAccount?: boolean;
		onChange: (next: TxnFilters) => void;
	} = $props();

	let q = $state('');
	let searchInput: HTMLInputElement | undefined = $state();
	let amountOpen = $state(false);
	// Phones show the search alone; the selects fold behind one button.
	let expanded = $state(false);
	let amountMin = $state('');
	let amountMax = $state('');

	let dFrom = $state('');
	let dTo = $state('');
	$effect(() => {
		q = filters.q ?? '';
		dFrom = filters.date_from ?? '';
		dTo = filters.date_to ?? '';
	});

	function set(patch: Partial<TxnFilters>) {
		onChange(clean({ ...filters, ...patch }));
	}

	onMount(() => {
		// The global "/" shortcut lands here.
		const focus = (e: Event) => {
			e.preventDefault();
			searchInput?.focus();
		};
		window.addEventListener('solde:focus-search', focus);
		return () => window.removeEventListener('solde:focus-search', focus);
	});

	const name = (list: { id: string; name: string }[], id?: string | null) => list.find((x) => x.id === id)?.name;
	const typeLabels: Record<string, string> = { INCOME: 'Revenus', EXPENSE: 'Dépenses', TRANSFER: 'Virements' };

	// Groups are headers, not filters, unless they hold money themselves.
	const parents = $derived(new Set(categories.map((c) => c.parent_id).filter(Boolean)));
	const leafCategories = $derived(categories.filter((c) => !parents.has(c.id)));

	const chips = $derived(
		[
			!hideAccount && filters.account_id && { key: 'account_id', label: `Compte : ${name(accounts, filters.account_id) ?? '…'}` },
			filters.category_id && { key: 'category_id', label: `Catégorie : ${name(categories, filters.category_id) ?? '…'}` },
			filters.payee_id && { key: 'payee_id', label: `Bénéficiaire : ${name(payees, filters.payee_id) ?? '…'}` },
			filters.tag_id && { key: 'tag_id', label: `Étiquette : ${name(tags, filters.tag_id) ?? '…'}` },
			filters.type && { key: 'type', label: typeLabels[filters.type] },
			filters.status && { key: 'status', label: transactionStatusLabels[filters.status] },
			(filters.date_from || filters.date_to) && {
				key: 'date',
				label: `${filters.date_from ? formatDate(filters.date_from) : '…'} → ${filters.date_to ? formatDate(filters.date_to) : '…'}`
			},
			(filters.amount_min != null || filters.amount_max != null) && {
				key: 'amount',
				label: `Montant ${filters.amount_min != null ? `≥ ${formatCentimes(filters.amount_min)}` : ''} ${filters.amount_max != null ? `≤ ${formatCentimes(filters.amount_max)}` : ''}`.trim()
			},
			filters.has_split && { key: 'has_split', label: 'Ventilées' },
			filters.q && { key: 'q', label: `« ${filters.q} »` }
		].filter(Boolean) as { key: string; label: string }[]
	);

	function removeChip(key: string) {
		if (key === 'date') set({ date_from: undefined, date_to: undefined });
		else if (key === 'amount') set({ amount_min: undefined, amount_max: undefined });
		else set({ [key]: undefined } as Partial<TxnFilters>);
	}

	function applyAmount() {
		set({ amount_min: parseAmountToCentimes(amountMin) ?? undefined, amount_max: parseAmountToCentimes(amountMax) ?? undefined });
		amountOpen = false;
	}

	const trigger = (on: boolean) =>
		cn('h-[38px] w-auto gap-1.5 rounded-[10px] text-[13px]', on ? 'border-primary-border bg-primary-tint text-positive font-medium' : '');
</script>

<section aria-label="Filtres" class="bg-card flex flex-col gap-2.5 rounded-2xl border p-3">
	<div class="flex flex-wrap items-center gap-2">
		<form
			class="border-input flex h-[38px] min-w-0 flex-[1_1_240px] sm:min-w-56 items-center gap-2 rounded-[10px] border px-2.5"
			onsubmit={(e) => {
				e.preventDefault();
				set({ q: q.trim() || undefined });
			}}
		>
			<Search class="text-muted-foreground size-4 shrink-0" />
			<label for="txn-q" class="sr-only">Rechercher</label>
			<input
				id="txn-q"
				bind:this={searchInput}
				bind:value={q}
				onblur={() => q.trim() !== (filters.q ?? '') && set({ q: q.trim() || undefined })}
				placeholder="Bénéficiaire, note, libellé ou montant…"
				class="min-w-0 flex-1 border-0 bg-transparent p-0 text-sm outline-none focus:ring-0"
			/>
			<kbd class="text-muted-foreground rounded border px-1.5 font-mono text-[11px] max-sm:hidden">/</kbd>
		</form>
		<Button variant="outline" class={cn(trigger(chips.length > 0), 'sm:hidden')} aria-expanded={expanded} onclick={() => (expanded = !expanded)}>
			<SlidersHorizontal class="size-4" />Filtres{chips.length ? ` · ${chips.length}` : ''}
		</Button>

		<div class={cn('contents', !expanded && 'max-sm:hidden')}>

		{#if !hideAccount}
			<Select.Root type="single" value={filters.account_id ?? ''} onValueChange={(v) => set({ account_id: v || undefined })}>
				<Select.Trigger class={trigger(!!filters.account_id)}>{name(accounts, filters.account_id) ?? 'Compte'}</Select.Trigger>
				<Select.Content class="max-h-72"><Select.Item value="" label="Tous les comptes" />{#each accounts as a (a.id)}<Select.Item value={a.id} label={a.name} />{/each}</Select.Content>
			</Select.Root>
		{/if}
		<SearchSelect value={filters.category_id ?? ''} onValueChange={(v) => set({ category_id: v || undefined })} options={[{ value: '', label: 'Toutes les catégories' }, ...categoryOptions(categories, leafCategories)]} class={trigger(!!filters.category_id)}>
			{#snippet display()}{name(categories, filters.category_id) ?? 'Catégorie'}{/snippet}
		</SearchSelect>
		<Select.Root type="single" value={filters.type ?? ''} onValueChange={(v) => set({ type: (v || undefined) as TxnFilters['type'] })}>
			<Select.Trigger class={trigger(!!filters.type)}>{filters.type ? typeLabels[filters.type] : 'Type'}</Select.Trigger>
			<Select.Content><Select.Item value="" label="Tous les types" /><Select.Item value="EXPENSE" label="Dépenses" /><Select.Item value="INCOME" label="Revenus" /><Select.Item value="TRANSFER" label="Virements" /></Select.Content>
		</Select.Root>
		<Select.Root type="single" value={filters.status ?? ''} onValueChange={(v) => set({ status: (v || undefined) as TxnFilters['status'] })}>
			<Select.Trigger class={trigger(!!filters.status)}>{filters.status ? transactionStatusLabels[filters.status] : 'Statut'}</Select.Trigger>
			<Select.Content><Select.Item value="" label="Tous les statuts" />{#each transactionStatuses as st (st)}<Select.Item value={st} label={transactionStatusLabels[st]} />{/each}</Select.Content>
		</Select.Root>
		{#if tags.length}
			<SearchSelect value={filters.tag_id ?? ''} onValueChange={(v) => set({ tag_id: v || undefined })} options={[{ value: '', label: 'Toutes les étiquettes' }, ...tags.map((t) => ({ value: t.id, label: t.name }))]} class={trigger(!!filters.tag_id)}>
				{#snippet display()}{name(tags, filters.tag_id) ?? 'Étiquette'}{/snippet}
			</SearchSelect>
		{/if}
		<SearchSelect value={filters.payee_id ?? ''} onValueChange={(v) => set({ payee_id: v || undefined })} options={[{ value: '', label: 'Tous les bénéficiaires' }, ...payees.map((p) => ({ value: p.id, label: p.name }))]} class={trigger(!!filters.payee_id)}>
			{#snippet display()}{name(payees, filters.payee_id) ?? 'Bénéficiaire'}{/snippet}
		</SearchSelect>
		<Popover.Root bind:open={amountOpen}>
			<Popover.Trigger>
				{#snippet child({ props })}
					<Button {...props} variant="outline" class={trigger(filters.amount_min != null || filters.amount_max != null)}>Montant</Button>
				{/snippet}
			</Popover.Trigger>
			<Popover.Content class="flex w-72 flex-col gap-3">
				<p class="text-muted-foreground text-xs">En centimes signés comme partout : une dépense est négative (−200 = « plus de 200 € dépensés »).</p>
				<div class="grid grid-cols-2 gap-2">
					<label class="flex flex-col gap-1 text-xs">Minimum<MoneyInput allowNegative bind:value={amountMin} placeholder="-200,00" /></label>
					<label class="flex flex-col gap-1 text-xs">Maximum<MoneyInput allowNegative bind:value={amountMax} placeholder="0,00" /></label>
				</div>
				<Button size="sm" onclick={applyAmount}>Appliquer</Button>
			</Popover.Content>
		</Popover.Root>
		<DateRangePicker bind:from={dFrom} bind:to={dTo} placeholder="Période" onChange={() => set({ date_from: dFrom || undefined, date_to: dTo || undefined })} />
		<label class="text-subtle-foreground flex h-[38px] items-center gap-1.5 text-[13px]"><input type="checkbox" class="border-input size-4 rounded" checked={!!filters.has_split} onchange={(e) => set({ has_split: e.currentTarget.checked || undefined })} />Ventilées</label>
		</div>
	</div>

	{#if chips.length}
		<div class="flex flex-wrap items-center gap-1.5">
			{#each chips as chip (chip.key)}
				<span class="bg-primary-tint text-positive inline-flex h-7 items-center gap-1 rounded-full pr-1 pl-2.5 text-xs font-medium">
					{chip.label}
					<button type="button" class="hover:bg-primary-border grid size-5 place-items-center rounded-full" aria-label={`Retirer le filtre ${chip.label}`} onclick={() => removeChip(chip.key)}><X class="size-3" /></button>
				</span>
			{/each}
			<button type="button" class="text-positive ml-1 text-xs hover:underline" onclick={() => onChange(hideAccount && filters.account_id ? { account_id: filters.account_id } : {})}>Tout effacer</button>
		</div>
	{/if}
</section>
