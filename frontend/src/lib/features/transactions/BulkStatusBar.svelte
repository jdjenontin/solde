<script lang="ts">
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Popover from '#lib/components/ui/popover/index.js';
	import SearchSelect from '#lib/components/SearchSelect.svelte';
	import { categoryOptions } from '#lib/features/budget/category-options.js';
	import { formatCentimes } from '#lib/money.js';
	import { transactionStatuses, transactionStatusLabels } from '#lib/features/transactions/schema.js';
	import type { components } from '#lib/api/schema.js';

	type TransactionStatus = (typeof transactionStatuses)[number];
	type CategoryRead = components['schemas']['CategoryRead'];
	type TagRead = components['schemas']['TagRead'];

	let {
		count,
		total,
		pending = false,
		categories,
		tags,
		onStatus,
		onCategory,
		onTag,
		onDelete,
		onClear
	}: {
		count: number;
		/** Σ of the selected amounts, signed centimes. */
		total: number;
		pending?: boolean;
		categories: CategoryRead[];
		tags: TagRead[];
		onStatus: (status: TransactionStatus) => void;
		onCategory: (categoryId: string) => void;
		onTag: (tagId: string, add: boolean) => void;
		onDelete: () => void;
		onClear: () => void;
	} = $props();

	let categoryOpen = $state(false);
	let tagOpen = $state(false);
	let categoryId = $state('');
	let tagId = $state('');

	const parents = $derived(new Set(categories.map((c) => c.parent_id).filter(Boolean)));
	const leaves = $derived(categories.filter((c) => !parents.has(c.id) && !c.is_archived));

	const dark = 'h-8 border-inverse-border bg-transparent text-inverse-foreground hover:bg-inverse-border';
</script>

<div role="region" aria-label="Actions groupées" class="bg-inverse text-inverse-foreground flex flex-wrap items-center gap-x-3 gap-y-2 rounded-xl px-3.5 py-2.5">
	<span class="mr-1 text-sm font-semibold">{count} sélectionnée{count > 1 ? 's' : ''} · {formatCentimes(total)}</span>
	<span class="text-inverse-muted text-xs">Marquer</span>
	{#each transactionStatuses as status (status)}
		<Button size="sm" variant="outline" class={dark} disabled={pending} onclick={() => onStatus(status)}>{transactionStatusLabels[status]}</Button>
	{/each}
	<span class="bg-inverse-border h-5 w-px" aria-hidden="true"></span>
	<Popover.Root bind:open={categoryOpen}>
		<Popover.Trigger>
			{#snippet child({ props })}<Button {...props} size="sm" variant="outline" class={dark} disabled={pending}>Catégorie…</Button>{/snippet}
		</Popover.Trigger>
		<Popover.Content class="flex w-72 flex-col gap-2.5">
			<SearchSelect bind:value={categoryId} options={categoryOptions(categories, leaves)} placeholder="Choisir une catégorie" class="w-full" />
			<p class="text-muted-foreground text-xs">Les virements et les lignes ventilées gardent leurs catégories ; la catégorie doit correspondre au type.</p>
			<Button size="sm" disabled={!categoryId} onclick={() => { categoryOpen = false; onCategory(categoryId); }}>Appliquer à {count}</Button>
		</Popover.Content>
	</Popover.Root>
	{#if tags.length}
		<Popover.Root bind:open={tagOpen}>
			<Popover.Trigger>
				{#snippet child({ props })}<Button {...props} size="sm" variant="outline" class={dark} disabled={pending}>Étiquette…</Button>{/snippet}
			</Popover.Trigger>
			<Popover.Content class="flex w-72 flex-col gap-2.5">
				<SearchSelect bind:value={tagId} options={tags.map((t) => ({ value: t.id, label: t.name }))} placeholder="Choisir une étiquette" class="w-full" />
				<div class="flex gap-2">
					<Button size="sm" class="flex-1" disabled={!tagId} onclick={() => { tagOpen = false; onTag(tagId, true); }}>Ajouter</Button>
					<Button size="sm" class="flex-1" variant="outline" disabled={!tagId} onclick={() => { tagOpen = false; onTag(tagId, false); }}>Retirer</Button>
				</div>
			</Popover.Content>
		</Popover.Root>
	{/if}
	<Button size="sm" variant="outline" class="border-inverse-negative/50 text-inverse-negative h-8 bg-transparent hover:bg-inverse-border" disabled={pending} onclick={onDelete}>Supprimer…</Button>
	<button type="button" class="text-inverse-muted ml-auto text-[13px] hover:underline" onclick={onClear}>Tout désélectionner</button>
</div>
