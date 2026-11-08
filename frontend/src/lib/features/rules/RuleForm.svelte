<script lang="ts">
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import { Switch } from '#lib/components/ui/switch/index.js';
	import * as Select from '#lib/components/ui/select/index.js';
	import SearchSelect from '#lib/components/SearchSelect.svelte';
	import { categoryOptions } from '#lib/features/budget/category-options.js';
	import MoneyInput from '#lib/components/MoneyInput.svelte';
	import { api, errorMessage } from '#lib/api/client.js';
	import { formatCentimes, parseAmountToCentimes } from '#lib/money.js';
	import { formatDate } from '#lib/date.js';
	import {
		emptyCondition,
		operatorsFor,
		ruleFieldLabels,
		ruleFields,
		ruleOperatorLabels,
		type ConditionDraft,
		type RuleField,
		type RuleOperator
	} from './schema';
	import type { components } from '#lib/api/schema.js';
	import Trash2 from '@lucide/svelte/icons/trash-2';

	type RuleRead = components['schemas']['RuleRead'];
	type CategoryRead = components['schemas']['CategoryRead'];
	type PayeeRead = components['schemas']['PayeeRead'];
	type TagRead = components['schemas']['TagRead'];

	const NONE = '__none__';

	let {
		open = $bindable(false),
		rule = null,
		categories,
		payees,
		tags,
		seedDescription = null,
		onSaved
	}: {
		open?: boolean;
		rule?: RuleRead | null;
		categories: CategoryRead[];
		payees: PayeeRead[];
		tags: TagRead[];
		/** A bank label to start a new rule from (the transaction sheet's link). */
		seedDescription?: string | null;
		onSaved: () => void;
	} = $props();

	function centimesToText(cents: number | null | undefined): string {
		return cents === null || cents === undefined ? '' : (cents / 100).toFixed(2).replace('.', ',');
	}

	function draftsFrom(source: RuleRead | null): ConditionDraft[] {
		if (!source || source.conditions.length === 0) return [emptyCondition()];
		return source.conditions.map((c) => ({
			field: c.field as RuleField,
			op: c.op as RuleOperator,
			value:
				c.field === 'AMOUNT'
					? centimesToText(typeof c.value === 'number' ? c.value : null)
					: String(c.value ?? ''),
			amount_min: centimesToText(c.amount_min),
			amount_max: centimesToText(c.amount_max)
		}));
	}

	let name = $state(rule?.name ?? '');
	let priority = $state(rule?.priority ?? 0);
	let isActive = $state(rule?.is_active ?? true);
	let conditions = $state<ConditionDraft[]>(
		!rule && seedDescription
			? [{ ...emptyCondition(), field: 'DESCRIPTION' as RuleField, op: 'CONTAINS' as RuleOperator, value: seedDescription }]
			: draftsFrom(rule)
	);

	// RULE-1 — what the conditions would catch in the existing ledger, before
	// saving: the same rules engine, read-only.
	let preview = $state<{ match_count: number; sample: { id: string; date: string; amount: number; description: string | null }[] } | null>(null);
	let previewTimer: ReturnType<typeof setTimeout> | undefined;
	$effect(() => {
		const built = buildConditions();
		clearTimeout(previewTimer);
		if (!open || !built) {
			preview = null;
			return;
		}
		previewTimer = setTimeout(async () => {
			const { data } = await api.POST('/api/v1/rules/preview', { body: { conditions: built } as never });
			preview = data ?? null;
		}, 300);
	});
	let setCategoryId = $state(rule?.actions.set_category_id ?? NONE);
	let setPayeeId = $state(rule?.actions.set_payee_id ?? NONE);
	let addTagIds = $state<string[]>(rule?.actions.add_tag_ids ?? []);
	let exclude = $state(rule?.actions.exclude ?? false);

	let saving = $state(false);
	let serverError = $state<string | null>(null);

	const leafCategories = $derived(categories.filter((c) => c.parent_id !== null));

	function addCondition() {
		conditions = [...conditions, emptyCondition()];
	}

	function removeCondition(index: number) {
		conditions = conditions.filter((_, i) => i !== index);
	}

	function onFieldChange(index: number, field: RuleField) {
		const allowed = operatorsFor(field);
		const current = conditions[index];
		// Switching to AMOUNT can strand an operator the server would reject
		// (CONTAINS on a number), so snap to the first legal one.
		conditions[index] = {
			...current,
			field,
			op: allowed.includes(current.op) ? current.op : allowed[0]
		};
	}

	function buildConditions(): unknown[] | null {
		const built: unknown[] = [];
		for (const condition of conditions) {
			if (condition.field === 'AMOUNT') {
				if (condition.op === 'EQUALS') {
					const cents = parseAmountToCentimes(condition.value);
					if (cents === null) return null;
					built.push({ field: 'AMOUNT', op: 'EQUALS', value: cents });
				} else {
					const min = condition.amount_min ? parseAmountToCentimes(condition.amount_min) : null;
					const max = condition.amount_max ? parseAmountToCentimes(condition.amount_max) : null;
					if (min === null && max === null) return null;
					built.push({ field: 'AMOUNT', op: 'RANGE', amount_min: min, amount_max: max });
				}
			} else {
				if (!condition.value.trim()) return null;
				built.push({ field: condition.field, op: condition.op, value: condition.value });
			}
		}
		return built.length > 0 ? built : null;
	}

	async function save() {
		serverError = null;
		const built = buildConditions();
		if (built === null) {
			serverError = 'Chaque condition doit être complète.';
			return;
		}

		const actions = {
			set_category_id: setCategoryId === NONE ? null : setCategoryId,
			set_payee_id: setPayeeId === NONE ? null : setPayeeId,
			add_tag_ids: addTagIds,
			exclude
		};
		if (!actions.set_category_id && !actions.set_payee_id && addTagIds.length === 0 && !exclude) {
			serverError = 'Une règle doit faire quelque chose : catégorie, bénéficiaire, étiquette ou exclusion.';
			return;
		}

		saving = true;
		const body = {
			name: name || null,
			priority,
			is_active: isActive,
			conditions: built,
			actions
		};
		const { error: apiError } = rule
			? await api.PATCH('/api/v1/rules/{rule_id}', {
					params: { path: { rule_id: rule.id } },
					body: body as never
				})
			: await api.POST('/api/v1/rules', { body: body as never });
		saving = false;

		if (apiError) {
			serverError = errorMessage(apiError, "Impossible d'enregistrer la règle.");
			return;
		}
		onSaved();
	}

	function toggleTag(tagId: string, checked: boolean) {
		addTagIds = checked ? [...addTagIds, tagId] : addTagIds.filter((t) => t !== tagId);
	}
</script>

<Dialog.Root bind:open>
	<Dialog.Content class="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
		<Dialog.Header>
			<Dialog.Title>{rule ? 'Modifier la règle' : 'Nouvelle règle'}</Dialog.Title>
			<Dialog.Description>
				Toutes les conditions doivent être vraies. La première règle qui correspond gagne — les
				règles de plus faible priorité passent en premier.
			</Dialog.Description>
		</Dialog.Header>

		<div class="flex flex-col gap-4">
			<div class="grid grid-cols-1 gap-4 sm:grid-cols-[1fr_auto]">
				<div class="flex flex-col gap-1.5">
					<Label for="rule-name">Nom (optionnel)</Label>
					<Input id="rule-name" bind:value={name} placeholder="Courses Leclerc" />
				</div>
				<div class="flex flex-col gap-1.5">
					<Label for="rule-priority">Priorité</Label>
					<Input id="rule-priority" type="number" min="0" class="w-24" bind:value={priority} />
				</div>
			</div>

			<div class="border-border flex flex-col gap-3 rounded-lg border p-3">
				<h3 class="text-muted-foreground text-xs font-medium uppercase">Si</h3>
				{#each conditions as condition, index (index)}
					<div class="flex flex-wrap items-end gap-2">
						<div class="flex flex-col gap-1.5">
							<span class="text-muted-foreground text-xs">Champ</span>
							<Select.Root
								type="single"
								value={condition.field}
								onValueChange={(v) => onFieldChange(index, v as RuleField)}
							>
								<Select.Trigger class="w-36">{ruleFieldLabels[condition.field]}</Select.Trigger>
								<Select.Content>
									{#each ruleFields as field (field)}
										<Select.Item value={field} label={ruleFieldLabels[field]} />
									{/each}
								</Select.Content>
							</Select.Root>
						</div>

						<div class="flex flex-col gap-1.5">
							<span class="text-muted-foreground text-xs">Opérateur</span>
							<Select.Root type="single" bind:value={conditions[index].op}>
								<Select.Trigger class="w-44">
									{ruleOperatorLabels[condition.op]}
								</Select.Trigger>
								<Select.Content>
									{#each operatorsFor(condition.field) as op (op)}
										<Select.Item value={op} label={ruleOperatorLabels[op]} />
									{/each}
								</Select.Content>
							</Select.Root>
						</div>

						{#if condition.field === 'AMOUNT' && condition.op === 'RANGE'}
							<div class="flex flex-col gap-1.5">
								<span class="text-muted-foreground text-xs">Min</span>
								<MoneyInput bind:value={conditions[index].amount_min} placeholder="-50,00" />
							</div>
							<div class="flex flex-col gap-1.5">
								<span class="text-muted-foreground text-xs">Max</span>
								<MoneyInput bind:value={conditions[index].amount_max} placeholder="-10,00" />
							</div>
						{:else if condition.field === 'AMOUNT'}
							<div class="flex flex-col gap-1.5">
								<span class="text-muted-foreground text-xs">Montant</span>
								<MoneyInput bind:value={conditions[index].value} placeholder="-45,99" />
							</div>
						{:else}
							<div class="flex min-w-40 flex-1 flex-col gap-1.5">
								<span class="text-muted-foreground text-xs">Valeur</span>
								<Input bind:value={conditions[index].value} placeholder="LECLERC" />
							</div>
						{/if}

						{#if conditions.length > 1}
							<Button
								variant="ghost"
								size="icon-sm"
								aria-label="Supprimer la condition"
								onclick={() => removeCondition(index)}
							>
								<Trash2 />
							</Button>
						{/if}
					</div>
				{/each}
				<Button variant="ghost" size="sm" class="self-start" onclick={addCondition}>
					+ Ajouter une condition
				</Button>
				<p class="text-muted-foreground text-xs">
					La comparaison ignore la casse, les accents et les numéros de carte : « leclerc »
					correspond à « CB LECLERC 4412 LYON ».
				</p>
			</div>

			<div class="border-border flex flex-col gap-3 rounded-lg border p-3">
				<h3 class="text-muted-foreground text-xs font-medium uppercase">Alors</h3>

				<div class="flex flex-col gap-1.5">
					<Label>Catégorie</Label>
					<SearchSelect
						bind:value={setCategoryId}
						options={[{ value: NONE, label: 'Ne pas changer' }, ...categoryOptions(categories, leafCategories)]}
						class="w-full"
					/>
				</div>

				<div class="flex flex-col gap-1.5">
					<Label>Bénéficiaire</Label>
					<SearchSelect
						bind:value={setPayeeId}
						options={[{ value: NONE, label: 'Ne pas changer' }, ...payees.map((p) => ({ value: p.id, label: p.name }))]}
						class="w-full"
					/>
				</div>

				{#if tags.length > 0}
					<div class="flex flex-col gap-1.5">
						<Label>Étiquettes</Label>
						<div class="flex flex-wrap gap-3">
							{#each tags as tag (tag.id)}
								<label class="flex items-center gap-1.5 text-sm">
									<input
										type="checkbox"
										checked={addTagIds.includes(tag.id)}
										onchange={(e) => toggleTag(tag.id, e.currentTarget.checked)}
									/>
									{tag.name}
								</label>
							{/each}
						</div>
					</div>
				{/if}

				<div class="flex items-start justify-between gap-4">
					<div class="flex flex-col gap-0.5">
						<Label for="rule-exclude">Ignorer à l'import</Label>
						<span class="text-muted-foreground text-xs">
							La ligne est proposée décochée dans l'aperçu d'import. Vous pouvez toujours la
							réintégrer ligne par ligne.
						</span>
					</div>
					<Switch id="rule-exclude" bind:checked={exclude} />
				</div>
			</div>

			<div class="flex items-center justify-between">
				<Label for="rule-active">Règle active</Label>
				<Switch id="rule-active" bind:checked={isActive} />
			</div>

			{#if preview}
				<div class="bg-muted rounded-xl p-3 text-[13px]">
					<div class="mb-1 font-semibold">
						{preview.match_count === 0 ? 'Ne correspond à aucune transaction existante' : `Correspond à ${preview.match_count} transaction${preview.match_count > 1 ? 's' : ''} existante${preview.match_count > 1 ? 's' : ''}`}
					</div>
					{#each preview.sample.slice(0, 3) as t (t.id)}
						<div class="text-subtle-foreground flex justify-between gap-3 py-0.5"><span class="truncate">{formatDate(t.date)} · {t.description ?? '—'}</span><span>{formatCentimes(t.amount)}</span></div>
					{/each}
					{#if preview.match_count > 3}<div class="text-muted-foreground pt-0.5">et {preview.match_count - 3} autres</div>{/if}
				</div>
			{/if}

			{#if serverError}<p role="alert" class="text-destructive text-sm">{serverError}</p>{/if}
		</div>

		<Dialog.Footer>
			<Button type="button" variant="outline" onclick={() => (open = false)}>Annuler</Button>
			<Button type="button" disabled={saving} onclick={save}>
				{saving ? 'Enregistrement…' : 'Enregistrer'}
			</Button>
		</Dialog.Footer>
	</Dialog.Content>
</Dialog.Root>
