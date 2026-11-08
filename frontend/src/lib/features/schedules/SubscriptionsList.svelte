<script lang="ts">
	import * as Card from '#lib/components/ui/card/index.js';
	import { Badge } from '#lib/components/ui/badge/index.js';
	import Amount from '#lib/components/Amount.svelte';
	import { formatDate } from '#lib/date.js';
	import type { components } from '#lib/api/schema.js';
	import TrendingUp from '@lucide/svelte/icons/trending-up';

	type SubscriptionsRead = components['schemas']['SubscriptionsRead'];

	let {
		report,
		categoryNameById
	}: {
		report: SubscriptionsRead | null;
		categoryNameById: Map<string, string>;
	} = $props();

	const subscriptions = $derived(report?.subscriptions ?? []);
</script>

<Card.Root>
	<Card.Header>
		<Card.Title>Abonnements</Card.Title>
		<Card.Description>
			Vos échéances de dépense, ramenées à un coût mensuel comparable.
		</Card.Description>
	</Card.Header>
	<Card.Content class="flex flex-col gap-3">
		{#if subscriptions.length === 0}
			<p class="text-muted-foreground text-sm">
				Aucun abonnement. Créez une échéance récurrente pour suivre ce qui part chaque mois.
			</p>
		{:else}
			<div class="flex flex-wrap items-baseline gap-x-6 gap-y-1">
				<div class="flex items-baseline gap-2">
					<Amount cents={report?.total_monthly ?? 0} class="text-2xl font-semibold" />
					<span class="text-muted-foreground text-xs">par mois</span>
				</div>
				<div class="flex items-baseline gap-2">
					<Amount cents={report?.total_annual ?? 0} class="text-sm font-medium" />
					<span class="text-muted-foreground text-xs">par an</span>
				</div>
			</div>

			<div class="flex flex-col">
				{#each subscriptions as subscription (subscription.schedule_id)}
					<div
						class="flex flex-wrap items-start justify-between gap-3 border-b py-2 last:border-0"
						class:opacity-60={!subscription.is_active}
					>
						<div class="flex min-w-0 flex-col gap-0.5">
							<div class="flex flex-wrap items-center gap-2">
								<span class="truncate font-medium">
									{subscription.description ??
										(subscription.category_id
											? (categoryNameById.get(subscription.category_id) ?? 'Sans libellé')
											: 'Sans libellé')}
								</span>
								{#if !subscription.is_active}<Badge variant="outline">En pause</Badge>{/if}
								{#if subscription.price_increased && subscription.price_change !== null}
									<!-- A price rise is a heads-up, not an error: amber, per the
									     money-colour rule. -->
									<span class="text-warning inline-flex items-center gap-1 text-xs">
										<TrendingUp class="size-3.5" />
										+<Amount cents={subscription.price_change} />
									</span>
								{/if}
							</div>
							<span class="text-muted-foreground text-xs">
								{subscription.rrule_label}
								{#if subscription.next_due_date}
									· prochaine le {formatDate(subscription.next_due_date)}
								{/if}
								{#if subscription.last_charged_date}
									· dernier prélèvement le {formatDate(subscription.last_charged_date)}
								{/if}
							</span>
						</div>
						<div class="flex flex-col items-end">
							<Amount cents={subscription.monthly_cost} class="font-medium" />
							<span class="text-muted-foreground text-xs">
								{#if subscription.is_active}
									par mois · <Amount cents={subscription.amount} /> × {subscription.occurrences_per_year}/an
								{:else}
									en pause
								{/if}
							</span>
						</div>
					</div>
				{/each}
			</div>
		{/if}
	</Card.Content>
</Card.Root>
