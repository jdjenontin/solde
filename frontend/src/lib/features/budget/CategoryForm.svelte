<script lang="ts">
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import { Switch } from '#lib/components/ui/switch/index.js';
	import * as Select from '#lib/components/ui/select/index.js';
	import { defaults, superForm } from 'sveltekit-superforms';
	import { zod4 } from 'sveltekit-superforms/adapters';
	import { categoryFormSchema, categoryTypeLabels, categoryTypes } from './schema';
	import { api, errorMessage } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';

	type CategoryRead = components['schemas']['CategoryRead'];

	const NO_PARENT = '__none__';

	let {
		open = $bindable(false),
		category = null,
		defaultParentId = null,
		defaultType = null,
		groups,
		canReparent = true,
		onSaved
	}: {
		open?: boolean;
		category?: CategoryRead | null;
		defaultParentId?: string | null;
		defaultType?: 'INCOME' | 'EXPENSE' | null;
		groups: CategoryRead[];
		canReparent?: boolean;
		onSaved: (category: CategoryRead) => void;
	} = $props();

	// Type is immutable once created (no `type` field in the PATCH schema) and
	// implied by the parent when creating a child under a specific group.
	const typeLocked = category !== null || defaultParentId !== null;
	const parentLocked = !canReparent || defaultParentId !== null;

	let serverError = $state<string | null>(null);

	const initialData = {
		name: category?.name ?? '',
		type: category?.type ?? defaultType ?? 'EXPENSE',
		parent_id: (category ? category.parent_id : defaultParentId) ?? NO_PARENT,
		rollover_enabled: category?.rollover_enabled ?? false,
		exclude_from_budget: category?.exclude_from_budget ?? false,
		icon: category?.icon ?? '',
		color: category?.color ?? ''
	};

	const { form, errors, enhance, submitting } = superForm(
		defaults(initialData, zod4(categoryFormSchema)),
		{
			SPA: true,
			validators: zod4(categoryFormSchema),
			async onUpdate({ form: submittedForm }) {
				if (!submittedForm.valid) return;
				serverError = null;

				const parentId =
					submittedForm.data.parent_id === NO_PARENT ? null : submittedForm.data.parent_id;

				const { data, error: apiError } = category
					? await api.PATCH('/api/v1/categories/{category_id}', {
							params: { path: { category_id: category.id } },
							body: {
								name: submittedForm.data.name,
								parent_id: parentId,
								rollover_enabled: submittedForm.data.rollover_enabled,
								exclude_from_budget: submittedForm.data.exclude_from_budget,
								icon: submittedForm.data.icon || null,
								color: submittedForm.data.color || null
							}
						})
					: await api.POST('/api/v1/categories', {
							body: {
								name: submittedForm.data.name,
								type: submittedForm.data.type,
								parent_id: parentId,
								rollover_enabled: submittedForm.data.rollover_enabled,
								exclude_from_budget: submittedForm.data.exclude_from_budget,
								icon: submittedForm.data.icon || null,
								color: submittedForm.data.color || null,
								sort_order: 0
							}
						});

				if (apiError || !data) {
					serverError = errorMessage(apiError, "Impossible d'enregistrer la catégorie.");
					return;
				}
				onSaved(data);
			}
		}
	);

	const parentOptions = $derived(groups.filter((g) => g.type === $form.type && g.id !== category?.id));
</script>

<Dialog.Root bind:open>
	<Dialog.Content>
		<Dialog.Header>
			<Dialog.Title>{category ? 'Modifier la catégorie' : 'Nouvelle catégorie'}</Dialog.Title>
			<Dialog.Description>
				{category
					? 'Renommez, recolorez ou déplacez cette catégorie.'
					: 'Les catégories ne se répartissent que sur deux niveaux : un groupe racine, puis ses catégories.'}
			</Dialog.Description>
		</Dialog.Header>
		<form method="POST" use:enhance class="flex flex-col gap-4">
			<div class="flex flex-col gap-1.5">
				<Label for="category-name">Nom</Label>
				<Input id="category-name" name="name" bind:value={$form.name} />
				{#if $errors.name}<p class="text-destructive text-sm">{$errors.name}</p>{/if}
			</div>

			<div class="flex flex-col gap-1.5">
				<Label>Type</Label>
				{#if typeLocked}
					<p class="text-sm">{categoryTypeLabels[$form.type]}</p>
				{:else}
					<Select.Root type="single" bind:value={$form.type}>
						<Select.Trigger class="w-full">
							{categoryTypeLabels[$form.type as keyof typeof categoryTypeLabels]}
						</Select.Trigger>
						<Select.Content class="max-h-60">
							{#each categoryTypes as type (type)}
								<Select.Item value={type} label={categoryTypeLabels[type]} />
							{/each}
						</Select.Content>
					</Select.Root>
				{/if}
			</div>

			<div class="flex flex-col gap-1.5">
				<Label>Groupe parent</Label>
				{#if parentLocked}
					<p class="text-muted-foreground text-sm">
						{groups.find((g) => g.id === $form.parent_id)?.name ?? 'Aucun (groupe racine)'}
					</p>
				{:else}
					<Select.Root type="single" bind:value={$form.parent_id}>
						<Select.Trigger class="w-full">
							{$form.parent_id === NO_PARENT
								? 'Aucun (groupe racine)'
								: (groups.find((g) => g.id === $form.parent_id)?.name ?? 'Choisir')}
						</Select.Trigger>
						<Select.Content class="max-h-60">
							<Select.Item value={NO_PARENT} label="Aucun (groupe racine)" />
							{#each parentOptions as group (group.id)}
								<Select.Item value={group.id} label={group.name} />
							{/each}
						</Select.Content>
					</Select.Root>
				{/if}
			</div>

			<div class="flex items-center justify-between">
				<Label for="category-rollover">Reporter le solde restant au mois suivant</Label>
				<Switch id="category-rollover" bind:checked={$form.rollover_enabled} />
			</div>

			<div class="flex items-start justify-between gap-4">
				<div class="flex flex-col gap-0.5">
					<Label for="category-exclude">Exclure du budget</Label>
					<span class="text-muted-foreground text-xs">
						Pour les remboursements et mouvements internes : ces dépenses n'entament aucune
						enveloppe.
					</span>
				</div>
				<Switch
					id="category-exclude"
					bind:checked={$form.exclude_from_budget}
					disabled={Boolean(category?.system_kind)}
				/>
			</div>

			<div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
				<div class="flex flex-col gap-1.5">
					<Label for="category-icon">Icône (emoji, optionnel)</Label>
					<Input id="category-icon" name="icon" bind:value={$form.icon} maxlength={4} />
				</div>
				<div class="flex flex-col gap-1.5">
					<Label for="category-color">Couleur (optionnel)</Label>
					<Input id="category-color" name="color" type="color" bind:value={$form.color} />
				</div>
			</div>

			{#if serverError}<p class="text-destructive text-sm">{serverError}</p>{/if}

			<Dialog.Footer>
				<Button type="button" variant="outline" onclick={() => (open = false)}>Annuler</Button>
				<Button type="submit" disabled={$submitting}>
					{$submitting ? 'Enregistrement…' : 'Enregistrer'}
				</Button>
			</Dialog.Footer>
		</form>
	</Dialog.Content>
</Dialog.Root>
