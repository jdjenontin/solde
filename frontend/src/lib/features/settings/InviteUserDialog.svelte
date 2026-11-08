<script lang="ts">
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import * as Select from '#lib/components/ui/select/index.js';
	import { defaults, superForm } from 'sveltekit-superforms';
	import { zod4 } from 'sveltekit-superforms/adapters';
	import { inviteUserSchema, userRoleLabels, userRoles } from './schema';
	import { api, errorMessage } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';

	type UserRead = components['schemas']['UserRead'];

	let {
		open = $bindable(false),
		onSaved
	}: {
		open?: boolean;
		onSaved: (user: UserRead) => void;
	} = $props();

	let serverError = $state<string | null>(null);

	const { form, errors, enhance, submitting } = superForm(
		defaults({ email: '', password: '', display_name: '', role: 'MEMBER' as const }, zod4(inviteUserSchema)),
		{
			SPA: true,
			validators: zod4(inviteUserSchema),
			async onUpdate({ form: submittedForm }) {
				if (!submittedForm.valid) return;
				serverError = null;
				const { data, error: apiError } = await api.POST('/api/v1/users', {
					body: {
						email: submittedForm.data.email,
						password: submittedForm.data.password,
						display_name: submittedForm.data.display_name?.trim() || null,
						role: submittedForm.data.role
					}
				});
				if (apiError || !data) {
					serverError = errorMessage(apiError, "Impossible d'inviter cet utilisateur.");
					return;
				}
				onSaved(data);
			}
		}
	);
</script>

<Dialog.Root bind:open>
	<Dialog.Content>
		<Dialog.Header>
			<Dialog.Title>Inviter un utilisateur</Dialog.Title>
			<Dialog.Description>Créez un compte pour un nouveau membre du foyer.</Dialog.Description>
		</Dialog.Header>
		<form method="POST" use:enhance class="flex flex-col gap-4">
			<div class="flex flex-col gap-1.5">
				<Label for="invite-email">Email</Label>
				<Input id="invite-email" type="email" bind:value={$form.email} />
				{#if $errors.email}<p class="text-destructive text-sm">{$errors.email}</p>{/if}
			</div>
			<div class="flex flex-col gap-1.5">
				<Label for="invite-password">Mot de passe</Label>
				<Input id="invite-password" type="password" bind:value={$form.password} />
				{#if $errors.password}<p class="text-destructive text-sm">{$errors.password}</p>{/if}
			</div>
			<div class="flex flex-col gap-1.5">
				<Label for="invite-name">Nom affiché (optionnel)</Label>
				<Input id="invite-name" bind:value={$form.display_name} />
			</div>
			<div class="flex flex-col gap-1.5">
				<Label>Rôle</Label>
				<Select.Root type="single" bind:value={$form.role}>
					<Select.Trigger class="w-full">{userRoleLabels[$form.role]}</Select.Trigger>
					<Select.Content class="max-h-60">
						{#each userRoles as role (role)}
							<Select.Item value={role} label={userRoleLabels[role]} />
						{/each}
					</Select.Content>
				</Select.Root>
			</div>
			{#if serverError}<p class="text-destructive text-sm">{serverError}</p>{/if}
			<Dialog.Footer>
				<Button type="button" variant="outline" onclick={() => (open = false)}>Annuler</Button>
				<Button type="submit" disabled={$submitting}>
					{$submitting ? 'Envoi…' : 'Inviter'}
				</Button>
			</Dialog.Footer>
		</form>
	</Dialog.Content>
</Dialog.Root>
