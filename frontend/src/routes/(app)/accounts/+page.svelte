<script lang="ts">
	import { onMount } from 'svelte';
	import Plus from '@lucide/svelte/icons/plus';
	import Check from '@lucide/svelte/icons/check';
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import Ellipsis from '@lucide/svelte/icons/ellipsis';
	import Wallet from '@lucide/svelte/icons/wallet';
	import PiggyBank from '@lucide/svelte/icons/piggy-bank';
	import CreditCard from '@lucide/svelte/icons/credit-card';
	import Banknote from '@lucide/svelte/icons/banknote';
	import TrendingUp from '@lucide/svelte/icons/trending-up';
	import Landmark from '@lucide/svelte/icons/landmark';
	import HandCoins from '@lucide/svelte/icons/hand-coins';
	import Circle from '@lucide/svelte/icons/circle';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Popover from '#lib/components/ui/popover/index.js';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import TrendChart, { type TrendPoint } from '#lib/components/TrendChart.svelte';
	import AccountForm from '#lib/features/accounts/AccountForm.svelte';
	import { accountTypeLabels } from '#lib/features/accounts/schema.js';
	import { api, errorMessage } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';
	import { formatCentimes } from '#lib/money.js';
	import { formatDate, monthLabel } from '#lib/date.js';
	import { shell } from '#lib/state/shell.svelte.js';
	import { cn } from '#lib/utils.js';

	type AccountRead = components['schemas']['AccountRead'];
	type AccountType = AccountRead['type'];
	type LoanRead = components['schemas']['LoanRead'];
	type NetWorthRead = components['schemas']['NetWorthRead'];

	let all = $state<AccountRead[]>([]);
	let loans = $state<Record<string, LoanRead>>({});
	let netWorth = $state<NetWorthRead | null>(null);
	let tab = $state<'active' | 'archived' | 'all'>('active');
	let loading = $state(true);
	let error = $state<string | null>(null);
	let formOpen = $state(false);
	let formKey = $state(0);
	let editing = $state<AccountRead | null>(null);
	let menu = $state<string | null>(null);

	const icons: Record<AccountType, typeof Wallet> = {
		CASH: Banknote,
		CHECKING: Wallet,
		SAVINGS: PiggyBank,
		CREDIT_CARD: CreditCard,
		LOAN: Landmark,
		INVESTMENT: TrendingUp,
		RECEIVABLE: HandCoins,
		OTHER: Circle
	};

	async function load() {
		const [a, n] = await Promise.all([api.GET('/api/v1/accounts', { params: { query: {} } }), api.GET('/api/v1/reports/net-worth', { params: { query: {} } })]);
		if (a.error) error = errorMessage(a.error, 'Impossible de charger les comptes.');
		all = a.data ?? [];
		netWorth = n.data ?? null;
		loading = false;
		const loanAccounts = all.filter((x) => x.type === 'LOAN' && x.is_active);
		const results = await Promise.all(loanAccounts.map((x) => api.GET('/api/v1/accounts/{account_id}/loan', { params: { path: { account_id: x.id } } })));
		loans = Object.fromEntries(results.flatMap((r, i) => (r.data ? [[loanAccounts[i].id, r.data]] : [])));
	}
	onMount(load);

	// Totals always cover active accounts, whatever the tab lists — archived
	// ones never count toward net worth.
	const active = $derived(all.filter((a) => a.is_active));
	const net = $derived(active.reduce((s, a) => s + a.balance, 0));
	const receivables = $derived(active.filter((a) => a.type === 'RECEIVABLE').reduce((s, a) => s + a.balance, 0));
	const assets = $derived(active.filter((a) => a.balance > 0).reduce((s, a) => s + a.balance, 0));
	const split = $derived.by(() => {
		const sum = (f: (a: AccountRead) => boolean) => active.filter(f).reduce((s, a) => s + a.balance, 0);
		return [
			{ label: 'Comptes budgétés (positifs)', value: active.filter((a) => a.on_budget && a.balance > 0).reduce((s, a) => s + a.balance, 0), cls: 'bg-primary' },
			{ label: 'Placements', value: sum((a) => a.type === 'INVESTMENT'), cls: 'bg-primary' },
			{ label: 'Créances', value: receivables, cls: 'bg-primary/55' },
			{ label: 'Dettes', value: active.filter((a) => a.balance < 0).reduce((s, a) => s + a.balance, 0), cls: 'bg-neutral-bar' }
		].filter((x) => x.value !== 0);
	});
	const points = $derived<TrendPoint[]>((netWorth?.points ?? []).filter((p) => p.net_worth !== 0).map((p) => ({ key: p.period, label: monthLabel(p.period.slice(0, 7)), value: p.net_worth })));
	const change = $derived(points.length > 1 ? points[points.length - 1].value - points[0].value : null);

	const listed = $derived(tab === 'active' ? active : tab === 'archived' ? all.filter((a) => !a.is_active) : all);
	const groups = $derived(
		[
			{ name: 'Budgétés', hint: 'L’argent de ces comptes se répartit dans les enveloppes', accounts: listed.filter((a) => a.is_active && a.on_budget) },
			{ name: 'Suivis hors budget', hint: 'Comptés dans la valeur nette, pas dans les enveloppes', accounts: listed.filter((a) => a.is_active && !a.on_budget) },
			{ name: 'Archivés', hint: 'Historique conservé, exclus des totaux', accounts: listed.filter((a) => !a.is_active) }
		].filter((g) => g.accounts.length)
	);

	const daysSince = (iso: string) => Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000);
	function status(a: AccountRead): { tone: 'ok' | 'warn' | 'info'; text: string; action?: { label: string; href: string } } {
		if (!a.is_active) return { tone: 'info', text: 'Archivé' };
		if (a.type === 'LOAN') return { tone: 'info', text: '' };
		if (!a.on_budget) {
			return a.latest_valuation_date
				? { tone: 'info', text: `Valorisé le ${formatDate(a.latest_valuation_date)}`, action: { label: 'Nouvelle valorisation', href: `/accounts/${a.id}` } }
				: { tone: 'info', text: a.type === 'RECEIVABLE' ? 'Exclu de l’argent réel' : 'Jamais valorisé', action: a.type === 'INVESTMENT' ? { label: 'Valoriser', href: `/accounts/${a.id}` } : undefined };
		}
		const imported = a.last_imported_at ? `Importé le ${formatDate(a.last_imported_at)}` : null;
		if (!a.last_reconciled_on || daysSince(a.last_reconciled_on) > 31)
			return { tone: 'warn', text: a.last_reconciled_on ? `Pas rapproché depuis ${daysSince(a.last_reconciled_on)} jours` : 'Jamais rapproché', action: { label: 'Rapprocher', href: `/accounts/${a.id}/reconcile` } };
		return { tone: 'ok', text: [imported, `rapproché au ${formatDate(a.last_reconciled_on)}`].filter(Boolean).join(' · ') };
	}

	async function toggleArchive(a: AccountRead) {
		menu = null;
		const { error: apiError } = await api.PATCH('/api/v1/accounts/{account_id}', { params: { path: { account_id: a.id } }, body: { is_active: !a.is_active } });
		if (apiError) error = errorMessage(apiError, 'Impossible de modifier le compte.');
		await load();
		shell.refreshAccounts();
	}
</script>

<div class="flex flex-col gap-5">
	<PageHeader title="Comptes">
		{#snippet actions()}
			<div role="tablist" aria-label="Statut" class="bg-secondary flex gap-0.5 rounded-[10px] p-[3px]">
				{#each [{ v: 'active', l: `Actifs · ${active.length}` }, { v: 'archived', l: `Archivés · ${all.length - active.length}` }, { v: 'all', l: 'Tous' }] as t (t.v)}
					<button type="button" role="tab" aria-selected={tab === t.v} class={cn('h-8 rounded-lg px-3 text-[13px]', tab === t.v ? 'bg-card font-semibold shadow-xs' : 'text-subtle-foreground')} onclick={() => (tab = t.v as typeof tab)}>{t.l}</button>
				{/each}
			</div>
			<Button variant="inverse" onclick={() => { editing = null; formKey++; formOpen = true; }}><Plus class="size-4" />Nouveau compte</Button>
		{/snippet}
	</PageHeader>

	{#if error}<p role="alert" class="text-destructive text-sm">{error}</p>{/if}

	{#if loading}
		<div class="bg-card h-64 animate-pulse rounded-2xl border" aria-hidden="true"></div>
	{:else}
		<section aria-label="Valeur nette" class="bg-card flex flex-wrap gap-6 rounded-2xl border p-6">
			<div class="flex flex-[1_1_280px] flex-col gap-4.5">
				<div class="flex flex-wrap gap-x-8 gap-y-4">
					<div>
						<div class="text-muted-foreground text-[13px]">Valeur nette</div>
						<div class={cn('text-4xl leading-tight font-semibold tracking-tight', net < 0 && 'text-negative')}>{formatCentimes(net)}</div>
						{#if change !== null}<div class="text-subtle-foreground mt-1 text-[13px]">{change >= 0 ? '+' : '−'}{formatCentimes(Math.abs(change))} sur la période</div>{/if}
					</div>
					<div>
						<div class="text-muted-foreground text-[13px]">Argent réel</div>
						<div class="text-[22px] leading-normal font-semibold">{formatCentimes(net - receivables)}</div>
						<div class="text-muted-foreground text-xs">sans les {formatCentimes(receivables)} de créances</div>
					</div>
				</div>
				<div class="flex flex-col gap-2.5">
					{#each split as s (s.label)}
						<div>
							<div class="flex justify-between text-[13px]"><span class="text-subtle-foreground">{s.label}</span><span class="font-semibold">{formatCentimes(s.value)}</span></div>
							<div class="bg-track mt-1.5 h-2 rounded-full"><div class={cn('h-full rounded-full', s.cls)} style={`width: ${assets ? Math.min(100, (Math.abs(s.value) / assets) * 100) : 0}%`}></div></div>
						</div>
					{/each}
					<div class="text-muted-foreground text-xs">Une seule échelle : la part du total des avoirs ({formatCentimes(assets)}).</div>
				</div>
			</div>
			<figure class="m-0 min-w-0 flex-[3_1_420px]">
				<figcaption class="mb-2 flex flex-wrap items-center justify-between gap-2">
					<span class="text-[13px] font-semibold">Valeur nette, 12 mois</span>
					<a href="/reports#net-worth" class="text-positive text-[13px] hover:underline">Comparer deux dates →</a>
				</figcaption>
				<TrendChart {points} caption="valeur nette" />
			</figure>
		</section>

		{#each groups as g (g.name)}
			{@const total = g.accounts.reduce((s, a) => s + a.balance, 0)}
			<section aria-label={g.name} class="bg-card overflow-hidden rounded-2xl border">
				<div class="bg-surface-2 border-border-soft flex flex-wrap items-baseline justify-between gap-2 border-b px-5 py-3.5">
					<div><h2 class="text-sm font-semibold">{g.name}</h2><div class="text-muted-foreground mt-0.5 text-xs">{g.hint}</div></div>
					<span class="text-[15px] font-semibold">{formatCentimes(total)}</span>
				</div>
				{#each g.accounts as a (a.id)}
					{@const Icon = icons[a.type]}
					{@const st = status(a)}
					{@const loan = loans[a.id]}
					<div class={cn('border-border-soft flex flex-wrap items-center gap-x-5 gap-y-3 border-b px-5 py-3.5 last:border-b-0', !a.is_active && 'opacity-55')}>
						<span class="bg-muted text-subtle-foreground grid size-10 shrink-0 place-items-center rounded-[10px]"><Icon class="size-[18px]" /></span>
						<a href={`/accounts/${a.id}`} class="min-w-0 flex-[2_1_200px]">
							<span class="flex flex-wrap items-center gap-1.5 text-[15px] font-semibold">{a.name}</span>
							<span class="text-muted-foreground block text-[13px]">{accountTypeLabels[a.type]}{a.description ? ` · ${a.description}` : ''}</span>
						</a>
						<div class="flex min-w-0 flex-[3_1_260px] items-center gap-2 text-[13px]">
							{#if loan}
								{@const repaid = loan.original_principal > 0 ? Math.max(0, Math.min(1, 1 - loan.outstanding / loan.original_principal)) : 0}
								<div class="min-w-0 flex-1">
									<div class="bg-track h-2 rounded-full"><div class="bg-primary h-full rounded-full" style={`width: ${repaid * 100}%`}></div></div>
									<div class="text-muted-foreground mt-1.5 flex justify-between gap-2 text-xs"><span>{Math.round(repaid * 100)} % remboursé sur {formatCentimes(loan.original_principal)}</span><span>{loan.payoff_date ? `fin ${formatDate(loan.payoff_date)}` : ''}</span></div>
								</div>
							{:else}
								{#if st.tone === 'ok'}<Check class="text-positive size-4 shrink-0" />{:else if st.tone === 'warn'}<CircleAlert class="text-negative size-4 shrink-0" />{/if}
								<span class={st.tone === 'warn' ? 'text-warning-foreground' : 'text-subtle-foreground'}>{st.text}</span>
								{#if st.action}<Button size="sm" variant="outline" class={st.tone === 'warn' ? 'border-warning-border text-warning-foreground' : ''} href={st.action.href}>{st.action.label}</Button>{/if}
							{/if}
						</div>
						<div class={cn('ml-auto w-32 text-right text-base font-semibold', a.balance < 0 && !a.is_liability && 'text-negative')}>{formatCentimes(a.balance)}</div>
						<Popover.Root open={menu === a.id} onOpenChange={(o) => (menu = o ? a.id : null)}>
							<Popover.Trigger>
								{#snippet child({ props })}<Button {...props} variant="ghost" size="icon-sm" aria-label={`Actions pour ${a.name}`}><Ellipsis class="size-4" /></Button>{/snippet}
							</Popover.Trigger>
							<Popover.Content class="w-44 p-1" align="end">
								<button type="button" class="hover:bg-muted w-full rounded-md px-2.5 py-2 text-left text-sm" onclick={() => { menu = null; editing = a; formKey++; formOpen = true; }}>Modifier…</button>
								<button type="button" class="hover:bg-muted w-full rounded-md px-2.5 py-2 text-left text-sm" onclick={() => toggleArchive(a)}>{a.is_active ? 'Archiver' : 'Réactiver'}</button>
							</Popover.Content>
						</Popover.Root>
					</div>
				{/each}
			</section>
		{:else}
			<p class="text-muted-foreground text-sm">Aucun compte ici.</p>
		{/each}
	{/if}
</div>

{#key formKey}
	<AccountForm bind:open={formOpen} account={editing} onSaved={() => { formOpen = false; load(); shell.refreshAccounts(); }} />
{/key}
