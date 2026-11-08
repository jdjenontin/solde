<script lang="ts">
	import { onMount } from 'svelte';
	import * as AlertDialog from '#lib/components/ui/alert-dialog/index.js';
	import { api, errorCode, errorMessage } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';
	import EditableNameList from '#lib/components/EditableNameList.svelte';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import { budgetTabs } from '#lib/features/budget/tabs.js';

	type TagRead = components['schemas']['TagRead'];

	let tags = $state<TagRead[]>([]);
	let loading = $state(true);
	let error = $state<string | null>(null);

	let confirmOpen = $state(false);
	let confirmMessage = $state('');
	let pendingConfirm: (() => void) | null = null;

	async function loadTags() {
		loading = true;
		error = null;
		const { data, error: apiError } = await api.GET('/api/v1/tags', { params: { query: {} } });
		if (apiError) {
			error = errorMessage(apiError, 'Impossible de charger les étiquettes.');
		} else {
			tags = data ?? [];
		}
		loading = false;
	}

	onMount(loadTags);

	function requestConfirm(message: string, action: () => void) {
		confirmMessage = message;
		pendingConfirm = action;
		confirmOpen = true;
	}

	function runPendingConfirm() {
		pendingConfirm?.();
		pendingConfirm = null;
		confirmOpen = false;
	}

	async function renameTag(id: string, name: string): Promise<string | null> {
		const { error: apiError } = await api.PATCH('/api/v1/tags/{tag_id}', {
			params: { path: { tag_id: id } },
			body: { name }
		});
		// A name clash is the expected outcome when tidying duplicates, so it
		// gets French copy rather than the server's English conflict message.
		if (apiError) {
			return errorCode(apiError) === 'CONFLICT'
				? 'Une étiquette porte déjà ce nom.'
				: errorMessage(apiError, "Impossible de renommer l'étiquette.");
		}
		tags = tags
			.map((t) => (t.id === id ? { ...t, name } : t))
			.sort((a, b) => a.name.localeCompare(b.name, 'fr'));
		return null;
	}

	function deleteTag(tag: { id: string; name: string }) {
		// `transaction_tags.tag_id` is ON DELETE CASCADE, so this silently
		// detaches the tag from every transaction carrying it. Say so.
		requestConfirm(
			`Supprimer l'étiquette « ${tag.name} » ? Elle sera retirée de toutes les transactions qui la portent.`,
			async () => {
				const { error: apiError } = await api.DELETE('/api/v1/tags/{tag_id}', {
					params: { path: { tag_id: tag.id } }
				});
				if (apiError) {
					error = errorMessage(apiError, "Impossible de supprimer l'étiquette.");
					return;
				}
				tags = tags.filter((t) => t.id !== tag.id);
			}
		);
	}
</script>

<div class="flex flex-col gap-5">
	<PageHeader
		title="Étiquettes"
		tabs={budgetTabs}
		description="Libellés transversaux aux catégories, posés sur les transactions. Créez-en une en tapant son nom dans une transaction."
	/>

	{#if error}
		<p class="text-destructive text-sm">{error}</p>
	{/if}

	{#if loading}
		<div class="bg-card h-40 animate-pulse rounded-2xl border" aria-hidden="true"></div>
	{:else}
		<EditableNameList
			items={tags}
			emptyLabel="Aucune étiquette pour l'instant. Créez-en une en saisissant son nom dans une transaction."
			filterPlaceholder="Filtrer les étiquettes…"
			onRename={renameTag}
			onDelete={deleteTag}
		/>
	{/if}
</div>

<AlertDialog.Root bind:open={confirmOpen}>
	<AlertDialog.Content>
		<AlertDialog.Header>
			<AlertDialog.Title>Confirmer la suppression</AlertDialog.Title>
			<AlertDialog.Description>{confirmMessage}</AlertDialog.Description>
		</AlertDialog.Header>
		<AlertDialog.Footer>
			<AlertDialog.Cancel>Annuler</AlertDialog.Cancel>
			<AlertDialog.Action variant="destructive" onclick={runPendingConfirm}>
				Supprimer
			</AlertDialog.Action>
		</AlertDialog.Footer>
	</AlertDialog.Content>
</AlertDialog.Root>
