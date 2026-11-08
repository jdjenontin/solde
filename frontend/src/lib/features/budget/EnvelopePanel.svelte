<script lang="ts">
	import X from '@lucide/svelte/icons/x';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Switch } from '#lib/components/ui/switch/index.js';
	import { api, errorMessage } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';
	import { formatCentimes } from '#lib/money.js';
	import { formatDate, monthDateRange, monthShortLabel } from '#lib/date.js';
	import { amountInCategory } from '#lib/features/transactions/filters.js';

	type BudgetCategoryRead = components['schemas']['BudgetCategoryRead'];
	type EnvelopeHistoryRead = components['schemas']['EnvelopeHistoryRead'];
	type TransactionRead = components['schemas']['TransactionRead'];

	let {
		month,
		envelope,
		groupName,
		daysLeft,
		payeeName,
		onClose,
		onMove,
		onAssign,
		onChanged
	}: {
		month: string;
		envelope: BudgetCategoryRead;
		groupName: string | null;
		/** Days left in the month including today, or null when it isn't the current month. */
		daysLeft: number | null;
		payeeName: Map<string, string>;
		onClose: () => void;
		onMove: (toId: string) => void;
		onAssign: (cents: number) => void;
		/** Something outside the month view changed (the rollover switch). */
		onChanged: () => void;
	} = $props();

	let history = $state<EnvelopeHistoryRead | null>(null);
	let recent = $state<TransactionRead[]>([]);
	let total = $state(0);
	let error = $state<string | null>(null);
	let rollover = $state(false);

	$effect(() => {
		rollover = envelope.rollover_enabled;
	});

	$effect(() => {
		const id = envelope.category_id;
		const { from, to } = monthDateRange(month);
		Promise.all([
			api.GET('/api/v1/budget/{month}/categories/{category_id}/history', { params: { path: { month, category_id: id }, query: { months: 6 } } }),
			api.GET('/api/v1/transactions', { params: { query: { category_id: id, date_from: from, date_to: to, limit: 4 } } })
		]).then(([h, t]) => {
			if (envelope.category_id !== id) return;
			history = h.data ?? null;
			recent = t.data?.data ?? [];
			total = t.data?.data.length ?? 0;
		});
	});

	async function toggleRollover(value: boolean) {
		const { error: apiError } = await api.PATCH('/api/v1/categories/{category_id}', {
			params: { path: { category_id: envelope.category_id } },
			body: { rollover_enabled: value }
		});
		if (apiError) {
			error = errorMessage(apiError, 'Impossible de modifier le report.');
			rollover = !value;
			return;
		}
		onChanged();
	}

	const spent = $derived(-envelope.activity);
	const perDay = $derived(daysLeft && envelope.available > 0 ? Math.floor(envelope.available / daysLeft) : null);

	// Past months as they closed, plus this month so far, against what was
	// assigned. One series, so no legend box — the dashed rule is labelled.
	const bars = $derived.by(() => {
		const past = (history?.history ?? []).map((m) => ({ month: m.month, spent: Math.max(0, -m.activity), assigned: m.assigned, current: false }));
		return [...past, { month, spent: Math.max(0, spent), assigned: envelope.assigned, current: true }];
	});
	const chart = $derived.by(() => {
		const max = Math.max(1, ...bars.map((b) => Math.max(b.spent, b.assigned)));
		const w = 300;
		const base = 120;
		const step = (w - 8) / bars.length;
		const barW = Math.min(30, step - 14);
		return {
			base,
			assignedY: base - (envelope.assigned / max) * 108,
			items: bars.map((b, i) => {
				const h = (b.spent / max) * 108;
				const x = 8 + i * step + (step - barW) / 2;
				const r = Math.min(4, h);
				return {
					...b,
					x,
					cx: x + barW / 2,
					top: base - h,
					d: h <= 0 ? '' : `M${x} ${base}V${base - h + r}Q${x} ${base - h} ${x + r} ${base - h}H${x + barW - r}Q${x + barW} ${base - h} ${x + barW} ${base - h + r}V${base}Z`
				};
			})
		};
	});
	const ariaChart = $derived(
		`Dépenses de ${envelope.name} : ${bars.map((b) => `${monthShortLabel(b.month)} ${formatCentimes(b.spent)}`).join(', ')}.`
	);
</script>

<aside aria-label={`Détail de ${envelope.name}`} class="bg-card flex min-w-0 flex-col gap-5 rounded-2xl border p-5">
	<div class="flex items-start justify-between gap-3">
		<div>
			{#if groupName}<div class="text-muted-foreground text-xs">{groupName}</div>{/if}
			<h2 class="text-xl font-semibold tracking-tight">{envelope.name}</h2>
		</div>
		<Button variant="secondary" size="icon-sm" aria-label="Fermer le détail" onclick={onClose}><X class="size-4" /></Button>
	</div>

	<div>
		<div class={`text-4xl leading-none font-semibold tracking-tight ${envelope.available < 0 ? 'text-negative' : ''}`}>{formatCentimes(envelope.available)}</div>
		<p class="text-subtle-foreground mt-2 text-sm">
			{#if envelope.available < 0}
				Dépassée de {formatCentimes(-envelope.available)} — à couvrir.
			{:else if perDay !== null}
				pour {daysLeft} {daysLeft === 1 ? 'jour' : 'jours'} — environ <strong>{formatCentimes(perDay)} par jour</strong>
			{:else}
				restant ce mois-ci
			{/if}
		</p>
	</div>

	<div class="grid grid-cols-3 gap-2">
		<div class="bg-muted rounded-xl p-2.5"><div class="text-muted-foreground text-xs">Affecté</div><div class="mt-0.5 text-[15px] font-semibold">{formatCentimes(envelope.assigned)}</div></div>
		<div class="bg-muted rounded-xl p-2.5"><div class="text-muted-foreground text-xs">Dépensé</div><div class="mt-0.5 text-[15px] font-semibold">{formatCentimes(Math.max(0, spent))}</div></div>
		<div class="bg-muted rounded-xl p-2.5"><div class="text-muted-foreground text-xs">Moy. {history?.history.length ?? 0} mois</div><div class="mt-0.5 text-[15px] font-semibold">{formatCentimes(Math.abs(history?.average_activity ?? 0))}</div></div>
	</div>

	<figure class="m-0">
		<figcaption class="mb-2 flex items-center justify-between text-[13px] font-semibold">
			<span>Dépenses, {bars.length} derniers mois</span>
			<span class="text-muted-foreground inline-flex items-center gap-1.5 text-xs font-normal"><svg width="18" height="4" aria-hidden="true"><line x1="0" y1="2" x2="18" y2="2" class="stroke-foreground" stroke-width="1.5" stroke-dasharray="3 3"></line></svg>affecté ce mois</span>
		</figcaption>
		<svg viewBox="0 0 300 140" width="100%" role="img" aria-label={ariaChart}>
			<line x1="0" y1={chart.base} x2="300" y2={chart.base} class="stroke-border"></line>
			{#each chart.items as b (b.month)}
				<g>
					<title>{monthShortLabel(b.month)} : {formatCentimes(b.spent)}{b.current ? ' (en cours)' : ''}</title>
					{#if b.d}<path d={b.d} class={b.current ? 'fill-primary' : 'fill-neutral-bar'}></path>{/if}
					<text x={b.cx} y="136" text-anchor="middle" font-size="10" class={b.current ? 'fill-foreground font-semibold' : 'fill-muted-foreground'}>{monthShortLabel(b.month)}</text>
				</g>
			{/each}
			{#if envelope.assigned > 0}
				<line x1="4" y1={chart.assignedY} x2="296" y2={chart.assignedY} class="stroke-foreground" stroke-width="1.5" stroke-dasharray="4 4"></line>
			{/if}
		</svg>
	</figure>

	{#if history && history.suggested_assigned > 0 && history.suggested_assigned !== envelope.assigned}
		<div class="bg-muted flex items-center justify-between gap-3 rounded-xl p-3 text-[13px]">
			<span class="text-subtle-foreground">Montant suggéré d’après vos mois passés : <strong class="text-foreground">{formatCentimes(history.suggested_assigned)}</strong></span>
			<Button size="sm" variant="outline" onclick={() => onAssign(history!.suggested_assigned)}>Utiliser</Button>
		</div>
	{/if}

	<div>
		<div class="mb-1.5 flex items-baseline justify-between"><h3 class="text-[13px] font-semibold">Récentes</h3><a href={`/transactions?category_id=${envelope.category_id}`} class="text-positive text-[13px] hover:underline">Toutes</a></div>
		{#each recent as t (t.id)}
			{@const share = amountInCategory(t, envelope.category_id)}
			<div class="border-border-soft flex justify-between gap-3 border-t py-2 text-sm">
				<span class="min-w-0"><span class="block truncate">{(t.payee_id && payeeName.get(t.payee_id)) || t.description || 'Transaction'}</span><span class="text-muted-foreground block text-xs">{formatDate(t.date)}</span></span>
				<span class="shrink-0 text-right">{formatCentimes(share)}{#if share !== t.amount}<span class="text-muted-foreground block text-xs">sur {formatCentimes(t.amount)}</span>{/if}</span>
			</div>
		{:else}
			<p class="text-muted-foreground text-[13px]">Aucune transaction ce mois-ci.</p>
		{/each}
		{#if total === 4}<span class="sr-only">Plus de transactions dans le registre</span>{/if}
	</div>

	<label class="bg-muted text-subtle-foreground flex items-center justify-between gap-3 rounded-xl p-3 text-[13px]">
		Reporter le reste au mois suivant
		<Switch bind:checked={rollover} onCheckedChange={toggleRollover} />
	</label>
	{#if error}<p role="alert" class="text-destructive text-sm">{error}</p>{/if}

	<div class="flex flex-wrap gap-2">
		<Button class="flex-1" onclick={() => onMove(envelope.category_id)}>Déplacer de l’argent</Button>
		<Button class="flex-1" variant="outline" href={`/transactions?category_id=${envelope.category_id}`}>Voir les transactions</Button>
	</div>
</aside>
