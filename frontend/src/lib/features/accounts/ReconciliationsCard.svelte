<script lang="ts">
	import Lock from '@lucide/svelte/icons/lock';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as AlertDialog from '#lib/components/ui/alert-dialog/index.js';
	import { api, errorMessage } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';
	import { formatCentimes } from '#lib/money.js';
	import { formatDate } from '#lib/date.js';

	type ReconciliationRead = components['schemas']['ReconciliationRead'];

	let { accountId, onChanged }: { accountId: string; onChanged: () => void } = $props();

	let items = $state<ReconciliationRead[]>([]);
	let undoing = $state<ReconciliationRead | null>(null);
	let error = $state<string | null>(null);

	async function load() {
		const { data } = await api.GET('/api/v1/accounts/{account_id}/reconciliations', { params: { path: { account_id: accountId } } });
		items = data ?? [];
	}
	$effect(() => {
		void accountId;
		load();
	});

	async function undo() {
		if (!undoing) return;
		const { error: apiError } = await api.DELETE('/api/v1/accounts/{account_id}/reconciliations/{reconciliation_id}', {
			params: { path: { account_id: accountId, reconciliation_id: undoing.id } }
		});
		if (apiError) error = errorMessage(apiError, 'Impossible d’annuler ce rapprochement.');
		undoing = null;
		await load();
		onChanged();
	}
</script>

<section aria-label="Rapprochements" class="bg-card rounded-2xl border p-4.5">
	<div class="mb-2 flex items-baseline justify-between">
		<h2 class="text-[15px] font-semibold">Rapprochements</h2>
		<a href={`/accounts/${accountId}/reconcile`} class="text-positive text-[13px] hover:underline">Nouveau</a>
	</div>
	{#each items.slice(0, 6) as r, i (r.id)}
		<div class="border-border-soft flex items-center gap-2.5 border-t py-2.5">
			<Lock class="text-subtle-foreground size-4 shrink-0" />
			<span class="min-w-0 flex-1"><span class="block text-sm font-medium">{formatDate(r.statement_date)}</span><span class="text-muted-foreground block text-xs">{formatCentimes(r.statement_balance)} · {r.transaction_count} transaction{r.transaction_count > 1 ? 's' : ''}</span></span>
			{#if i === 0}<Button size="sm" variant="outline" onclick={() => (undoing = r)}>Annuler</Button>{/if}
		</div>
	{:else}
		<p class="text-muted-foreground text-[13px]">Jamais rapproché avec un relevé.</p>
	{/each}
	{#if items.length}<p class="text-muted-foreground mt-1.5 text-xs">Seul le dernier peut être annulé ; ses lignes redeviennent « Pointée ».</p>{/if}
	{#if error}<p role="alert" class="text-destructive mt-2 text-sm">{error}</p>{/if}
</section>

<AlertDialog.Root open={undoing !== null} onOpenChange={(o) => { if (!o) undoing = null; }}>
	<AlertDialog.Content>
		<AlertDialog.Header>
			<AlertDialog.Title>Annuler le rapprochement du {undoing ? formatDate(undoing.statement_date) : ''} ?</AlertDialog.Title>
			<AlertDialog.Description>Ses {undoing?.transaction_count} lignes redeviennent « Pointée » et peuvent de nouveau être modifiées. Les soldes ne changent pas.</AlertDialog.Description>
		</AlertDialog.Header>
		<AlertDialog.Footer>
			<AlertDialog.Cancel>Garder</AlertDialog.Cancel>
			<AlertDialog.Action onclick={undo}>Annuler le rapprochement</AlertDialog.Action>
		</AlertDialog.Footer>
	</AlertDialog.Content>
</AlertDialog.Root>
