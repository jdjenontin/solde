<script lang="ts">
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Checkbox } from '#lib/components/ui/checkbox/index.js';

	type Item = { id: string; name: string };

	let {
		items,
		emptyLabel,
		filterPlaceholder,
		onRename,
		onDelete = null,
		selectedIds = [],
		onToggleSelect = null
	}: {
		items: Item[];
		emptyLabel: string;
		filterPlaceholder: string;
		/** Returns an error message to show inline, or `null` on success. */
		onRename: (id: string, name: string) => Promise<string | null>;
		onDelete?: ((item: Item) => void) | null;
		selectedIds?: string[];
		/** Wiring this in turns on the selection column; the caller owns what
		 * selection means (merging, on the bénéficiaires screen). */
		onToggleSelect?: ((id: string) => void) | null;
	} = $props();

	const selectedSet = $derived(new Set(selectedIds));

	let filter = $state('');
	let editingId = $state<string | null>(null);
	let draft = $state('');
	let saving = $state(false);
	let rowError = $state<string | null>(null);

	const visible = $derived.by(() => {
		const needle = filter.trim().toLowerCase();
		return needle ? items.filter((item) => item.name.toLowerCase().includes(needle)) : items;
	});

	function startEdit(item: Item) {
		editingId = item.id;
		draft = item.name;
		rowError = null;
	}

	function cancelEdit() {
		editingId = null;
		draft = '';
		rowError = null;
	}

	async function save(item: Item) {
		const name = draft.trim();
		if (!name) {
			rowError = 'Le nom ne peut pas être vide.';
			return;
		}
		// Renaming to the unchanged name would still spend a request and, on
		// the server, hit the same-name branch of the uniqueness check.
		if (name === item.name) {
			cancelEdit();
			return;
		}
		saving = true;
		const message = await onRename(item.id, name);
		saving = false;
		if (message) {
			rowError = message;
			return;
		}
		cancelEdit();
	}
</script>

{#if items.length === 0}
	<p class="text-muted-foreground text-sm">{emptyLabel}</p>
{:else}
	<div class="flex flex-col gap-3">
		{#if items.length > 8}
			<Input bind:value={filter} placeholder={filterPlaceholder} class="sm:max-w-xs" />
		{/if}

		{#if visible.length === 0}
			<p class="text-muted-foreground text-sm">Aucun résultat.</p>
		{:else}
			<ul class="divide-y rounded-xl border">
				{#each visible as item (item.id)}
					<li class="flex flex-wrap items-center justify-between gap-2 p-3">
						{#if editingId === item.id}
							<div class="flex min-w-0 flex-1 flex-col gap-1">
								<Input
									bind:value={draft}
									class="sm:max-w-xs"
									onkeydown={(event) => {
										if (event.key === 'Enter') save(item);
										if (event.key === 'Escape') cancelEdit();
									}}
								/>
								{#if rowError}
									<p class="text-destructive text-xs">{rowError}</p>
								{/if}
							</div>
							<div class="flex gap-1">
								<Button size="sm" disabled={saving} onclick={() => save(item)}>Enregistrer</Button>
								<Button variant="ghost" size="sm" disabled={saving} onclick={cancelEdit}>
									Annuler
								</Button>
							</div>
						{:else}
							<span class="flex min-w-0 items-center gap-2">
								{#if onToggleSelect}
									<Checkbox
										checked={selectedSet.has(item.id)}
										onCheckedChange={() => onToggleSelect(item.id)}
										aria-label={`Sélectionner ${item.name}`}
									/>
								{/if}
								<span class="min-w-0 truncate text-sm">{item.name}</span>
							</span>
							<div class="flex gap-1">
								<Button variant="ghost" size="sm" onclick={() => startEdit(item)}>Renommer</Button>
								{#if onDelete}
									<Button variant="ghost" size="sm" onclick={() => onDelete(item)}>Supprimer</Button>
								{/if}
							</div>
						{/if}
					</li>
				{/each}
			</ul>
		{/if}
	</div>
{/if}
