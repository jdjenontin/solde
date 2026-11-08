<script lang="ts">
	import { onMount } from 'svelte';
	import SearchSelect from '#lib/components/SearchSelect.svelte';
	import { categoryOptions } from '#lib/features/budget/category-options.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { api } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';
	import { formatCentimes } from '#lib/money.js';
	import { formatDate } from '#lib/date.js';
	import { cn } from '#lib/utils.js';

	type ImportPreviewRead = components['schemas']['ImportPreviewRead'];
	type ImportRowRead = components['schemas']['ImportRowRead'];
	type CategoryRead = components['schemas']['CategoryRead'];
	type RuleRead = components['schemas']['RuleRead'];
	type BudgetMonthRead = components['schemas']['BudgetMonthRead'];
	type TransactionRead = components['schemas']['TransactionRead'];
	type Action = 'import' | 'skip' | 'reconcile';

	export type RowDecision = { action: Action; category_id: string; payee_name: string };

	let {
		preview,
		accountName,
		categories,
		rules,
		budget,
		decisions = $bindable(),
		committing,
		commitError,
		onCommit,
		onCancel
	}: {
		preview: ImportPreviewRead;
		accountName: string;
		categories: CategoryRead[];
		rules: RuleRead[];
		/** The current month, to show what a row does to its envelope. */
		budget: BudgetMonthRead | null;
		decisions: Record<string, RowDecision>;
		committing: boolean;
		commitError: string | null;
		onCommit: () => void;
		onCancel: () => void;
	} = $props();

	type Tab = 'all' | 'review' | 'suggested' | 'uncategorised' | 'duplicates';
	let tab = $state<Tab>('all');
	let focusId = $state<string | null>(null);
	let matched = $state<Record<string, TransactionRead | null>>({});

	const categoryName = $derived(new Map(categories.map((c) => [c.id, c.name])));
	const ruleName = $derived(new Map(rules.map((r) => [r.id, r.name ?? `règle n° ${r.priority}`])));
	const parents = $derived(new Set(categories.map((c) => c.parent_id).filter(Boolean)));
	const leaves = $derived(categories.filter((c) => !parents.has(c.id) && !c.is_archived));

	const inTab = (r: ImportRowRead, t: Tab) => {
		const d = decisions[r.row_id];
		switch (t) {
			case 'all':
				return r.classification !== 'DUPLICATE';
			case 'review':
				return r.classification === 'NEEDS_REVIEW';
			case 'suggested':
				return r.classification === 'NEW' && !!r.suggested_category_id;
			case 'uncategorised':
				return r.classification === 'NEW' && !d?.category_id;
			case 'duplicates':
				return r.classification === 'DUPLICATE';
		}
	};
	const rows = $derived(preview.rows.filter((r) => inTab(r, tab)));
	const focused = $derived(preview.rows.find((r) => r.row_id === focusId) ?? rows[0] ?? null);

	const tabs = $derived<{ v: Tab; l: string; n: number }[]>([
		{ v: 'all', l: 'Tout', n: preview.rows.filter((r) => inTab(r, 'all')).length },
		{ v: 'review', l: 'À vérifier', n: preview.rows.filter((r) => inTab(r, 'review')).length },
		{ v: 'suggested', l: 'Avec suggestion', n: preview.rows.filter((r) => inTab(r, 'suggested')).length },
		{ v: 'uncategorised', l: 'Sans catégorie', n: preview.rows.filter((r) => inTab(r, 'uncategorised')).length },
		{ v: 'duplicates', l: 'Doublons ignorés', n: preview.counts.duplicate }
	]);

	const tally = $derived.by(() => {
		const all = Object.values(decisions);
		return {
			import: all.filter((d) => d.action === 'import').length,
			reconcile: all.filter((d) => d.action === 'reconcile').length,
			skip: all.filter((d) => d.action === 'skip').length
		};
	});

	// Fuzzy matches name the hand-entered row they look like.
	$effect(() => {
		for (const r of preview.rows) {
			const id = r.matched_transaction_id;
			if (r.classification !== 'NEEDS_REVIEW' || !id || id in matched) continue;
			matched[id] = null;
			api.GET('/api/v1/transactions/{transaction_id}', { params: { path: { transaction_id: id } } }).then(({ data }) => {
				matched[id] = data ?? null;
			});
		}
	});

	function actionsFor(r: ImportRowRead): { v: Action; l: string }[] {
		if (r.classification === 'NEEDS_REVIEW' && r.matched_transaction_id && r.reason !== 'REPEATED_IN_FILE')
			return [
				{ v: 'reconcile', l: 'Fusionner' },
				{ v: 'import', l: 'Importer' },
				{ v: 'skip', l: 'Ignorer' }
			];
		return [
			{ v: 'import', l: 'Importer' },
			{ v: 'skip', l: 'Ignorer' }
		];
	}

	function why(r: ImportRowRead): string {
		if (r.excluded_by_rule) return `ignorée par ${r.matched_rule_id ? `« ${ruleName.get(r.matched_rule_id) ?? 'une règle'} »` : 'une règle'}`;
		if (r.category_source === 'RULE') return `règle « ${r.matched_rule_id ? (ruleName.get(r.matched_rule_id) ?? '…') : '…'} »`;
		if (r.category_source === 'PAYEE') return 'catégorie du bénéficiaire';
		return '';
	}

	function reasonText(r: ImportRowRead): string {
		switch (r.reason) {
			case 'EXTERNAL_ID':
				return 'Déjà importée (même identifiant bancaire)';
			case 'FINGERPRINT':
				return 'Déjà dans Solde';
			case 'REPEATED_IN_FILE':
				return 'Deux lignes identiques dans ce fichier';
			case 'FUZZY': {
				const m = r.matched_transaction_id ? matched[r.matched_transaction_id] : null;
				return m ? `Ressemble à « ${m.description ?? 'une saisie'} » du ${formatDate(m.date)}` : 'Ressemble à une transaction existante';
			}
			default:
				return '';
		}
	}

	const leavesFor = (amount: number) => leaves.filter((c) => c.type === (amount < 0 ? 'EXPENSE' : 'INCOME'));

	// What a row does to its envelope, when it lands in the month on screen.
	const impact = $derived.by(() => {
		if (!focused || !budget) return null;
		const d = decisions[focused.row_id];
		if (!d || d.action !== 'import' || !d.category_id || focused.date.slice(0, 7) !== budget.month.slice(0, 7)) return null;
		const env = budget.categories.find((c) => c.category_id === d.category_id);
		if (!env) return null;
		return { name: env.name, before: env.available, after: env.available + focused.amount, spent: -env.activity, line: -focused.amount };
	});

	function move(delta: number) {
		if (!rows.length) return;
		const i = Math.max(0, rows.findIndex((r) => r.row_id === focused?.row_id));
		focusId = rows[Math.min(rows.length - 1, Math.max(0, i + delta))].row_id;
		document.getElementById(`row-${focusId}`)?.scrollIntoView({ block: 'nearest' });
	}
	function setAction(r: ImportRowRead | null, action: Action) {
		if (!r || !actionsFor(r).some((a) => a.v === action)) return;
		decisions[r.row_id].action = action;
	}

	onMount(() => {
		const onKey = (e: KeyboardEvent) => {
			const el = e.target as HTMLElement;
			if (e.metaKey || e.ctrlKey || e.altKey || el.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName)) return;
			if (document.querySelector('[role="dialog"]')) return;
			const k = e.key.toLowerCase();
			if (k === 'j') move(1);
			else if (k === 'k') move(-1);
			else if (k === 'i') setAction(focused, 'import');
			else if (k === 'x') setAction(focused, 'skip');
			else if (k === 'f') setAction(focused, 'reconcile');
			else return;
			e.preventDefault();
			e.stopPropagation();
		};
		window.addEventListener('keydown', onKey, true);
		return () => window.removeEventListener('keydown', onKey, true);
	});

	const minutesLeft = $derived(Math.max(0, Math.round((new Date(preview.expires_at).getTime() - Date.now()) / 60000)));
	const kbd = 'bg-card rounded border border-input px-1.5 font-mono';
</script>

<section aria-label="Résumé du fichier" class="bg-card flex flex-wrap items-center gap-x-7 gap-y-3.5 rounded-2xl border px-5 py-4">
	<div class="flex flex-[1_1_260px] items-center gap-3">
		<span class="bg-muted grid size-10 place-items-center rounded-[10px] font-mono text-[11px]">{preview.format}</span>
		<div><div class="text-sm font-semibold">{accountName}</div><div class="text-muted-foreground text-[13px]">Brouillon valable {minutesLeft} min · rien n’est encore enregistré</div></div>
	</div>
	<div class="grid grid-cols-3 gap-2">
		<div class="bg-primary-tint rounded-[10px] px-3 py-2"><div class="text-positive text-xs">Nouvelles</div><div class="text-lg font-semibold">{preview.counts.new}</div></div>
		<div class="bg-warning-bg rounded-[10px] px-3 py-2"><div class="text-warning-foreground text-xs">À vérifier</div><div class="text-lg font-semibold">{preview.counts.review}</div></div>
		<div class="bg-muted rounded-[10px] px-3 py-2"><div class="text-subtle-foreground text-xs">Doublons exacts</div><div class="text-lg font-semibold">{preview.counts.duplicate} <span class="text-muted-foreground text-xs font-normal">ignorés</span></div></div>
	</div>
</section>

<div class="flex flex-wrap items-start gap-5">
	<section aria-label="Lignes à valider" class="bg-card min-w-0 flex-[999_1_640px] overflow-hidden rounded-2xl border">
		<div role="tablist" aria-label="Filtrer" class="flex flex-wrap gap-1 border-b px-3 py-2.5">
			{#each tabs as t (t.v)}
				<button type="button" role="tab" aria-selected={tab === t.v} class={cn('h-[34px] rounded-lg px-3 text-[13px]', tab === t.v ? 'bg-foreground text-background font-medium' : 'text-subtle-foreground hover:bg-muted')} onclick={() => (tab = t.v)}>{t.l} · {t.n}</button>
			{/each}
		</div>
		<div class="max-h-[62vh] overflow-auto">
			{#each rows as r (r.row_id)}
				{@const d = decisions[r.row_id]}
				{@const review = r.classification === 'NEEDS_REVIEW'}
				<!-- svelte-ignore a11y_click_events_have_key_events -->
				<!-- svelte-ignore a11y_no_static_element_interactions -->
				<div
					id={`row-${r.row_id}`}
					class={cn('border-border-soft flex flex-wrap items-center gap-x-3.5 gap-y-2 border-b px-4 py-2.5 md:grid md:grid-cols-[52px_minmax(140px,1fr)_minmax(170px,1.3fr)_92px_auto]', focused?.row_id === r.row_id ? 'bg-primary-tint' : review ? 'bg-warning-bg/50' : '', d.action === 'skip' && 'opacity-60')}
					onclick={() => (focusId = r.row_id)}
				>
					<span class="text-muted-foreground text-[13px] max-md:w-12">{formatDate(r.date).slice(0, 5)}</span>
					<div class="min-w-0 max-md:flex-[1_1_170px]">
						<div class="truncate text-sm font-medium">{d.payee_name || r.suggested_payee?.name || r.raw_description}</div>
						<div class="text-muted-foreground truncate font-mono text-[11px]">{r.raw_description}</div>
					</div>
					<div class="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 max-md:flex-[1_1_220px]">
						{#if r.classification === 'DUPLICATE' || review}
							<span class={cn('w-full truncate text-xs', review ? 'text-warning-foreground' : 'text-muted-foreground')} title={reasonText(r)}>{reasonText(r)}</span>
						{/if}
						{#if d.action === 'import' && r.classification !== 'DUPLICATE'}
							{#if d.category_id}
								<span class="border-primary-border bg-primary-tint text-positive inline-flex h-7 max-w-full items-center truncate rounded-lg border px-2.5 text-[13px] font-medium">{categoryName.get(d.category_id) ?? 'Catégorie'}</span>
								{#if why(r) && d.category_id === r.suggested_category_id}<span class="text-muted-foreground text-xs">{why(r)}</span>{/if}
							{:else}
								<span class="text-subtle-foreground inline-flex h-7 items-center rounded-lg border border-dashed border-input px-2.5 text-[13px]">Choisir une catégorie</span>
							{/if}
						{:else if r.excluded_by_rule}
							<span class="text-muted-foreground text-xs">{why(r)}</span>
						{/if}
					</div>
					<span class={cn('text-right text-sm font-semibold max-md:w-24', r.amount > 0 && 'text-positive')}>{formatCentimes(r.amount)}</span>
					<div role="radiogroup" aria-label={`Que faire de ${r.raw_description}`} class="bg-muted inline-flex gap-0.5 rounded-[9px] p-0.5">
						{#each actionsFor(r) as a (a.v)}
							<button type="button" role="radio" aria-checked={d.action === a.v} class={cn('h-[30px] rounded-[7px] px-2.5 text-xs', d.action === a.v ? 'bg-card text-foreground font-semibold shadow-xs' : 'text-muted-foreground')} onclick={(e) => { e.stopPropagation(); d.action = a.v; }}>{a.l}</button>
						{/each}
					</div>
				</div>
			{:else}
				<p class="text-muted-foreground py-10 text-center text-sm">Rien dans cette vue.</p>
			{/each}
		</div>
		<div class="bg-surface-2 flex flex-wrap items-center gap-x-4.5 gap-y-2.5 border-t px-4 py-3.5">
			<span class="text-subtle-foreground flex-[1_1_240px] text-[13px]"><strong>{tally.import}</strong> à importer · <strong>{tally.reconcile}</strong> fusionnée{tally.reconcile > 1 ? 's' : ''} · <strong>{tally.skip}</strong> ignorée{tally.skip > 1 ? 's' : ''}</span>
			<span class="text-muted-foreground hidden flex-wrap gap-x-3.5 gap-y-1 text-xs lg:flex">
				<span><kbd class={kbd}>J</kbd> <kbd class={kbd}>K</kbd> ligne</span>
				<span><kbd class={kbd}>I</kbd> <kbd class={kbd}>X</kbd> <kbd class={kbd}>F</kbd> importer / ignorer / fusionner</span>
			</span>
			<Button variant="outline" onclick={onCancel}>Abandonner</Button>
			<Button disabled={committing} onclick={onCommit}>{committing ? 'Validation…' : `Confirmer l’import (${tally.import + tally.reconcile})`}</Button>
		</div>
		{#if commitError}<p role="alert" class="text-destructive px-4 pb-3 text-sm">{commitError}</p>{/if}
	</section>

	{#if focused}
		{@const d = decisions[focused.row_id]}
		<aside aria-label="Détail de la ligne" class="bg-card flex min-w-0 flex-[1_1_320px] flex-col gap-4 rounded-2xl border p-5 lg:sticky lg:top-6">
			<div>
				<div class="text-muted-foreground text-xs">{formatDate(focused.date)} · {accountName} · {focused.classification === 'NEW' ? 'nouvelle' : focused.classification === 'DUPLICATE' ? 'doublon' : 'à vérifier'}</div>
				<div class={cn('mt-1.5 text-[32px] leading-none font-semibold tracking-tight', focused.amount > 0 && 'text-positive')}>{formatCentimes(focused.amount)}</div>
			</div>
			{#if focused.classification === 'NEEDS_REVIEW'}
				<p class="bg-warning-bg text-warning-foreground rounded-xl px-3 py-2.5 text-[13px]">{reasonText(focused)}. Fusionner enrichit la saisie existante (libellé et identifiant bancaires, statut rapproché) au lieu de créer un doublon.</p>
			{/if}
			<label class="flex flex-col gap-1.5 text-xs font-medium">
				Bénéficiaire
				<Input bind:value={d.payee_name} placeholder={focused.suggested_payee?.name ?? 'Nom du bénéficiaire'} />
				<span class="text-muted-foreground font-normal">Libellé bancaire <span class="font-mono">{focused.raw_description}</span>. Renommer ici apprend un alias.</span>
			</label>
			{#if d.action === 'import'}
				<div class="flex flex-col gap-1.5">
					<span class="text-subtle-foreground text-xs font-medium">Catégorie</span>
					<SearchSelect
						value={d.category_id}
						onValueChange={(v) => (d.category_id = v)}
						options={categoryOptions(categories, leavesFor(focused.amount))}
						placeholder="Choisir une catégorie"
						class="w-full"
					/>
					{#if why(focused)}<span class="text-muted-foreground text-xs">Suggérée par {why(focused)}</span>{/if}
				</div>
			{/if}
			{#if impact}
				<div class="bg-muted rounded-xl p-3">
					<div class="flex justify-between text-[13px]"><span class="text-subtle-foreground">{impact.name} après import</span><span><span class="text-muted-foreground line-through">{formatCentimes(impact.before)}</span> → <strong class={impact.after < 0 ? 'text-negative' : ''}>{formatCentimes(impact.after)}</strong></span></div>
					{#if impact.line > 0}
						{@const total = Math.max(1, impact.spent + impact.line + Math.max(0, impact.after))}
						<div class="mt-2.5 flex h-2 gap-0.5" role="img" aria-label={`Déjà dépensé ${formatCentimes(impact.spent)}, cette ligne ${formatCentimes(impact.line)}, restera ${formatCentimes(impact.after)}`}>
							<div class="bg-neutral-bar rounded-l" style={`flex: ${Math.max(0, impact.spent) / total} 1 0`}></div>
							<div class={impact.after < 0 ? 'bg-negative-strong' : 'bg-primary'} style={`flex: ${impact.line / total} 1 0`}></div>
							<div class="bg-track rounded-r" style={`flex: ${Math.max(0, impact.after) / total} 1 0`}></div>
						</div>
					{/if}
				</div>
			{/if}
			<div class="flex gap-2">
				<Button class="flex-[2]" onclick={() => { setAction(focused, actionsFor(focused)[0].v); move(1); }}>{actionsFor(focused)[0].l} &amp; suivante</Button>
				<Button variant="outline" class="flex-1" onclick={() => { setAction(focused, 'skip'); move(1); }}>Ignorer</Button>
			</div>
		</aside>
	{/if}
</div>
