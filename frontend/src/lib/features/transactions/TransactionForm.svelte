<script lang="ts">
	import * as Sheet from '#lib/components/ui/sheet/index.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import { Switch } from '#lib/components/ui/switch/index.js';
	import { Badge } from '#lib/components/ui/badge/index.js';
	import * as Select from '#lib/components/ui/select/index.js';
	import DatePicker from '#lib/components/DatePicker.svelte';
	import MoneyInput from '#lib/components/MoneyInput.svelte';
	import SearchSelect from '#lib/components/SearchSelect.svelte';
	import { categoryOptions } from '#lib/features/budget/category-options.js';
	import { defaults, superForm } from 'sveltekit-superforms';
	import { zod4 } from 'sveltekit-superforms/adapters';
	import {
		transactionFormSchema,
		transactionTypeLabels,
		transactionTypes
	} from './schema';
	import { api, errorMessage } from '#lib/api/client.js';
	import { parseAmountToCentimes } from '#lib/money.js';
	import { todayIso } from '#lib/date.js';
	import { cn } from '#lib/utils.js';
	import type { components } from '#lib/api/schema.js';
	import AttachmentsField from './AttachmentsField.svelte';
	import { transactionStatuses, transactionStatusLabels } from './schema';

	type TransactionRead = components['schemas']['TransactionRead'];
	type AccountRead = components['schemas']['AccountRead'];
	type CategoryRead = components['schemas']['CategoryRead'];
	type TagRead = components['schemas']['TagRead'];

	let {
		open = $bindable(false),
		transaction = null,
		defaultAccountId = null,
		accounts,
		categories,
		tags,
		payeeNameById,
		prefill = null,
		onSaved,
		onDelete = null,
		onDuplicate = null
	}: {
		open?: boolean;
		transaction?: TransactionRead | null;
		defaultAccountId?: string | null;
		accounts: AccountRead[];
		categories: CategoryRead[];
		tags: TagRead[];
		payeeNameById: Map<string, string>;
		/** Start a *new* transaction from an existing one (Dupliquer). */
		prefill?: TransactionRead | null;
		onSaved: (transaction: TransactionRead) => void;
		onDelete?: ((transaction: TransactionRead) => void) | null;
		onDuplicate?: ((transaction: TransactionRead) => void) | null;
	} = $props();

	// A close-locked (or hand-reconciled) row is read-only here: undo the
	// reconciliation first. Status alone stays editable for hand-reconciled
	// rows through the register's status chip.
	const locked = transaction?.status === 'RECONCILED';
	let status = $state<(typeof transactionStatuses)[number]>(transaction?.status ?? 'CLEARED');
	const bankLabel = $derived(
		transaction?.description &&
			transaction.payee_id &&
			transaction.description.localeCompare(payeeNameById.get(transaction.payee_id) ?? '', 'fr', { sensitivity: 'base' }) !== 0
			? transaction.description
			: null
	);

	// Type is immutable once created — mirrors the backend's TransactionUpdate,
	// which has no `type` field.
	const typeLocked = transaction !== null;

	// Tags created ad hoc from this form (via addTagByName) so they show up
	// as chips immediately, without waiting for the parent's next reference
	// reload.
	let localTags = $state<TagRead[]>(tags);
	let tagInput = $state('');
	let tagError = $state<string | null>(null);

	function unsignedAmount(cents: number): string {
		return (Math.abs(cents) / 100).toFixed(2).replace('.', ',');
	}

	const source = transaction ?? prefill;
	const initialData = source
		? {
				account_id: source.account_id,
				type: source.type as 'INCOME' | 'EXPENSE',
				date: transaction ? source.date : todayIso(),
				amount: unsignedAmount(source.amount),
				is_split: source.is_split,
				category_id: source.category_id ?? '',
				splits: source.splits.map((s) => ({
					category_id: s.category_id,
					amount: unsignedAmount(s.amount)
				})),
				payee_name: source.payee_id ? (payeeNameById.get(source.payee_id) ?? '') : '',
				note: source.note ?? '',
				tag_ids: source.tag_ids
			}
		: {
				account_id: defaultAccountId ?? '',
				type: 'EXPENSE' as const,
				date: todayIso(),
				amount: '',
				is_split: false,
				category_id: '',
				splits: [] as { category_id: string; amount: string }[],
				payee_name: '',
				note: '',
				tag_ids: [] as string[]
			};

	let serverError = $state<string | null>(null);

	const { form, errors, enhance, submitting } = superForm(
		defaults(initialData, zod4(transactionFormSchema)),
		{
			SPA: true,
			// This page also mounts TransferForm's independent superForm —
			// both are legitimately separate forms that never submit at once,
			// so the library's cross-form duplicate-id heuristic is a false
			// positive here.
			warnings: { duplicateId: false },
			validators: zod4(transactionFormSchema),
			async onUpdate({ form: submittedForm }) {
				if (!submittedForm.valid) return;
				serverError = null;

				const sign = submittedForm.data.type === 'EXPENSE' ? -1 : 1;
				const amount = sign * Math.abs(parseAmountToCentimes(submittedForm.data.amount)!);
				const splits = submittedForm.data.is_split
					? submittedForm.data.splits.map((s) => ({
							category_id: s.category_id,
							amount: sign * Math.abs(parseAmountToCentimes(s.amount)!)
						}))
					: null;
				const category_id = submittedForm.data.is_split
					? null
					: submittedForm.data.category_id || null;
				const payee_name = submittedForm.data.payee_name?.trim() || null;
				const note = submittedForm.data.note?.trim() || null;
				const tag_ids = submittedForm.data.tag_ids;

				const { data, error: apiError } = transaction
					? await api.PATCH('/api/v1/transactions/{transaction_id}', {
							params: { path: { transaction_id: transaction.id } },
							body: {
								account_id: submittedForm.data.account_id,
								date: submittedForm.data.date,
								amount,
								category_id,
								payee_name,
								note,
								splits,
								tag_ids,
								...(status !== transaction.status ? { status } : {})
							}
						})
					: await api.POST('/api/v1/transactions', {
							body: {
								account_id: submittedForm.data.account_id,
								date: submittedForm.data.date,
								amount,
								type: submittedForm.data.type,
								status,
								category_id,
								payee_name,
								note,
								splits,
								tag_ids
							}
						});

				if (apiError || !data) {
					serverError = errorMessage(apiError, "Impossible d'enregistrer la transaction.");
					return;
				}
				onSaved(data);
			}
		}
	);

	// Switching type in the create form invalidates the previously selected
	// category/splits (they belong to the other type's tree).
	let previousType = initialData.type;
	$effect(() => {
		if ($form.type !== previousType) {
			previousType = $form.type;
			$form.category_id = '';
			$form.is_split = false;
			$form.splits = [];
		}
	});

	const accountOptions = $derived(
		accounts.filter((a) => a.is_active || a.id === transaction?.account_id)
	);
	const leavesForType = $derived(
		categories.filter((c) => c.parent_id !== null && c.type === $form.type)
	);
	// Groups are selectable in their own right — not every group has
	// sub-categories under it, and money can be logged straight against one.
	const groupsForType = $derived(
		categories.filter((c) => c.parent_id === null && c.type === $form.type)
	);
	const categoryChoices = $derived(categoryOptions(categories, [...groupsForType, ...leavesForType]));

	function accountLabel(id: string): string {
		return accounts.find((a) => a.id === id)?.name ?? 'Choisir un compte';
	}

	function toggleSplit(next: boolean) {
		$form.is_split = next;
		if (next && $form.splits.length < 2) {
			$form.splits = [
				{ category_id: '', amount: '' },
				{ category_id: '', amount: '' }
			];
		}
		if (!next) {
			$form.splits = [];
		}
	}

	function addSplit() {
		$form.splits = [...$form.splits, { category_id: '', amount: '' }];
	}

	function removeSplit(index: number) {
		$form.splits = $form.splits.filter((_, i) => i !== index);
	}

	function toggleTag(id: string) {
		$form.tag_ids = $form.tag_ids.includes(id)
			? $form.tag_ids.filter((t) => t !== id)
			: [...$form.tag_ids, id];
	}

	// Create-or-reuse: reuse an existing tag by name (case-insensitive) rather
	// than creating a duplicate; otherwise create it via the existing POST
	// /tags endpoint and select it immediately.
	async function addTagByName(name: string) {
		const trimmed = name.trim();
		if (!trimmed) return;
		tagError = null;
		const existing = localTags.find((t) => t.name.toLowerCase() === trimmed.toLowerCase());
		if (existing) {
			if (!$form.tag_ids.includes(existing.id)) $form.tag_ids = [...$form.tag_ids, existing.id];
			tagInput = '';
			return;
		}
		const { data, error: apiError } = await api.POST('/api/v1/tags', { body: { name: trimmed } });
		if (apiError || !data) {
			tagError = errorMessage(apiError, 'Impossible de créer ce tag.');
			return;
		}
		localTags = [...localTags, data];
		$form.tag_ids = [...$form.tag_ids, data.id];
		tagInput = '';
	}

	function onTagInputKeydown(event: KeyboardEvent) {
		if (event.key === 'Enter') {
			event.preventDefault();
			addTagByName(tagInput);
		}
	}
</script>

<Sheet.Root bind:open>
	<Sheet.Content class="flex w-full flex-col gap-0 p-0 data-[side=right]:w-full data-[side=right]:sm:max-w-lg">
		<form method="POST" use:enhance class="flex flex-1 flex-col overflow-hidden">
			<Sheet.Header>
				<Sheet.Title>{transaction ? 'Modifier la transaction' : 'Nouvelle transaction'}</Sheet.Title>
				<Sheet.Description>
					{transaction
						? locked
							? 'Rapprochée : verrouillée. Annulez le rapprochement du compte pour la modifier.'
							: 'Les changements recalculent aussitôt les soldes et les enveloppes.'
						: 'Un revenu ou une dépense, ventilée si besoin entre plusieurs catégories.'}
				</Sheet.Description>
			</Sheet.Header>

			<div class="flex flex-1 flex-col gap-4 overflow-y-auto p-4">
				<div class="flex flex-col gap-1.5">
					<Label>Type</Label>
					{#if typeLocked}
						<p class="text-sm">{transactionTypeLabels[$form.type]}</p>
					{:else}
						<div class="bg-muted flex gap-1 rounded-lg p-1">
							{#each transactionTypes as type (type)}
								<button
									type="button"
									onclick={() => ($form.type = type)}
									class={cn(
										'flex-1 rounded-md px-3 py-1.5 text-sm font-medium transition-colors',
										$form.type === type
											? 'bg-background text-foreground shadow-sm'
											: 'text-muted-foreground hover:text-foreground'
									)}
								>
									{transactionTypeLabels[type]}
								</button>
							{/each}
						</div>
					{/if}
				</div>

				<div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
					<div class="flex flex-col gap-1.5">
						<Label for="transaction-account">Compte</Label>
						<Select.Root type="single" bind:value={$form.account_id}>
							<Select.Trigger id="transaction-account" class="w-full">{accountLabel($form.account_id)}</Select.Trigger>
							<Select.Content class="max-h-60">
								{#each accountOptions as account (account.id)}
									<Select.Item value={account.id} label={account.name} />
								{/each}
							</Select.Content>
						</Select.Root>
						{#if $errors.account_id}<p class="text-destructive text-sm">{$errors.account_id}</p>{/if}
					</div>
					<div class="flex flex-col gap-1.5">
						<Label for="transaction-date">Date</Label>
						<DatePicker id="transaction-date" bind:value={$form.date} />
						{#if $errors.date}<p class="text-destructive text-sm">{$errors.date}</p>{/if}
					</div>
				</div>

				<div class="flex flex-col gap-1.5">
					<Label for="transaction-amount">Montant</Label>
					<MoneyInput id="transaction-amount" bind:value={$form.amount} placeholder="0,00" class="h-14 text-2xl font-semibold" />
					{#if $errors.amount}<p class="text-destructive text-sm">{$errors.amount}</p>{/if}
				</div>

				<div class="flex items-center justify-between">
					<Label for="transaction-split">Diviser entre plusieurs catégories</Label>
					<Switch id="transaction-split" checked={$form.is_split} onCheckedChange={toggleSplit} />
				</div>

				{#if $form.is_split}
					<div class="flex flex-col gap-2">
						{#each $form.splits as _, i (i)}
							<div class="flex items-end gap-2">
								<div class="flex flex-1 flex-col gap-1.5">
									<Label>Catégorie</Label>
									<SearchSelect
										bind:value={$form.splits[i].category_id}
										options={categoryChoices}
										placeholder="Choisir une catégorie"
										class="w-full"
									/>
									{#if groupsForType.length === 0}
										<p class="text-muted-foreground text-xs">
											Aucune catégorie {transactionTypeLabels[$form.type].toLowerCase()} — créez-en une
											dans <a href="/budget/categories" class="underline">Catégories</a>.
										</p>
									{/if}
								</div>
								<div class="flex w-28 flex-col gap-1.5">
									<Label>Montant</Label>
									<MoneyInput bind:value={$form.splits[i].amount} placeholder="0,00" />
								</div>
								<Button
									type="button"
									variant="ghost"
									size="icon"
									onclick={() => removeSplit(i)}
									aria-label="Supprimer la ligne"
								>
									×
								</Button>
							</div>
						{/each}
						{#if $errors.splits?._errors}
							<p class="text-destructive text-sm">{$errors.splits._errors[0]}</p>
						{/if}
						<div class="flex items-center justify-between">
							<Button type="button" variant="outline" size="sm" onclick={addSplit}>+ Ligne</Button>
							{#if $form.amount}
								{@const remaining = (parseAmountToCentimes($form.amount) ?? 0) - $form.splits.reduce((sum, s) => sum + (parseAmountToCentimes(s.amount) ?? 0), 0)}
								<div
									class={cn(
										'flex items-center gap-2 rounded-md px-2.5 py-1 text-sm',
										remaining === 0 ? 'bg-positive/10 text-positive' : 'bg-primary/10 text-primary'
									)}
								>
									<span class="font-medium">{remaining === 0 ? 'Le total correspond' : 'Reste à ventiler'}</span>
									<span class="font-semibold">{(remaining / 100).toFixed(2).replace('.', ',')}</span>
								</div>
							{/if}
						</div>
					</div>
				{:else}
					<div class="flex flex-col gap-1.5">
						<Label for="transaction-category">Catégorie</Label>
						<SearchSelect
							id="transaction-category"
							bind:value={$form.category_id}
							options={categoryChoices}
							placeholder="Choisir une catégorie"
							class="w-full"
						/>
						{#if $errors.category_id}<p class="text-destructive text-sm">{$errors.category_id}</p>{/if}
						{#if groupsForType.length === 0}
							<p class="text-muted-foreground text-xs">
								Aucune catégorie {transactionTypeLabels[$form.type].toLowerCase()} — créez-en une dans
								<a href="/budget/categories" class="underline">Catégories</a>.
							</p>
						{/if}
					</div>
				{/if}

				<div class="flex flex-col gap-1.5">
					<Label for="transaction-payee">Bénéficiaire (optionnel)</Label>
					<Input id="transaction-payee" list="payee-options" bind:value={$form.payee_name} />
					<datalist id="payee-options">
						{#each [...new Set(payeeNameById.values())] as name (name)}
							<option value={name}></option>
						{/each}
					</datalist>
				</div>

				<div class="flex flex-col gap-1.5">
					<Label for="transaction-note">Note (optionnel)</Label>
					<Input id="transaction-note" bind:value={$form.note} />
				</div>

				<div class="flex flex-col gap-1.5">
					<Label>Tags</Label>
					<div class="flex flex-wrap items-center gap-2 rounded-md border p-2">
						{#each localTags as tag (tag.id)}
							<button type="button" onclick={() => toggleTag(tag.id)}>
								<Badge variant={$form.tag_ids.includes(tag.id) ? 'default' : 'outline'}>
									{tag.name}
								</Badge>
							</button>
						{/each}
						<input
							bind:value={tagInput}
							onkeydown={onTagInputKeydown}
							placeholder="Ajouter un tag…"
							class="text-foreground placeholder:text-muted-foreground min-w-24 flex-1 border-none bg-transparent text-sm outline-none"
						/>
					</div>
					{#if tagError}<p class="text-destructive text-sm">{tagError}</p>{/if}
				</div>

				<div class="flex flex-col gap-1.5">
					<span class="text-subtle-foreground text-xs font-medium">Statut</span>
					<div role="radiogroup" aria-label="Statut" class="grid grid-cols-3 gap-1.5">
						{#each transactionStatuses as st (st)}
							<button
								type="button"
								role="radio"
								aria-checked={status === st}
								disabled={locked}
								class={cn('h-10 rounded-[10px] border text-[13px]', status === st ? 'border-foreground border-2 font-semibold' : 'border-input')}
								onclick={() => (status = st)}>{transactionStatusLabels[st]}</button
							>
						{/each}
					</div>
				</div>

				{#if transaction}
					<AttachmentsField transactionId={transaction.id} />
				{/if}

				{#if bankLabel}
					<div class="bg-surface-2 border-border-soft flex flex-col gap-1.5 rounded-[10px] border p-3">
						<span class="text-subtle-foreground text-xs font-medium">Libellé bancaire d’origine</span>
						<span class="font-mono text-xs break-all">{bankLabel}</span>
						<a href={`/rules?from=${encodeURIComponent(bankLabel)}`} class="text-positive text-[13px] hover:underline">Créer une règle à partir de ce libellé</a>
					</div>
				{/if}

				{#if serverError}<p role="alert" class="text-destructive text-sm">{serverError}</p>{/if}
			</div>

			<Sheet.Footer class="flex-row items-center gap-2 border-t">
				{#if transaction && onDelete && !locked}
					<Button type="button" variant="destructive" onclick={() => onDelete(transaction)}>Supprimer</Button>
				{/if}
				{#if transaction && onDuplicate}
					<Button type="button" variant="outline" onclick={() => onDuplicate(transaction)}>Dupliquer</Button>
				{/if}
				<span class="flex-1"></span>
				<Button type="button" variant="outline" onclick={() => (open = false)}>Annuler</Button>
				<Button type="submit" disabled={$submitting || locked}>
					{$submitting ? 'Enregistrement…' : 'Enregistrer'}
				</Button>
			</Sheet.Footer>
		</form>
	</Sheet.Content>
</Sheet.Root>
