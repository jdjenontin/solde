<script lang="ts" module>
	export type SortKey = 'date' | 'description' | 'category' | 'account' | 'amount' | 'status';
</script>

<script lang="ts">
	import Paperclip from '@lucide/svelte/icons/paperclip';
	import Repeat from '@lucide/svelte/icons/repeat';
	import ArrowLeftRight from '@lucide/svelte/icons/arrow-left-right';
	import { Checkbox } from '#lib/components/ui/checkbox/index.js';
	import Amount from '#lib/components/Amount.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { formatCentimes } from '#lib/money.js';
	import { formatDate } from '#lib/date.js';
	import { cn } from '#lib/utils.js';
	import { amountInCategory } from './filters.js';
	import type { components } from '#lib/api/schema.js';

	type TransactionRead = components['schemas']['TransactionRead'];
	type CategoryRead = components['schemas']['CategoryRead'];
	type TagRead = components['schemas']['TagRead'];

	let {
		transactions,
		categories,
		tags,
		payeeNameById,
		accountNameById = null,
		categoryId = null,
		transferCounterpart = null,
		showRunningBalance = false,
		showTags = true,
		sortKey = null,
		sortDir = 'desc',
		onSort = null,
		selectedIds = [],
		onToggleSelect = null,
		onToggleSelectAll = null,
		onCycleStatus,
		onOpen
	}: {
		transactions: TransactionRead[];
		categories: CategoryRead[];
		tags: TagRead[];
		payeeNameById: Map<string, string>;
		/** Show the account column (the global register); an account page omits it. */
		accountNameById?: Map<string, string> | null;
		/** The category the list is filtered to: a split row then shows that category's share. */
		categoryId?: string | null;
		/** For a transfer leg, the account on the other side. */
		transferCounterpart?: ((t: TransactionRead) => string | null) | null;
		showRunningBalance?: boolean;
		showTags?: boolean;
		sortKey?: SortKey | null;
		sortDir?: 'asc' | 'desc';
		onSort?: ((key: SortKey) => void) | null;
		selectedIds?: string[];
		onToggleSelect?: ((id: string) => void) | null;
		onToggleSelectAll?: (() => void) | null;
		onCycleStatus: (transaction: TransactionRead) => void;
		onOpen: (transaction: TransactionRead) => void;
	} = $props();

	const categoryName = $derived(new Map(categories.map((c) => [c.id, c.name])));
	const tagById = $derived(new Map(tags.map((t) => [t.id, t])));
	const selectable = $derived(onToggleSelect !== null && onToggleSelectAll !== null);
	const selectedSet = $derived(new Set(selectedIds));
	// Every row is selectable, reconciled ones included — bulk status is the
	// only way back out of RECONCILED for a hand-reconciled row.
	const allSelected = $derived(transactions.length > 0 && transactions.every((t) => selectedSet.has(t.id)));
	const someSelected = $derived(!allSelected && transactions.some((t) => selectedSet.has(t.id)));
	const shown = (t: TransactionRead) => amountInCategory(t, categoryId);

	function payee(t: TransactionRead): string {
		if (t.payee_id) return payeeNameById.get(t.payee_id) ?? t.description ?? '';
		return t.description ?? t.note ?? (t.type === 'TRANSFER' ? 'Virement' : 'Transaction');
	}
	function sub(t: TransactionRead): string {
		if (t.note && t.note !== payee(t)) return t.note;
		// The bank's wording, when it says something the payee name doesn't.
		const name = t.payee_id ? payeeNameById.get(t.payee_id) : null;
		if (name && t.description && t.description.localeCompare(name, 'fr', { sensitivity: 'base' }) !== 0) return t.description;
		return '';
	}

	const columns: { key: SortKey; label: string; right?: boolean; when?: () => boolean }[] = [
		{ key: 'date', label: 'Date' },
		{ key: 'description', label: 'Bénéficiaire' },
		{ key: 'account', label: 'Compte', when: () => accountNameById !== null },
		{ key: 'category', label: 'Catégorie' },
		{ key: 'amount', label: 'Montant', right: true },
		{ key: 'status', label: 'Statut' }
	];
	const visible = $derived(columns.filter((c) => !c.when || c.when()));
	// Built as a style, not classes: Tailwind only sees class names written out
	// literally, and this template depends on which columns are present.
	const gridStyle = $derived(
		'grid-template-columns: ' +
			[
				selectable ? '20px' : null,
				'60px',
				'minmax(140px,1.6fr)',
				accountNameById ? '124px' : null,
				'minmax(110px,1.2fr)',
				showTags ? '116px' : null,
				'104px',
				showRunningBalance ? '100px' : null,
				'108px'
			]
				.filter(Boolean)
				.join(' ')
	);

	// The scroll threshold follows the columns actually shown, so a narrow
	// account page doesn't hide its last columns behind a needless scroll.
	const minWidth = $derived(
		(selectable ? 32 : 0) + 72 + 152 + (accountNameById ? 136 : 0) + 122 + (showTags ? 128 : 0) + 116 + (showRunningBalance ? 112 : 0) + 108 + 32
	);

	// Mobile groups by day — the way a bank app reads.
	const days = $derived.by(() => {
		const out: { date: string; rows: TransactionRead[]; total: number }[] = [];
		for (const t of transactions) {
			const last = out[out.length - 1];
			if (last && last.date === t.date) {
				last.rows.push(t);
				last.total += shown(t);
			} else out.push({ date: t.date, rows: [t], total: shown(t) });
		}
		return out;
	});
	const dayLabel = (iso: string) => {
		const [y, m, d] = iso.split('-').map(Number);
		const label = new Intl.DateTimeFormat('fr-FR', { weekday: 'long', day: 'numeric', month: 'long' }).format(new Date(y, m - 1, d));
		return label.charAt(0).toUpperCase() + label.slice(1);
	};
</script>

{#snippet category(t: TransactionRead)}
	{#if t.type === 'TRANSFER'}
		{@const other = transferCounterpart?.(t)}
		<span class="text-muted-foreground inline-flex items-center gap-1 text-[13px]"><ArrowLeftRight class="size-3.5" />{other ? `${t.amount < 0 ? 'vers' : 'depuis'} ${other}` : 'Virement'}</span>
	{:else if t.is_split}
		<span class="bg-accent text-subtle-foreground rounded-md px-2 py-0.5 text-xs font-medium">Ventilée ({t.splits.length})</span>
	{:else if t.category_id}
		<span class="truncate text-[13px]">{categoryName.get(t.category_id) ?? '—'}</span>
	{:else}
		<span class="border-warning-border text-warning rounded-md border border-dashed px-2 py-0.5 text-xs font-medium">Sans catégorie</span>
	{/if}
{/snippet}

{#snippet tagChips(t: TransactionRead)}
	{#each t.tag_ids as id (id)}
		{@const tag = tagById.get(id)}
		{#if tag}<span class="inline-flex h-5.5 items-center gap-1 rounded-full border px-2 text-[11px]"><span class="size-1.5 rounded-full" style={`background: ${tag.color ?? 'var(--muted-foreground)'}`}></span>{tag.name}</span>{/if}
	{/each}
{/snippet}

<!-- Desktop -->
<div class="hidden overflow-x-auto md:block">
	<div style={`min-width: ${minWidth}px`}>
		<div class="text-muted-foreground grid items-center gap-3 border-b px-4 py-2.5 text-xs font-medium" style={gridStyle}>
			{#if selectable}
				<Checkbox checked={allSelected} indeterminate={someSelected} onCheckedChange={() => onToggleSelectAll?.()} aria-label="Tout sélectionner" />
			{/if}
			{#each visible as col (col.key)}
				<span class={col.right ? 'text-right' : ''}>
					{#if onSort}
						<button type="button" class="inline-flex items-center gap-1 hover:text-foreground" onclick={() => onSort(col.key)}>
							{col.label}{#if sortKey === col.key}<span aria-hidden="true">{sortDir === 'asc' ? '↑' : '↓'}</span>{/if}
						</button>
					{:else}{col.label}{/if}
				</span>
				{#if col.key === 'category' && showTags}<span>Étiquettes</span>{/if}
				{#if col.key === 'amount' && showRunningBalance}<span class="text-right">Solde après</span>{/if}
			{/each}
		</div>
		{#each transactions as t (t.id)}
			<div class={cn('border-border-soft border-b', selectedSet.has(t.id) ? 'bg-primary-tint' : 'hover:bg-surface-2')}>
				<div class="grid min-h-14 items-center gap-3 px-4 py-1.5" style={gridStyle}>
					{#if selectable}
						<Checkbox checked={selectedSet.has(t.id)} onCheckedChange={() => onToggleSelect?.(t.id)} aria-label={`Sélectionner ${payee(t)}`} />
					{/if}
					<span class="text-muted-foreground text-[13px]">{formatDate(t.date).slice(0, 5)}</span>
					<button type="button" class="min-w-0 text-left" onclick={() => onOpen(t)}>
						<span class="flex items-center gap-1.5 text-sm font-medium">
							<span class="truncate">{payee(t)}</span>
							{#if t.attachment_count}<Paperclip class="text-muted-foreground size-3.5 shrink-0" aria-label={`${t.attachment_count} pièce(s) jointe(s)`} />{/if}
							{#if t.scheduled_id}<Repeat class="text-muted-foreground size-3.5 shrink-0" aria-label="Issue d’une échéance" />{/if}
						</span>
						{#if sub(t)}<span class="text-muted-foreground block truncate text-xs">{sub(t)}</span>{/if}
					</button>
					{#if accountNameById}<span class="text-subtle-foreground truncate text-[13px]">{accountNameById.get(t.account_id) ?? '—'}</span>{/if}
					<span class="min-w-0">{@render category(t)}</span>
					{#if showTags}<span class="flex flex-wrap gap-1">{@render tagChips(t)}</span>{/if}
					<span class="text-right text-sm font-semibold">
						<Amount cents={shown(t)} tone={t.type === 'TRANSFER' ? 'plain' : 'signed'} />
						{#if shown(t) !== t.amount}<span class="text-muted-foreground block text-xs font-normal">sur {formatCentimes(t.amount)}</span>{/if}
					</span>
					{#if showRunningBalance}<span class="text-muted-foreground text-right text-[13px]">{t.running_balance !== null && t.running_balance !== undefined ? formatCentimes(t.running_balance) : '—'}</span>{/if}
					<span>
						<button type="button" aria-label={`Statut : changer`} title="Changer le statut" onclick={() => onCycleStatus(t)}><StatusBadge status={t.status} /></button>
					</span>
				</div>
				{#if t.is_split}
					<div class="bg-surface-2 pr-4 pb-2.5" style={`padding-left: ${selectable ? 112 : 96}px`}>
						{#each t.splits as line, i (i)}
							<div class="border-border flex justify-between gap-4 border-t border-dashed py-1.5 text-[13px]">
								<span class="text-subtle-foreground">└ {categoryName.get(line.category_id) ?? '—'}{#if line.note}<span class="text-muted-foreground"> · {line.note}</span>{/if}</span>
								<span class="w-28 text-right">{formatCentimes(line.amount)}</span>
							</div>
						{/each}
					</div>
				{/if}
			</div>
		{/each}
	</div>
</div>

<!-- Mobile -->
<div class="flex flex-col gap-3 md:hidden">
	{#each days as day (day.date)}
		<section aria-label={dayLabel(day.date)} class="flex flex-col gap-1.5">
			<div class="text-muted-foreground flex justify-between px-1 text-xs font-semibold"><span>{dayLabel(day.date)}</span><span>{formatCentimes(day.total)}</span></div>
			<div class="bg-card overflow-hidden rounded-xl border">
				{#each day.rows as t (t.id)}
					<div class="border-border-soft flex items-center gap-3 border-t px-3.5 py-2 first:border-t-0">
						{#if selectable}<Checkbox checked={selectedSet.has(t.id)} onCheckedChange={() => onToggleSelect?.(t.id)} aria-label={`Sélectionner ${payee(t)}`} />{/if}
						<button type="button" class="min-w-0 flex-1 text-left" onclick={() => onOpen(t)}>
							<span class="block truncate text-[15px] font-medium">{payee(t)}</span>
							<span class="text-muted-foreground block truncate text-xs">
								{t.type === 'TRANSFER' ? 'Virement' : t.is_split ? `Ventilée (${t.splits.length})` : t.category_id ? categoryName.get(t.category_id) : 'Sans catégorie'}{shown(t) !== t.amount ? ` · sur ${formatCentimes(t.amount)}` : ''}{accountNameById ? ` · ${accountNameById.get(t.account_id) ?? ''}` : ''}
							</span>
						</button>
						<button type="button" class="text-right" onclick={() => onCycleStatus(t)} aria-label="Changer le statut">
							<span class="block text-[15px] font-semibold"><Amount cents={shown(t)} tone={t.type === 'TRANSFER' ? 'plain' : 'signed'} /></span>
							<span class="text-muted-foreground block text-[11px]">{t.status === 'PENDING' ? 'En attente' : t.status === 'CLEARED' ? 'Pointé' : 'Rapproché'}</span>
						</button>
					</div>
				{/each}
			</div>
		</section>
	{/each}
</div>
