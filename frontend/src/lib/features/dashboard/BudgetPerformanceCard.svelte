<script lang="ts">
	import * as Card from '#lib/components/ui/card/index.js';
	import Amount from '#lib/components/Amount.svelte';
	import type { components } from '#lib/api/schema.js';

	type BudgetPerformanceRead = components['schemas']['BudgetPerformanceRead'];

	// DASH-7 — which envelopes keep running over, and by how much, over the
	// trailing complete months. Rows arrive sorted worst-first; the current
	// month is not in the window because it isn't over.
	let { report, limit = 6 }: { report: BudgetPerformanceRead | null; limit?: number } = $props();

	const rows = $derived((report?.rows ?? []).slice(0, limit));
</script>

<Card.Root>
	<Card.Header>
		<Card.Title>Tenue du budget</Card.Title>
		<Card.Description>
			{#if report}
				Sur les {report.months} derniers mois complets — mois dépassés / tenus par enveloppe.
			{:else}
				Mois dépassés / tenus par enveloppe.
			{/if}
		</Card.Description>
	</Card.Header>
	<Card.Content>
		{#if rows.length === 0}
			<p class="text-muted-foreground text-sm">Aucun mois complet budgété pour l'instant.</p>
		{:else}
			<ul class="flex flex-col gap-2 text-sm">
				{#each rows as row (row.category_id)}
					{@const total = row.months_over + row.months_under}
					<li class="flex items-center justify-between gap-3">
						<div class="min-w-0 flex-1">
							<div class="flex items-baseline justify-between gap-2">
								<span class="truncate font-medium">{row.name}</span>
								<span class="text-muted-foreground shrink-0 text-xs tabular-nums">
									{row.months_over} / {total} mois dépassé{row.months_over > 1 ? 's' : ''}
								</span>
							</div>
							<!-- Thin bar: the share of months that went over, in the
							     overspend colour; the rest stays quiet. -->
							<div class="bg-muted mt-1 h-1.5 w-full overflow-hidden rounded-full" aria-hidden="true">
								<div class="bg-negative h-full" style="width: {total ? (row.months_over / total) * 100 : 0}%"></div>
							</div>
						</div>
						<div class="w-28 shrink-0 text-right text-xs tabular-nums">
							{#if row.months_over > 0}
								<span class="text-muted-foreground">moy.</span>
								<Amount cents={row.avg_overspend} tone="balance" />
							{:else}
								<span class="text-muted-foreground">reste moy.</span>
								<Amount cents={row.avg_left} />
							{/if}
						</div>
					</li>
				{/each}
			</ul>
		{/if}
	</Card.Content>
</Card.Root>
