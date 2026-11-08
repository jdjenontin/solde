<script lang="ts">
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import DatePicker from '#lib/components/DatePicker.svelte';
	import MoneyInput from '#lib/components/MoneyInput.svelte';
	import { api, errorMessage } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';
	import { formatCentimes, parseAmountToCentimes } from '#lib/money.js';
	import { todayIso } from '#lib/date.js';

	type AccountRead = components['schemas']['AccountRead'];

	let {
		open = $bindable(false),
		account,
		amount = $bindable(''),
		date = $bindable(todayIso()),
		onSaved
	}: {
		open?: boolean;
		account: AccountRead;
		/** Signed, editable form (`"12,40"`, `"-3,00"`). */
		amount?: string;
		date?: string;
		onSaved: () => void;
	} = $props();

	let note = $state('');
	let submitting = $state(false);
	let error = $state<string | null>(null);
	const cents = $derived(parseAmountToCentimes(amount));

	async function submit(event: SubmitEvent) {
		event.preventDefault();
		if (cents === null || cents === 0) return void (error = 'Montant invalide (non nul, + ou −).');
		submitting = true;
		const { error: apiError } = await api.POST('/api/v1/accounts/{account_id}/adjustments', {
			params: { path: { account_id: account.id } },
			body: { date, amount: cents, note: note.trim() || null }
		});
		submitting = false;
		if (apiError) return void (error = errorMessage(apiError, 'Impossible de créer l’ajustement.'));
		open = false;
		note = '';
		onSaved();
	}
</script>

<Dialog.Root bind:open>
	<Dialog.Content>
		<Dialog.Header>
			<Dialog.Title class="text-lg font-semibold">Ajustement de solde</Dialog.Title>
			<Dialog.Description>Une transaction visible dans la catégorie système « Ajustement de solde », jamais une retouche silencieuse.</Dialog.Description>
		</Dialog.Header>
		<form onsubmit={submit} class="flex flex-col gap-3.5">
			<div class="grid grid-cols-2 gap-2.5">
				<div class="flex flex-col gap-1.5"><span class="text-subtle-foreground text-xs font-medium">Date</span><DatePicker bind:value={date} /></div>
				<label class="flex flex-col gap-1.5 text-xs font-medium">Montant (+ ou −)<MoneyInput allowNegative bind:value={amount} placeholder="12,40" class="text-right" /></label>
			</div>
			<label class="flex flex-col gap-1.5 text-xs font-medium">Note<Input bind:value={note} placeholder="Intérêts oubliés, frais…" /></label>
			{#if cents}
				<p class="bg-muted text-subtle-foreground rounded-[10px] px-3 py-2.5 text-[13px]">
					{account.name} : {formatCentimes(account.balance)} → <strong class="text-foreground">{formatCentimes(account.balance + cents)}</strong>{account.on_budget ? ` · ${formatCentimes(cents)} ${cents > 0 ? 'arrivent dans' : 'sortent de'} À affecter.` : '.'}
				</p>
			{/if}
			{#if error}<p role="alert" class="text-destructive text-sm">{error}</p>{/if}
			<Dialog.Footer>
				<Button type="button" variant="outline" onclick={() => (open = false)}>Annuler</Button>
				<Button type="submit" disabled={submitting}>Ajuster</Button>
			</Dialog.Footer>
		</form>
	</Dialog.Content>
</Dialog.Root>
