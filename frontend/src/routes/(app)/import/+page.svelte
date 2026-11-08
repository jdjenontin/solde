<script lang="ts">
	import { onMount } from 'svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as AlertDialog from '#lib/components/ui/alert-dialog/index.js';
	import ImportUpload from '#lib/features/import/ImportUpload.svelte';
	import ImportReview, { type RowDecision } from '#lib/features/import/ImportReview.svelte';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import CircleCheck from '@lucide/svelte/icons/circle-check';
	import { page } from '$app/state';
	import { goto } from '$app/navigation';
	import { shell } from '#lib/state/shell.svelte.js';
	import { currentMonth } from '#lib/date.js';
	import { cn } from '#lib/utils.js';
	import { api, errorMessage } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';
	import {
		defaultActionForClassification,
		emptyMappingForm,
		formToMapping,
		mappingToForm,
		type MappingForm
	} from '#lib/features/import/schema.js';

	type AccountRead = components['schemas']['AccountRead'];
	type CategoryRead = components['schemas']['CategoryRead'];
	type ImportPreviewRead = components['schemas']['ImportPreviewRead'];
	type ImportBatchSummary = components['schemas']['ImportBatchSummary'];

	type RuleRead = components['schemas']['RuleRead'];
	type BudgetMonthRead = components['schemas']['BudgetMonthRead'];

	let accounts = $state<AccountRead[]>([]);
	let categories = $state<CategoryRead[]>([]);
	let recentBatches = $state<ImportBatchSummary[]>([]);
	let rules = $state<RuleRead[]>([]);
	let budget = $state<BudgetMonthRead | null>(null);

	let step = $state<'upload' | 'preview' | 'done'>('upload');
	let accountId = $state('');
	let selectedFile = $state<File | null>(null);
	let uploading = $state(false);
	let inspecting = $state(false);
	let uploadError = $state<string | null>(null);

	// Column mapping, seeded from the backend's auto-detection (`/imports/inspect`)
	// and editable by the user before the file is parsed.
	let mapping = $state<MappingForm>({ ...emptyMappingForm });
	let detectedFormat = $state<'CSV' | 'OFX' | null>(null);
	let detectedHeaders = $state<string[]>([]);
	let sampleRows = $state<string[][]>([]);
	let autoDetected = $state(false);

	let preview = $state<ImportPreviewRead | null>(null);
	let decisions = $state<Record<string, RowDecision>>({});
	let committing = $state(false);
	let commitError = $state<string | null>(null);
	let commitResult = $state<{ new: number; skipped: number; reconciled: number } | null>(null);

	let confirmOpen = $state(false);
	let confirmMessage = $state('');
	let pendingConfirm: (() => void) | null = null;

	const accountNameById = $derived(new Map(accounts.map((a) => [a.id, a.name])));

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

	async function loadReferenceData() {
		const [accountsRes, categoriesRes, batchesRes, rulesRes, budgetRes] = await Promise.all([
			api.GET('/api/v1/accounts', { params: { query: {} } }),
			api.GET('/api/v1/categories', { params: { query: { include_archived: false } } }),
			api.GET('/api/v1/imports'),
			api.GET('/api/v1/rules'),
			api.GET('/api/v1/budget/{month}', { params: { path: { month: currentMonth() } } })
		]);
		accounts = accountsRes.data ?? [];
		categories = categoriesRes.data ?? [];
		recentBatches = batchesRes.data ?? [];
		rules = rulesRes.data ?? [];
		budget = budgetRes.data ?? null;
	}

	function showPreview(data: ImportPreviewRead) {
		preview = data;
		decisions = Object.fromEntries(
			data.rows.map((r) => [
				r.row_id,
				{
					action: r.excluded_by_rule ? 'skip' : defaultActionForClassification[r.classification],
					category_id: r.suggested_category_id ?? '',
					payee_name: r.suggested_payee?.name ?? ''
				}
			])
		);
		commitResult = null;
		commitError = null;
		step = 'preview';
		// Remember it, so a reload or a sleeping phone resumes instead of re-uploading.
		shell.rememberDraft({
			batchId: data.batch_id,
			accountName: accountNameById.get(data.account_id) ?? 'Compte',
			rows: data.counts.new + data.counts.review,
			expiresAt: data.expires_at
		});
		goto(`/import?batch=${data.batch_id}`, { replace: true, shallow: true });
	}

	async function resume(batchId: string) {
		const { data, error: apiError } = await api.GET('/api/v1/imports/{batch_id}', { params: { path: { batch_id: batchId } } });
		if (apiError || !data) {
			shell.rememberDraft(null);
			uploadError = 'Ce brouillon a expiré (45 minutes) : déposez le fichier à nouveau.';
			goto('/import', { replace: true, shallow: true });
			return;
		}
		showPreview(data);
	}

	onMount(async () => {
		await loadReferenceData();
		const batch = page.url.searchParams.get('batch');
		if (batch) await resume(batch);
	});

	/** Ask the backend what the file looks like: format, headers, a few sample
	 * rows, and a pre-filled column mapping. Nothing is parsed or stored yet. */
	async function inspectFile(file: File) {
		selectedFile = file;
		uploadError = null;
		detectedFormat = null;
		detectedHeaders = [];
		sampleRows = [];
		autoDetected = false;
		inspecting = true;

		const form = new FormData();
		form.append('file', file);
		const { data, error: apiError } = await api.POST('/api/v1/imports/inspect', {
			body: form as unknown as components['schemas']['Body_inspect_file_api_v1_imports_inspect_post']
		});
		inspecting = false;

		if (apiError || !data) {
			uploadError = errorMessage(apiError, "Impossible d'analyser le fichier.");
			return;
		}

		detectedFormat = data.format;
		detectedHeaders = data.headers ?? [];
		sampleRows = data.sample_rows ?? [];
		autoDetected = !!data.suggested_mapping;
		mapping = data.suggested_mapping
			? mappingToForm(data.suggested_mapping)
			: { ...emptyMappingForm };
	}

	function clearFile() {
		selectedFile = null;
		detectedFormat = null;
		detectedHeaders = [];
		sampleRows = [];
		autoDetected = false;
		uploadError = null;
		mapping = { ...emptyMappingForm };
	}

	async function submitUpload() {
		uploadError = null;
		if (!accountId) {
			uploadError = 'Choisissez un compte.';
			return;
		}
		if (!selectedFile) {
			uploadError = 'Choisissez un fichier à importer.';
			return;
		}

		uploading = true;
		const form = new FormData();
		form.append('account_id', accountId);
		// OFX carries its own structure — a column mapping only applies to CSV.
		if (detectedFormat === 'CSV') {
			form.append('mapping', JSON.stringify(formToMapping(mapping)));
		}
		form.append('file', selectedFile);

		const { data, error: apiError } = await api.POST('/api/v1/imports', {
			body: form as unknown as components['schemas']['Body_create_import_api_v1_imports_post']
		});
		uploading = false;

		if (apiError || !data) {
			uploadError = errorMessage(apiError, "Impossible d'analyser le fichier.");
			return;
		}

		showPreview(data);
	}

	async function submitCommit() {
		if (!preview) return;
		committing = true;
		commitError = null;

		const { data, error: apiError } = await api.POST('/api/v1/imports/{batch_id}/commit', {
			params: { path: { batch_id: preview.batch_id } },
			body: {
				rows: preview.rows.map((row) => {
					const decision = decisions[row.row_id];
					return {
						row_id: row.row_id,
						action: decision.action,
						category_id: decision.category_id || null,
						payee_name: decision.payee_name.trim() || null,
						target_transaction_id:
							decision.action === 'reconcile' ? row.matched_transaction_id : null
					};
				})
			}
		});
		committing = false;

		if (apiError || !data) {
			commitError = errorMessage(apiError, "Impossible de valider l'import.");
			return;
		}
		commitResult = data.committed;
		step = 'done';
		shell.rememberDraft(null);
		goto('/import', { replace: true, shallow: true });
		await loadReferenceData();
		shell.refreshAccounts();
	}

	function undoBatch(batchId: string) {
		requestConfirm('Annuler cet import ? Toutes ses transactions seront supprimées.', async () => {
			const { error: apiError } = await api.DELETE('/api/v1/imports/{batch_id}', {
				params: { path: { batch_id: batchId } }
			});
			if (apiError) {
				commitError = errorMessage(apiError, "Impossible d'annuler l'import.");
				return;
			}
			if (preview?.batch_id === batchId) startNewImport();
			await loadReferenceData();
		});
	}

	function startNewImport() {
		if (step === 'preview') shell.rememberDraft(null);
		goto('/import', { replace: true, shallow: true });
		step = 'upload';
		preview = null;
		commitResult = null;
		commitError = null;
		clearFile();
	}
</script>

<div class="flex flex-col gap-5">
	<PageHeader title={step === 'preview' ? 'À valider' : 'Importer un relevé'} description={step === 'preview' ? 'Rien n’entre dans vos comptes avant « Confirmer l’import ».' : undefined}>
		{#snippet actions()}
			<ol aria-label="Étapes" class="flex flex-wrap gap-1.5 text-[13px]">
				{#each [{ k: 'upload', l: 'Fichier & colonnes' }, { k: 'preview', l: 'À valider' }, { k: 'done', l: 'Terminé' }] as st, i (st.k)}
					{@const order = ['upload', 'preview', 'done']}
					{@const state = order.indexOf(step) > i ? 'done' : step === st.k ? 'current' : 'todo'}
					<li aria-current={state === 'current' ? 'step' : undefined} class={cn('flex h-[34px] items-center gap-2 rounded-full px-3', state === 'current' ? 'bg-foreground text-background font-semibold' : 'bg-card text-subtle-foreground border')}>
						<span class={cn('grid size-5 place-items-center rounded-full text-[11px]', state === 'current' ? 'bg-background text-foreground' : state === 'done' ? 'bg-positive-bg text-positive' : 'bg-accent')}>{state === 'done' ? '✓' : i + 1}</span>{st.l}
					</li>
				{/each}
			</ol>
		{/snippet}
	</PageHeader>

	{#if step === 'upload'}
		<ImportUpload
			{accounts}
			{recentBatches}
			{accountNameById}
			bind:accountId
			{selectedFile}
			{inspecting}
			{uploading}
			{uploadError}
			bind:mapping
			{detectedFormat}
			{detectedHeaders}
			{sampleRows}
			{autoDetected}
			onFileSelected={inspectFile}
			onClearFile={clearFile}
			onSubmit={submitUpload}
			onUndoBatch={undoBatch}
			draft={shell.importDraft}
			onResume={shell.importDraft ? () => resume(shell.importDraft!.batchId) : null}
		/>
	{:else if step === 'preview' && preview}
		<ImportReview
			{preview}
			accountName={accountNameById.get(preview.account_id) ?? 'Compte'}
			{categories}
			{rules}
			{budget}
			bind:decisions
			{committing}
			{commitError}
			onCommit={submitCommit}
			onCancel={startNewImport}
		/>
	{:else if step === 'done' && commitResult}
		<div class="bg-card mx-auto flex w-full max-w-xl flex-col items-center gap-3 rounded-2xl border px-6 py-12 text-center">
			<CircleCheck class="text-positive size-9" />
			<p class="text-lg font-semibold">Tout est traité</p>
			<p class="text-subtle-foreground text-sm">{commitResult.new} importée{commitResult.new > 1 ? 's' : ''} · {commitResult.reconciled} fusionnée{commitResult.reconciled > 1 ? 's' : ''} avec une saisie · {commitResult.skipped} ignorée{commitResult.skipped > 1 ? 's' : ''}. Vos enveloppes sont à jour.</p>
			<div class="mt-2 flex flex-wrap justify-center gap-2">
				<Button variant="inverse" href="/budget">Voir le budget</Button>
				<Button variant="outline" onclick={startNewImport}>Importer un autre fichier</Button>
				<Button variant="outline" onclick={() => preview && undoBatch(preview.batch_id)}>Annuler cet import</Button>
			</div>
		</div>
	{/if}
</div>

<AlertDialog.Root bind:open={confirmOpen}>
	<AlertDialog.Content>
		<AlertDialog.Header>
			<AlertDialog.Title>Confirmer</AlertDialog.Title>
			<AlertDialog.Description>{confirmMessage}</AlertDialog.Description>
		</AlertDialog.Header>
		<AlertDialog.Footer>
			<AlertDialog.Cancel>Annuler</AlertDialog.Cancel>
			<AlertDialog.Action variant="destructive" onclick={runPendingConfirm}>Confirmer</AlertDialog.Action>
		</AlertDialog.Footer>
	</AlertDialog.Content>
</AlertDialog.Root>
