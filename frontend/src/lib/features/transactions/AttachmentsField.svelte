<script lang="ts">
	import X from '@lucide/svelte/icons/x';
	import { api, errorMessage } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';
	import { formatDate } from '#lib/date.js';

	type AttachmentRead = components['schemas']['AttachmentRead'];

	let { transactionId, onChange }: { transactionId: string; onChange?: (count: number) => void } = $props();

	let items = $state<AttachmentRead[]>([]);
	let uploading = $state(false);
	let error = $state<string | null>(null);
	let dragging = $state(false);
	let input: HTMLInputElement | undefined = $state();

	const MAX_BYTES = 10 * 1024 * 1024;
	const ACCEPT = 'image/jpeg,image/png,image/webp,application/pdf';

	async function load() {
		const { data } = await api.GET('/api/v1/transactions/{transaction_id}/attachments', { params: { path: { transaction_id: transactionId } } });
		items = data ?? [];
		onChange?.(items.length);
	}

	$effect(() => {
		void transactionId;
		load();
	});

	async function upload(files: FileList | File[] | null | undefined) {
		const list = [...(files ?? [])];
		if (!list.length) return;
		error = null;
		uploading = true;
		for (const file of list) {
			// The server sniffs the bytes and is the real gate; this only saves
			// a round-trip for the obvious cases.
			if (file.size > MAX_BYTES) {
				error = `${file.name} dépasse 10 Mo.`;
				continue;
			}
			const body = new FormData();
			body.append('file', file);
			const { error: apiError } = await api.POST('/api/v1/transactions/{transaction_id}/attachments', {
				params: { path: { transaction_id: transactionId } },
				// openapi-fetch would JSON-encode; a FormData body must go as-is so
				// the browser sets the multipart boundary.
				body: body as never,
				bodySerializer: (b) => b as unknown as FormData
			});
			if (apiError) error = errorMessage(apiError, `Impossible d’ajouter ${file.name} (PDF, JPG, PNG ou WebP, 10 Mo max).`);
		}
		uploading = false;
		await load();
	}

	async function remove(item: AttachmentRead) {
		await api.DELETE('/api/v1/transactions/{transaction_id}/attachments/{attachment_id}', {
			params: { path: { transaction_id: transactionId, attachment_id: item.id } }
		});
		await load();
	}

	function size(bytes: number): string {
		return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} Ko` : `${(bytes / 1024 / 1024).toFixed(1).replace('.', ',')} Mo`;
	}
	const kind = (t: string) => (t === 'application/pdf' ? 'PDF' : t.split('/')[1]?.toUpperCase() ?? 'FICHIER');
</script>

<div class="flex flex-col gap-2">
	<span class="text-subtle-foreground text-xs font-medium">Pièces jointes</span>
	{#each items as item (item.id)}
		<div class="flex items-center gap-3 rounded-[10px] border px-3 py-2.5">
			<span class="bg-muted text-subtle-foreground grid h-11 w-9 shrink-0 place-items-center rounded-md font-mono text-[10px]">{kind(item.content_type)}</span>
			<a
				class="min-w-0 flex-1 hover:underline"
				href={`/api/v1/transactions/${transactionId}/attachments/${item.id}`}
				target="_blank"
				rel="noopener"
			>
				<span class="block truncate text-[13px] font-medium">{item.filename}</span>
				<span class="text-muted-foreground block text-xs">{size(item.size_bytes)} · ajoutée le {formatDate(item.created_at)}</span>
			</a>
			<button type="button" aria-label={`Retirer ${item.filename}`} class="text-destructive hover:bg-warning-bg grid size-8 place-items-center rounded-lg" onclick={() => remove(item)}><X class="size-4" /></button>
		</div>
	{/each}
	<!-- svelte-ignore a11y_no_static_element_interactions -->
	<div
		class={`text-subtle-foreground flex min-h-14 flex-wrap items-center justify-center gap-1 rounded-[10px] border border-dashed px-3 py-2 text-[13px] ${dragging ? 'border-primary bg-primary-tint' : 'border-input'}`}
		ondragover={(e) => {
			e.preventDefault();
			dragging = true;
		}}
		ondragleave={() => (dragging = false)}
		ondrop={(e) => {
			e.preventDefault();
			dragging = false;
			upload(e.dataTransfer?.files);
		}}
	>
		{uploading ? 'Envoi…' : 'Déposez un reçu · PDF, JPG, PNG, 10 Mo max ·'}
		<button type="button" class="text-positive hover:underline" onclick={() => input?.click()}>parcourir</button>
		<input bind:this={input} type="file" accept={ACCEPT} multiple class="sr-only" onchange={(e) => upload(e.currentTarget.files)} />
	</div>
	{#if error}<p role="alert" class="text-destructive text-xs">{error}</p>{/if}
</div>
