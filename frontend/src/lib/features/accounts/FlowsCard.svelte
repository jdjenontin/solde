<script lang="ts">
	import { api } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';
	import { formatCentimes } from '#lib/money.js';
	import { formatDate } from '#lib/date.js';

	type AccountFlows = components['schemas']['AccountFlows'];

	let { accountId }: { accountId: string } = $props();
	let flows = $state<AccountFlows | null>(null);

	$effect(() => {
		const id = accountId;
		// The API defaults to 1 January → today: "this year".
		api.GET('/api/v1/accounts/{account_id}/flows', { params: { path: { account_id: id }, query: {} } }).then(({ data }) => {
			flows = data ?? null;
		});
	});

	const signed = (c: number) => `${c > 0 ? '+' : c < 0 ? '−' : ''}${formatCentimes(Math.abs(c))}`;
</script>

{#if flows}
	<section aria-label="Ce qui a fait bouger le solde" class="bg-card rounded-2xl border p-4.5">
		<h2 class="text-[15px] font-semibold">Depuis le {formatDate(flows.date_from)}</h2>
		<dl class="mt-2 grid grid-cols-[1fr_auto] gap-x-4 gap-y-1.5 text-[13px]">
			<dt class="text-muted-foreground">Solde au départ</dt><dd class="text-right">{formatCentimes(flows.balance_start)}</dd>
			<dt class="text-muted-foreground">Versements nets</dt><dd class="text-right">{signed(flows.net_contributions)}</dd>
			<dt class="text-muted-foreground">Plus-value (non expliquée par les flux)</dt><dd class={`text-right font-semibold ${flows.gain >= 0 ? 'text-positive' : 'text-negative'}`}>{signed(flows.gain)}</dd>
			<dt class="text-foreground font-medium">Solde aujourd’hui</dt><dd class="text-right font-semibold">{formatCentimes(flows.balance_end)}</dd>
		</dl>
	</section>
{/if}
