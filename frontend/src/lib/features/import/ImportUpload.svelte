<script lang="ts">
	import { Button } from '#lib/components/ui/button/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import * as Select from '#lib/components/ui/select/index.js';
	import ColumnMapping from './ColumnMapping.svelte';
	import type { components } from '#lib/api/schema.js';
	import { formatDate } from '#lib/date.js';
	import type { MappingForm } from './schema';

	type AccountRead = components['schemas']['AccountRead'];
	type ImportBatchSummary = components['schemas']['ImportBatchSummary'];

	let {
		accounts,
		recentBatches,
		accountNameById,
		accountId = $bindable(''),
		selectedFile,
		inspecting,
		uploading,
		uploadError,
		mapping = $bindable(),
		detectedFormat,
		detectedHeaders,
		sampleRows,
		autoDetected,
		onFileSelected,
		onClearFile,
		onSubmit,
		onUndoBatch,
		draft = null,
		onResume = null
	}: {
		accounts: AccountRead[];
		recentBatches: ImportBatchSummary[];
		accountNameById: Map<string, string>;
		accountId?: string;
		selectedFile: File | null;
		inspecting: boolean;
		uploading: boolean;
		uploadError: string | null;
		mapping: MappingForm;
		detectedFormat: 'CSV' | 'OFX' | null;
		detectedHeaders: string[];
		sampleRows: string[][];
		autoDetected: boolean;
		onFileSelected: (file: File) => void;
		onClearFile: () => void;
		onSubmit: () => void;
		onUndoBatch: (batchId: string) => void;
		/** A preview the server still holds — resume it instead of re-uploading. */
		draft?: { batchId: string; accountName: string; rows: number; expiresAt: string } | null;
		onResume?: (() => void) | null;
	} = $props();

	const minutesLeft = $derived(draft ? Math.max(0, Math.round((new Date(draft.expiresAt).getTime() - Date.now()) / 60000)) : 0);

	let fileInput = $state<HTMLInputElement | null>(null);
	let dragging = $state(false);

	const activeAccounts = $derived(accounts.filter((a) => a.is_active));
	const canSubmit = $derived(!!accountId && !!selectedFile && !uploading && !inspecting);

	function handleInputChange(event: Event) {
		const file = (event.currentTarget as HTMLInputElement).files?.[0];
		if (file) onFileSelected(file);
	}

	function handleDrop(event: DragEvent) {
		event.preventDefault();
		dragging = false;
		const file = event.dataTransfer?.files?.[0];
		if (file) onFileSelected(file);
	}

	function clearFile() {
		if (fileInput) fileInput.value = '';
		onClearFile();
	}
</script>

<div class="flex flex-wrap items-start gap-5">
	<div class="flex min-w-0 flex-[999_1_620px] flex-col gap-4">
		<section aria-label="Fichier" class="bg-card flex flex-wrap gap-4 rounded-2xl border p-4.5">
			<div class="flex flex-[1_1_220px] flex-col gap-1.5">
				<Label for="import-account" class="text-subtle-foreground text-xs font-medium">Compte de destination</Label>
				<Select.Root type="single" bind:value={accountId}>
					<Select.Trigger id="import-account" class="w-full">{accounts.find((a) => a.id === accountId)?.name ?? 'Choisir un compte'}</Select.Trigger>
					<Select.Content class="max-h-60">
						{#each activeAccounts as account (account.id)}<Select.Item value={account.id} label={account.name} />{/each}
					</Select.Content>
				</Select.Root>
				<span class="text-muted-foreground text-xs">Pour un OFX, vérifiez que c’est bien le compte du relevé.</span>
			</div>
			{#if selectedFile}
				<div class="bg-surface-2 border-input flex flex-[2_1_320px] items-center gap-3.5 rounded-xl border border-dashed p-3.5">
					<span class="bg-card grid h-13 w-11 shrink-0 place-items-center rounded-lg border font-mono text-[11px]">{detectedFormat ?? '…'}</span>
					<span class="min-w-0 flex-1">
						<span class="block truncate text-sm font-semibold">{selectedFile.name}</span>
						<span class="text-muted-foreground block text-xs">
							{#if inspecting}Analyse du fichier…{:else if detectedFormat === 'OFX'}OFX · aucune correspondance de colonnes nécessaire{:else if detectedFormat === 'CSV'}CSV · {detectedHeaders.length} colonnes · {Math.max(1, Math.round(selectedFile.size / 1024))} Ko{:else}Prêt à analyser{/if}
						</span>
					</span>
					<Button variant="outline" size="sm" onclick={clearFile}>Changer</Button>
				</div>
			{:else}
				<!-- svelte-ignore a11y_no_static_element_interactions -->
				<div
					role="button"
					tabindex="0"
					class="hover:border-primary/60 hover:bg-primary-tint flex flex-[2_1_320px] cursor-pointer flex-col items-center justify-center gap-1.5 rounded-xl border-2 border-dashed p-6 text-center transition-colors {dragging ? 'border-primary bg-primary-tint' : 'border-input'}"
					onclick={() => fileInput?.click()}
					onkeydown={(e) => (e.key === 'Enter' || e.key === ' ') && fileInput?.click()}
					ondrop={handleDrop}
					ondragover={(e) => {
						e.preventDefault();
						dragging = true;
					}}
					ondragleave={() => (dragging = false)}
				>
					<p class="text-sm font-semibold">Déposez un relevé CSV ou OFX</p>
					<p class="text-muted-foreground text-xs">ou cliquez pour parcourir · rien n’est enregistré avant validation</p>
				</div>
			{/if}
			<input bind:this={fileInput} type="file" accept=".csv,.ofx,.qfx" class="hidden" onchange={handleInputChange} />
		</section>

		{#if detectedFormat === 'CSV' && detectedHeaders.length > 0}
			<ColumnMapping bind:mapping headers={detectedHeaders} {sampleRows} {autoDetected} />
		{/if}

		{#if uploadError}<p role="alert" class="text-destructive text-sm">{uploadError}</p>{/if}

		<div class="flex justify-end gap-2">
			{#if selectedFile}<Button variant="outline" onclick={clearFile}>Annuler</Button>{/if}
			<Button onclick={onSubmit} disabled={!canSubmit}>{uploading ? 'Analyse…' : 'Analyser le fichier →'}</Button>
		</div>
	</div>

	<aside aria-label="Imports" class="flex min-w-0 flex-[1_1_320px] flex-col gap-3">
		{#if draft && onResume}
			<button type="button" class="bg-primary-tint border-primary-border flex flex-col gap-1.5 rounded-2xl border p-4 text-left" onclick={onResume}>
				<span class="text-positive text-xs font-semibold">Brouillon en cours · expire dans {minutesLeft} min</span>
				<span class="text-sm font-semibold">{draft.accountName}</span>
				<span class="text-subtle-foreground text-[13px]">{draft.rows} ligne{draft.rows > 1 ? 's' : ''} à valider · <span class="text-positive">Reprendre</span></span>
			</button>
		{/if}
		<section class="bg-card rounded-2xl border p-4">
			<h2 class="mb-2 text-[15px] font-semibold">Derniers imports</h2>
			{#each recentBatches.slice(0, 8) as batch (batch.batch_id)}
				<div class="border-border-soft flex items-start gap-2.5 border-t py-2.5">
					<span class="min-w-0 flex-1">
						<span class="block text-[13px] font-semibold">{accountNameById.get(batch.account_id) ?? '—'}</span>
						<span class="text-muted-foreground block text-xs">{formatDate(batch.imported_at)} · {batch.count} transaction{batch.count > 1 ? 's' : ''} · {formatDate(batch.date_from)} → {formatDate(batch.date_to)}</span>
					</span>
					<Button variant="outline" size="sm" onclick={() => onUndoBatch(batch.batch_id)}>Annuler</Button>
				</div>
			{:else}
				<p class="text-muted-foreground text-[13px]">Aucun import pour l’instant.</p>
			{/each}
			<p class="text-muted-foreground mt-1.5 text-xs">Annuler retire toutes les transactions créées par ce lot. Celles fusionnées avec une saisie restent.</p>
		</section>
	</aside>
</div>
