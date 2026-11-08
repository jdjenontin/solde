<script lang="ts">
	import { onMount } from 'svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Badge } from '#lib/components/ui/badge/index.js';
	import * as Card from '#lib/components/ui/card/index.js';
	import * as AlertDialog from '#lib/components/ui/alert-dialog/index.js';
	import RuleForm from '#lib/features/rules/RuleForm.svelte';
	import { ruleFieldLabels, ruleOperatorLabels, type RuleField, type RuleOperator } from '#lib/features/rules/schema.js';
	import { api, errorMessage } from '#lib/api/client.js';
	import { formatCentimes } from '#lib/money.js';
	import type { components } from '#lib/api/schema.js';
	import Plus from '@lucide/svelte/icons/plus';
	import { page } from '$app/state';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import { transactionTabs } from '#lib/features/transactions/tabs.js';

	type RuleRead = components['schemas']['RuleRead'];
	type RuleCondition = components['schemas']['RuleCondition'];
	type CategoryRead = components['schemas']['CategoryRead'];
	type PayeeRead = components['schemas']['PayeeRead'];
	type TagRead = components['schemas']['TagRead'];
	type RuleApplyResult = components['schemas']['RuleApplyResult'];

	let rules = $state<RuleRead[]>([]);
	let categories = $state<CategoryRead[]>([]);
	let payees = $state<PayeeRead[]>([]);
	let tags = $state<TagRead[]>([]);
	let loading = $state(true);
	let error = $state<string | null>(null);

	let dialogOpen = $state(false);
	let dialogKey = $state(0);
	let editing = $state<RuleRead | null>(null);
	let seedDescription = $state<string | null>(null);

	let confirmDeleteOpen = $state(false);
	let deleting = $state<RuleRead | null>(null);

	let applyPreview = $state<RuleApplyResult | null>(null);
	let applying = $state(false);

	const categoryNameById = $derived(new Map(categories.map((c) => [c.id, c.name])));
	const payeeNameById = $derived(new Map(payees.map((p) => [p.id, p.name])));
	const tagNameById = $derived(new Map(tags.map((t) => [t.id, t.name])));

	async function loadAll() {
		const [rulesRes, categoriesRes, payeesRes, tagsRes] = await Promise.all([
			api.GET('/api/v1/rules'),
			api.GET('/api/v1/categories', { params: { query: { include_archived: false } } }),
			api.GET('/api/v1/payees', { params: { query: {} } }),
			api.GET('/api/v1/tags', { params: { query: {} } })
		]);
		// `GET /rules` takes no parameters, so FastAPI documents no error
		// response and the generated `error` is typed `never` — a missing body
		// is the only signal available here.
		if (!rulesRes.data) {
			error = 'Impossible de charger les règles.';
		}
		rules = rulesRes.data ?? [];
		categories = categoriesRes.data ?? [];
		payees = payeesRes.data ?? [];
		tags = tagsRes.data ?? [];
	}

	onMount(async () => {
		loading = true;
		await loadAll();
		loading = false;
		// "Créer une règle à partir de ce libellé" from the transaction sheet.
		const from = page.url.searchParams.get('from');
		if (from) {
			seedDescription = from;
			openCreate();
		}
	});

	function describeCondition(condition: RuleCondition): string {
		const field = ruleFieldLabels[condition.field as RuleField];
		const op = ruleOperatorLabels[condition.op as RuleOperator];
		if (condition.field === 'AMOUNT') {
			if (condition.op === 'RANGE') {
				const min = condition.amount_min;
				const max = condition.amount_max;
				if (min !== null && min !== undefined && max !== null && max !== undefined) {
					return `${field} ${op} ${formatCentimes(min)} et ${formatCentimes(max)}`;
				}
				if (min !== null && min !== undefined) return `${field} ≥ ${formatCentimes(min)}`;
				return `${field} ≤ ${formatCentimes(max as number)}`;
			}
			return `${field} ${op} ${formatCentimes(condition.value as number)}`;
		}
		return `${field} ${op} « ${condition.value} »`;
	}

	function describeActions(rule: RuleRead): string[] {
		const parts: string[] = [];
		if (rule.actions.set_category_id) {
			parts.push(`catégorie → ${categoryNameById.get(rule.actions.set_category_id) ?? '?'}`);
		}
		if (rule.actions.set_payee_id) {
			parts.push(`bénéficiaire → ${payeeNameById.get(rule.actions.set_payee_id) ?? '?'}`);
		}
		const ruleTagIds = rule.actions.add_tag_ids ?? [];
		if (ruleTagIds.length > 0) {
			const names = ruleTagIds.map((t) => tagNameById.get(t) ?? '?');
			parts.push(`étiquettes → ${names.join(', ')}`);
		}
		if (rule.actions.exclude) parts.push("ignorer à l'import");
		return parts;
	}

	function openCreate() {
		editing = null;
		dialogKey++;
		dialogOpen = true;
	}

	function openEdit(rule: RuleRead) {
		seedDescription = null;
		editing = rule;
		dialogKey++;
		dialogOpen = true;
	}

	async function handleSaved() {
		dialogOpen = false;
		await loadAll();
	}

	async function toggleActive(rule: RuleRead) {
		const { error: apiError } = await api.PATCH('/api/v1/rules/{rule_id}', {
			params: { path: { rule_id: rule.id } },
			body: { is_active: !rule.is_active }
		});
		if (apiError) {
			error = errorMessage(apiError, 'Impossible de mettre à jour la règle.');
			return;
		}
		await loadAll();
	}

	function requestDelete(rule: RuleRead) {
		deleting = rule;
		confirmDeleteOpen = true;
	}

	async function runDelete() {
		if (!deleting) return;
		const { error: apiError } = await api.DELETE('/api/v1/rules/{rule_id}', {
			params: { path: { rule_id: deleting.id } }
		});
		if (apiError) error = errorMessage(apiError, 'Impossible de supprimer la règle.');
		confirmDeleteOpen = false;
		deleting = null;
		await loadAll();
	}

	/** Two-step by design: rewriting history is never one click away. */
	async function previewApply() {
		applying = true;
		error = null;
		const { data, error: apiError } = await api.POST('/api/v1/rules/apply', {
			body: { dry_run: true, only_uncategorised: true }
		});
		applying = false;
		if (apiError) {
			error = errorMessage(apiError, "Impossible de simuler l'application.");
			return;
		}
		applyPreview = data ?? null;
	}

	async function confirmApply() {
		applying = true;
		const { data, error: apiError } = await api.POST('/api/v1/rules/apply', {
			body: { dry_run: false, only_uncategorised: true }
		});
		applying = false;
		if (apiError) {
			error = errorMessage(apiError, "Impossible d'appliquer les règles.");
			return;
		}
		applyPreview = null;
		error = null;
		appliedCount = data?.changed ?? 0;
	}

	let appliedCount = $state<number | null>(null);
</script>

<div class="flex flex-col gap-5">
	<PageHeader title="Règles" tabs={transactionTabs}>
		{#snippet actions()}
			<Button variant="inverse" onclick={openCreate}><Plus class="size-4" />Nouvelle règle</Button>
		{/snippet}
	</PageHeader>

	{#if error}<p role="alert" class="text-destructive text-sm">{error}</p>{/if}

	{#if loading}
		<div class="bg-card h-48 animate-pulse rounded-2xl border" aria-hidden="true"></div>
	{:else}
		<Card.Root>
			<Card.Header>
				<Card.Title>Appliquer aux transactions existantes</Card.Title>
				<Card.Description>
					Les règles s'appliquent automatiquement à l'import et à la saisie. Cette action les
					applique rétroactivement, uniquement aux transactions sans catégorie.
				</Card.Description>
			</Card.Header>
			<Card.Content class="flex flex-col gap-3">
				{#if appliedCount !== null}
					<p class="text-sm">
						{appliedCount} transaction{appliedCount > 1 ? 's' : ''} mise{appliedCount > 1 ? 's' : ''} à
						jour.
					</p>
				{/if}
				{#if applyPreview}
					<p class="text-sm">
						{applyPreview.examined} transaction{applyPreview.examined > 1 ? 's' : ''} examinée{applyPreview.examined >
						1
							? 's'
							: ''}, <span class="font-medium">{applyPreview.changed}</span> seraient modifiées.
					</p>
					<div class="flex gap-2">
						<Button size="sm" disabled={applying || applyPreview.changed === 0} onclick={confirmApply}>
							Appliquer
						</Button>
						<Button size="sm" variant="outline" onclick={() => (applyPreview = null)}>Annuler</Button>
					</div>
				{:else}
					<Button
						size="sm"
						variant="outline"
						class="self-start"
						disabled={applying || rules.length === 0}
						onclick={previewApply}
					>
						{applying ? 'Simulation…' : 'Simuler'}
					</Button>
				{/if}
			</Card.Content>
		</Card.Root>

		<Card.Root>
			<Card.Header>
				<Card.Title>Mes règles</Card.Title>
				<Card.Description>
					Évaluées de haut en bas ; la première qui correspond gagne.
				</Card.Description>
			</Card.Header>
			<Card.Content class="flex flex-col gap-2">
				{#if rules.length === 0}
					<p class="text-muted-foreground text-sm">
						Aucune règle. Créez-en une pour catégoriser automatiquement vos dépenses récurrentes.
					</p>
				{:else}
					{#each rules as rule (rule.id)}
						<div
							class="flex flex-wrap items-start justify-between gap-3 border-b pb-3 last:border-0 last:pb-0"
							class:opacity-60={!rule.is_active}
						>
							<div class="flex min-w-0 flex-col gap-1">
								<div class="flex items-center gap-2">
									<span class="bg-accent grid size-6 place-items-center rounded-md text-xs font-semibold">{rule.priority}</span>
									<span class="font-medium">{rule.name ?? 'Règle sans nom'}</span>
									{#if !rule.is_active}<Badge variant="outline">Inactive</Badge>{/if}
									{#if rule.match_count != null}<span class="text-muted-foreground text-xs">· {rule.match_count} transaction{rule.match_count > 1 ? 's' : ''}</span>{/if}
								</div>
								<span class="text-muted-foreground text-xs">
									Si {rule.conditions.map(describeCondition).join(' et ')}
								</span>
								<span class="text-muted-foreground text-xs">
									Alors {describeActions(rule).join(' · ')}
								</span>
							</div>
							<div class="flex items-center gap-2">
								<Button variant="ghost" size="sm" onclick={() => toggleActive(rule)}>
									{rule.is_active ? 'Désactiver' : 'Activer'}
								</Button>
								<Button variant="ghost" size="sm" onclick={() => openEdit(rule)}>Modifier</Button>
								<Button variant="ghost" size="sm" onclick={() => requestDelete(rule)}>
									Supprimer
								</Button>
							</div>
						</div>
					{/each}
				{/if}
			</Card.Content>
		</Card.Root>
	{/if}
</div>

{#key dialogKey}
	<RuleForm
		bind:open={dialogOpen}
		rule={editing}
		{categories}
		{payees}
		{tags}
		{seedDescription}
		onSaved={handleSaved}
	/>
{/key}

<AlertDialog.Root bind:open={confirmDeleteOpen}>
	<AlertDialog.Content>
		<AlertDialog.Header>
			<AlertDialog.Title>Supprimer cette règle ?</AlertDialog.Title>
			<AlertDialog.Description>
				Les transactions déjà catégorisées par cette règle ne changent pas.
			</AlertDialog.Description>
		</AlertDialog.Header>
		<AlertDialog.Footer>
			<AlertDialog.Cancel>Annuler</AlertDialog.Cancel>
			<AlertDialog.Action onclick={runDelete}>Supprimer</AlertDialog.Action>
		</AlertDialog.Footer>
	</AlertDialog.Content>
</AlertDialog.Root>
