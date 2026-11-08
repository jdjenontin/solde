<script lang="ts">
	import { api } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';
	import { formatCentimes } from '#lib/money.js';
	import { formatDate } from '#lib/date.js';
	import { cn } from '#lib/utils.js';

	type DebtPayoffRead = components['schemas']['DebtPayoffRead'];
	type Strategy = components['schemas']['PayoffStrategy'];

	// GOAL-8 — a simulation only: nothing is written, the échéances stay as they are.
	let extraEuros = $state(50);
	let strategy = $state<Strategy>('avalanche');
	let report = $state<DebtPayoffRead | null>(null);
	let timer: ReturnType<typeof setTimeout> | undefined;

	$effect(() => {
		const extra = extraEuros * 100;
		const s = strategy;
		clearTimeout(timer);
		timer = setTimeout(async () => {
			const { data } = await api.GET('/api/v1/reports/debt-payoff', { params: { query: { strategy: s, extra } } });
			report = data ?? null;
		}, 200);
	});

	const baseline = $derived(report?.comparison.find((c) => c.strategy === null) ?? null);
	const chosen = $derived(report?.comparison.find((c) => c.strategy === strategy) ?? null);
	const saved = $derived(baseline && chosen ? baseline.interest_total - chosen.interest_total : 0);
	const monthsEarlier = $derived.by(() => {
		if (!baseline?.payoff_date || !chosen?.payoff_date) return 0;
		const [y1, m1] = baseline.payoff_date.split('-').map(Number);
		const [y2, m2] = chosen.payoff_date.split('-').map(Number);
		return (y1 - y2) * 12 + (m1 - m2);
	});
	const several = $derived((report?.loans.length ?? 0) > 1);
</script>

<section aria-label="Accélérer le remboursement" class="bg-card flex flex-col gap-4 rounded-2xl border p-5">
	<div>
		<h2 class="text-base font-semibold">Accélérer le remboursement</h2>
		<p class="text-muted-foreground text-[13px]">Simulation — rien n’est modifié.</p>
	</div>
	<label class="flex flex-col gap-2 text-[13px]">
		<span class="flex justify-between"><span class="text-subtle-foreground">En plus chaque mois</span><strong>{formatCentimes(extraEuros * 100)}</strong></span>
		<input type="range" min="0" max="500" step="10" bind:value={extraEuros} class="accent-primary w-full" />
	</label>
	{#if chosen && baseline}
		<div class="grid grid-cols-2 gap-2.5">
			<div class="bg-muted rounded-xl p-3"><div class="text-muted-foreground text-xs">Fin</div><div class="text-base font-semibold">{chosen.payoff_date ? formatDate(chosen.payoff_date) : '—'}</div><div class="text-subtle-foreground text-xs">{monthsEarlier > 0 ? `${monthsEarlier} mois plus tôt` : 'au même moment'}</div></div>
			<div class="bg-muted rounded-xl p-3"><div class="text-muted-foreground text-xs">Intérêts</div><div class="text-base font-semibold">{formatCentimes(chosen.interest_total)}</div><div class="text-subtle-foreground text-xs">{saved > 0 ? `${formatCentimes(saved)} économisés` : '—'}</div></div>
		</div>
	{/if}
	<div class="flex flex-col gap-1.5">
		<span class="text-subtle-foreground text-xs font-medium">Avec plusieurs prêts</span>
		<div role="radiogroup" aria-label="Stratégie" class="grid grid-cols-2 gap-1.5">
			{#each [{ v: 'avalanche', l: 'Avalanche', d: 'Taux le plus élevé d’abord : moins d’intérêts' }, { v: 'snowball', l: 'Boule de neige', d: 'Plus petit solde d’abord : victoires rapides' }] as opt (opt.v)}
				<button type="button" role="radio" aria-checked={strategy === opt.v} class={cn('flex flex-col gap-0.5 rounded-[10px] border p-2.5 text-left text-[13px]', strategy === opt.v ? 'border-foreground border-2' : 'border-input')} onclick={() => (strategy = opt.v as Strategy)}>
					<span class="font-semibold">{opt.l}</span><span class="text-muted-foreground text-xs">{opt.d}</span>
				</button>
			{/each}
		</div>
		{#if !several}<span class="text-muted-foreground text-xs">Un seul prêt pour l’instant : les deux stratégies donnent le même résultat.</span>{/if}
	</div>
	{#if several && report}
		<ol class="text-subtle-foreground flex flex-col gap-1 text-[13px]">
			{#each [...report.loans].sort((a, b) => a.order - b.order) as l (l.account_id)}
				<li class="flex justify-between"><span>{l.order}. {l.name}</span><span>fin {formatDate(l.payoff_date)}</span></li>
			{/each}
		</ol>
	{/if}
</section>
