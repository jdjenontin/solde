<script lang="ts">
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import Check from '@lucide/svelte/icons/check';
	import Upload from '@lucide/svelte/icons/upload';
	import Wallet from '@lucide/svelte/icons/wallet';
	import Plus from '@lucide/svelte/icons/plus';
	import Logo from '#lib/components/Logo.svelte';
	import MoneyInput from '#lib/components/MoneyInput.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { api, errorMessage } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';
	import { accountTypeLabels } from '#lib/features/accounts/schema.js';
	import { formatCentimes, parseAmountToCentimes } from '#lib/money.js';
	import { todayIso } from '#lib/date.js';
	import { auth } from '#lib/state/auth.svelte.js';
	import { shell } from '#lib/state/shell.svelte.js';
	import { cn } from '#lib/utils.js';

	type AccountRead = components['schemas']['AccountRead'];
	type CategoryRead = components['schemas']['CategoryRead'];

	// The four kinds a first account realistically is. Loans and investments
	// need more than a balance (a schedule, valuations), so they wait for the
	// accounts page once the budget is running.
	const kinds = [
		{ type: 'CHECKING', hint: 'Là où arrive le salaire', liability: false },
		{ type: 'SAVINGS', hint: 'Livret A, LDDS…', liability: false },
		{ type: 'CREDIT_CARD', hint: 'Débit différé', liability: true },
		{ type: 'CASH', hint: 'Le portefeuille', liability: false }
	] as const;
	type Kind = (typeof kinds)[number]['type'];

	let kind = $state<Kind>('CHECKING');
	let name = $state(accountTypeLabels.CHECKING);
	let nameTouched = $state(false);
	let balance = $state('');
	let saving = $state(false);
	let error = $state<string | null>(null);
	let created = $state<AccountRead[]>([]);
	let categories = $state<CategoryRead[]>([]);

	const groups = $derived(categories.filter((c) => c.parent_id === null && c.type === 'EXPENSE' && !c.system_kind));
	const envelopeCount = $derived(categories.filter((c) => c.parent_id !== null && c.type === 'EXPENSE').length);
	const step = $derived(created.length === 0 ? 1 : 2);

	onMount(async () => {
		// A reload mid-setup picks up where it stopped.
		const [c] = await Promise.all([api.GET('/api/v1/categories', { params: { query: {} } }), shell.refreshAccounts()]);
		categories = c.data ?? [];
		created = shell.accounts;
	});

	function pick(next: Kind) {
		kind = next;
		if (!nameTouched) name = accountTypeLabels[next];
	}

	async function create(event: SubmitEvent) {
		event.preventDefault();
		error = null;
		const cents = parseAmountToCentimes(balance || '0');
		if (cents === null) {
			error = 'Montant invalide (ex. 1 234,56).';
			return;
		}
		const liability = kinds.find((k) => k.type === kind)!.liability;
		saving = true;
		// Opening balance = today's balance, dated today: the ledger starts now
		// and the budget's first Ready-to-Assign is exactly this money.
		const { data, error: apiError } = await api.POST('/api/v1/accounts', {
			body: {
				name: name.trim(),
				type: kind,
				currency: 'EUR',
				opening_balance: liability ? -Math.abs(cents) : cents,
				opening_date: todayIso(),
				account_number: null,
				on_budget: true,
				is_liability: liability,
				description: null
			}
		});
		saving = false;
		if (apiError || !data) {
			error = errorMessage(apiError, 'Impossible de créer le compte.');
			return;
		}
		created = [...created, data];
		await shell.refreshAccounts();
		balance = '';
		nameTouched = false;
		pick(kind === 'CHECKING' ? 'SAVINGS' : kind);
	}

	const firstName = $derived(auth.user?.display_name?.split(' ')[0] ?? '');
	const total = $derived(created.reduce((s, a) => s + a.opening_balance, 0));
</script>

<div class="mx-auto flex w-full max-w-2xl flex-col gap-6 py-4 lg:py-10">
	<div class="flex items-center gap-2.5"><Logo size={32} /><span class="text-[17px] font-semibold">Solde</span></div>

	<div>
		<h1 class="text-[28px] leading-tight font-semibold tracking-tight">Bienvenue{firstName ? `, ${firstName}` : ''}.</h1>
		<p class="text-muted-foreground mt-2 max-w-prose text-[15px]">
			Solde donne un rôle à chaque euro que vous avez déjà. Deux minutes pour démarrer : vos comptes, puis vos enveloppes.
		</p>
	</div>

	<ol class="flex gap-2 text-[13px]" aria-label="Étapes">
		{#each ['Vos comptes', 'Vos enveloppes'] as label, i (label)}
			<li class={cn('flex items-center gap-2 rounded-full border px-3 py-1.5', step === i + 1 ? 'border-primary-border bg-primary-tint text-foreground font-medium' : step > i + 1 ? 'text-foreground' : 'text-subtle-foreground')}>
				<span class={cn('flex size-5 items-center justify-center rounded-full text-[11px] font-semibold', step > i + 1 ? 'bg-primary text-primary-foreground' : step === i + 1 ? 'bg-foreground text-background' : 'bg-secondary')}>
					{#if step > i + 1}<Check class="size-3" />{:else}{i + 1}{/if}
				</span>
				{label}
			</li>
		{/each}
	</ol>

	{#if created.length > 0}
		<section class="bg-card rounded-2xl border p-5" aria-label="Comptes créés">
			<ul class="flex flex-col gap-2.5 text-sm">
				{#each created as a (a.id)}
					<li class="flex items-center justify-between gap-3">
						<span class="flex items-center gap-2"><Check class="text-primary size-4" />{a.name}{#if a.name !== accountTypeLabels[a.type]} <span class="text-subtle-foreground text-xs">{accountTypeLabels[a.type]}</span>{/if}</span>
						<span class={a.opening_balance < 0 ? 'text-negative' : ''}>{formatCentimes(a.opening_balance)}</span>
					</li>
				{/each}
			</ul>
			<div class="border-border-soft mt-3.5 flex items-center justify-between border-t pt-3 text-sm">
				<span class="text-muted-foreground">À affecter dans le budget</span>
				<strong class={total < 0 ? 'text-negative' : 'text-positive'}>{formatCentimes(total)}</strong>
			</div>
		</section>
	{/if}

	<form onsubmit={create} class="bg-card flex flex-col gap-4 rounded-2xl border p-5">
		<div>
			<h2 class="text-[15px] font-semibold">{created.length ? 'Un autre compte ?' : 'Votre premier compte'}</h2>
			<p class="text-muted-foreground mt-1 text-[13px]">Indiquez le solde d’aujourd’hui, celui affiché par votre banque. L’historique viendra avec l’import.</p>
		</div>
		<div role="radiogroup" aria-label="Type de compte" class="grid grid-cols-2 gap-2 sm:grid-cols-4">
			{#each kinds as k (k.type)}
				<button type="button" role="radio" aria-checked={kind === k.type} onclick={() => pick(k.type)} class={cn('flex flex-col items-start gap-0.5 rounded-xl border p-3 text-left', kind === k.type ? 'border-primary bg-primary-tint ring-primary/20 ring-2' : 'hover:bg-secondary')}>
					<span class="text-sm font-medium">{accountTypeLabels[k.type]}</span>
					<span class="text-subtle-foreground text-xs">{k.hint}</span>
				</button>
			{/each}
		</div>
		<div class="grid gap-3 sm:grid-cols-[1fr_12rem]">
			<label class="flex flex-col gap-1.5 text-xs font-medium">Nom<Input bind:value={name} oninput={() => (nameTouched = true)} required /></label>
			<label class="flex flex-col gap-1.5 text-xs font-medium">
				{kind === 'CREDIT_CARD' ? 'Montant dû aujourd’hui' : 'Solde aujourd’hui'}
				<MoneyInput bind:value={balance} allowNegative={kind !== 'CREDIT_CARD'} placeholder="0,00" class="text-right" />
			</label>
		</div>
		{#if error}<p role="alert" class="text-destructive text-sm">{error}</p>{/if}
		<div class="flex flex-wrap items-center gap-3">
			<Button type="submit" variant={created.length ? 'outline' : 'default'} disabled={saving || !name.trim()}>
				{#if created.length}<Plus class="size-4" />{/if}{saving ? 'Création…' : created.length ? 'Ajouter ce compte' : 'Créer le compte'}
			</Button>
			<span class="text-subtle-foreground text-xs">Prêts et placements s’ajoutent ensuite depuis Comptes.</span>
		</div>
	</form>

	{#if step === 2}
		<section class="bg-card flex flex-col gap-4 rounded-2xl border p-5">
			<div>
				<h2 class="text-[15px] font-semibold">Vos enveloppes sont prêtes</h2>
				<p class="text-muted-foreground mt-1 text-[13px]">
					{envelopeCount} enveloppes en {groups.length} groupes, pour commencer. Renommez, fusionnez ou archivez-les quand vous voulez.
				</p>
			</div>
			{#if groups.length}
				<div class="flex flex-wrap gap-1.5">
					{#each groups as g (g.id)}<span class="bg-secondary rounded-full px-2.5 py-1 text-xs">{g.name}</span>{/each}
				</div>
			{/if}
			<div class="grid gap-2 sm:grid-cols-2">
				<button type="button" onclick={() => goto('/import')} class="hover:bg-secondary flex items-start gap-3 rounded-xl border p-3.5 text-left">
					<Upload class="text-primary mt-0.5 size-5 shrink-0" />
					<span><span class="block text-sm font-medium">Importer un relevé</span><span class="text-subtle-foreground block text-xs">CSV ou OFX : les opérations récentes, sans doublon</span></span>
				</button>
				<button type="button" onclick={() => goto('/budget')} class="border-primary-border bg-primary-tint flex items-start gap-3 rounded-xl border p-3.5 text-left">
					<Wallet class="text-primary mt-0.5 size-5 shrink-0" />
					<span><span class="block text-sm font-medium">Affecter mon argent</span><span class="text-subtle-foreground block text-xs">Donner un rôle aux {formatCentimes(Math.max(0, total))} disponibles</span></span>
				</button>
			</div>
			<a href="/budget/categories" class="text-primary text-[13px]">Revoir les catégories d’abord</a>
		</section>
	{/if}
</div>
