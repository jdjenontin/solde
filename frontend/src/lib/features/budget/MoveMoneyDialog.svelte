<script lang="ts" module>
	/** The pseudo-envelope "À affecter" as a move source. */
	export const READY_TO_ASSIGN = 'rta';
</script>

<script lang="ts">
	import ArrowRight from '@lucide/svelte/icons/arrow-right';
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import SearchSelect from '#lib/components/SearchSelect.svelte';
	import { categoryOptions } from '#lib/features/budget/category-options.js';
	import MoneyInput from '#lib/components/MoneyInput.svelte';
	import { api, errorMessage } from '#lib/api/client.js';
	import { formatCentimes, parseAmountToCentimes } from '#lib/money.js';
	import { monthLabel } from '#lib/date.js';
	import { cn } from '#lib/utils.js';
	import type { components } from '#lib/api/schema.js';

	type BudgetCategoryRead = components['schemas']['BudgetCategoryRead'];
	type BudgetMonthRead = components['schemas']['BudgetMonthRead'];

	let {
		open = $bindable(false),
		month,
		budget,
		from = $bindable(''),
		to = $bindable(''),
		amount = $bindable(''),
		suggestions = [],
		title = 'Déplacer de l’argent',
		onMoved
	}: {
		open?: boolean;
		month: string;
		budget: BudgetMonthRead | null;
		from?: string;
		to?: string;
		amount?: string;
		/** Extra quick amounts (a goal's monthly need, what's left to finish). */
		suggestions?: { label: string; cents: number }[];
		title?: string;
		onMoved: (budget: BudgetMonthRead) => void;
	} = $props();

	let submitting = $state(false);
	let error = $state<string | null>(null);

	// Only envelopes you can put money in: leaves, and groups with no children.
	const envelopes = $derived.by(() => {
		const cats = budget?.categories ?? [];
		const parents = new Set(cats.map((c) => c.parent_id).filter(Boolean));
		return cats.filter((c) => !parents.has(c.category_id));
	});
	const byId = $derived(new Map(envelopes.map((c) => [c.category_id, c])));
	const envelopeChoices = $derived.by(() => {
		const withId = <T extends { category_id: string }>(c: T) => ({ ...c, id: c.category_id });
		return categoryOptions((budget?.categories ?? []).map(withId), envelopes.map(withId), (c) => formatCentimes(c.available));
	});
	const rta = $derived(budget?.ready_to_assign ?? 0);

	function availableOf(id: string): number | null {
		if (id === READY_TO_ASSIGN) return rta;
		return byId.get(id)?.available ?? null;
	}
	function labelOf(id: string): string {
		if (id === READY_TO_ASSIGN) return 'À affecter';
		return byId.get(id)?.name ?? 'Choisir';
	}

	const cents = $derived(parseAmountToCentimes(amount));
	const fromLeft = $derived(availableOf(from));
	const toLeft = $derived(availableOf(to));
	const deficit = $derived(toLeft !== null && toLeft < 0 ? -toLeft : null);

	function plain(c: number): string {
		return `${Math.floor(c / 100)},${String(c % 100).padStart(2, '0')}`;
	}

	async function submit(event: SubmitEvent) {
		event.preventDefault();
		error = null;
		if (!from || !to) return void (error = 'Choisissez les deux enveloppes.');
		if (from === to) return void (error = 'Choisissez deux enveloppes différentes.');
		if (cents === null || cents <= 0) return void (error = 'Montant invalide.');

		submitting = true;
		// From À affecter there is no source envelope to debit: the move is
		// assigning more to the target, which is exactly what RTA is for.
		const target = byId.get(to);
		const result =
			from === READY_TO_ASSIGN && target
				? await api.PUT('/api/v1/budget/{month}/categories/{category_id}', {
						params: { path: { month, category_id: to } },
						body: { assigned_amount: target.assigned + cents }
					})
				: await api.POST('/api/v1/budget/{month}/move', {
						params: { path: { month } },
						body: { from_category_id: from, to_category_id: to, amount: cents }
					});
		submitting = false;
		if (result.error || !result.data) return void (error = errorMessage(result.error, 'Impossible de déplacer l’argent.'));
		onMoved(result.data);
		open = false;
		from = '';
		to = '';
		amount = '';
	}
</script>

{#snippet picker(label: string, value: string, setValue: (v: string) => void, withRta: boolean)}
	{@const left = availableOf(value)}
	<div class="flex min-w-0 flex-col gap-1.5">
		<Label>{label}</Label>
		<SearchSelect
			{value}
			onValueChange={setValue}
			options={withRta ? [{ value: READY_TO_ASSIGN, label: 'À affecter', hint: formatCentimes(rta) }, ...envelopeChoices] : envelopeChoices}
			class="w-full py-2 text-left data-[size=default]:h-auto"
		>
			{#snippet display()}
				<span class="flex min-w-0 flex-col items-start gap-0.5">
					<span class="truncate text-sm font-semibold">{labelOf(value)}</span>
					{#if left !== null}<span class={cn('text-xs', left < 0 ? 'text-negative' : 'text-muted-foreground')}>Reste {formatCentimes(left)}</span>{/if}
				</span>
			{/snippet}
		</SearchSelect>
	</div>
{/snippet}

<Dialog.Root bind:open>
	<Dialog.Content class="sm:max-w-lg">
		<Dialog.Header>
			<Dialog.Title class="text-xl font-semibold">{title}</Dialog.Title>
			<Dialog.Description>{monthLabel(month)} · seules les enveloppes bougent, pas les comptes.</Dialog.Description>
		</Dialog.Header>
		<form onsubmit={submit} class="flex flex-col gap-4">
			<div class="grid grid-cols-[minmax(0,1fr)_24px_minmax(0,1fr)] items-end gap-2">
				{@render picker('Depuis', from, (v) => (from = v), true)}
				<ArrowRight class="text-muted-foreground mb-5 size-5 justify-self-center" />
				{@render picker('Vers', to, (v) => (to = v), false)}
			</div>

			<div class="flex flex-col gap-2">
				<Label for="move-amount">Montant</Label>
				<MoneyInput id="move-amount" bind:value={amount} placeholder="0,00" class="h-13 text-right text-2xl font-semibold" />
				<div class="flex flex-wrap gap-1.5">
					{#each suggestions.filter((s) => s.cents > 0) as s (s.label)}
						<Button type="button" size="sm" variant="inverse" onclick={() => (amount = plain(s.cents))}>{s.label} · {formatCentimes(s.cents)}</Button>
					{/each}
					{#if deficit !== null}
						<Button type="button" size="sm" variant="inverse" onclick={() => (amount = plain(deficit))}>Couvrir le dépassement · {formatCentimes(deficit)}</Button>
					{/if}
					{#if fromLeft !== null && fromLeft > 0}
						<Button type="button" size="sm" variant="outline" onclick={() => (amount = plain(fromLeft))}>Tout · {formatCentimes(fromLeft)}</Button>
						<Button type="button" size="sm" variant="outline" onclick={() => (amount = plain(Math.floor(fromLeft / 2)))}>La moitié · {formatCentimes(Math.floor(fromLeft / 2))}</Button>
					{/if}
				</div>
			</div>

			{#if from && to && cents !== null && cents > 0}
				<div class="grid grid-cols-2 gap-2.5">
					<div class="bg-muted rounded-xl p-3"><div class="text-muted-foreground text-xs">{labelOf(from)} après</div><div class="mt-0.5 text-[15px]"><span class="text-muted-foreground line-through">{formatCentimes(fromLeft ?? 0)}</span> → <strong>{formatCentimes((fromLeft ?? 0) - cents)}</strong></div></div>
					<div class="bg-muted rounded-xl p-3"><div class="text-muted-foreground text-xs">{labelOf(to)} après</div><div class="mt-0.5 text-[15px]"><span class="text-muted-foreground line-through">{formatCentimes(toLeft ?? 0)}</span> → <strong>{formatCentimes((toLeft ?? 0) + cents)}</strong></div></div>
				</div>
			{/if}

			{#if error}<p role="alert" class="text-destructive text-sm">{error}</p>{/if}

			<Dialog.Footer>
				<Button type="button" variant="outline" onclick={() => (open = false)}>Annuler</Button>
				<Button type="submit" disabled={submitting}>{submitting ? 'Déplacement…' : cents ? `Déplacer ${formatCentimes(cents)}` : 'Déplacer'}</Button>
			</Dialog.Footer>
		</form>
	</Dialog.Content>
</Dialog.Root>
