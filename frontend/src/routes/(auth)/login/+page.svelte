<script lang="ts">
	import { goto } from '$app/navigation';
		import Logo from '#lib/components/Logo.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import { auth } from '#lib/state/auth.svelte.js';
	import { defaults, superForm } from 'sveltekit-superforms';
	import { zod4 } from 'sveltekit-superforms/adapters';
	import { loginSchema } from './schema';

	let serverError = $state<string | null>(null);

	const { form, errors, enhance, submitting } = superForm(defaults(zod4(loginSchema)), {
		SPA: true,
		validators: zod4(loginSchema),
		async onUpdate({ form }) {
			if (!form.valid) return;
			serverError = null;
			try {
				await auth.login(form.data.email, form.data.password);
				await goto('/');
			} catch (err) {
				serverError = err instanceof Error ? err.message : 'Connexion impossible.';
			}
		}
	});
</script>

<div class="grid min-h-svh lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
	<aside class="bg-inverse text-inverse-foreground hidden flex-col justify-between p-10 lg:flex">
		<div class="flex items-center gap-2.5"><Logo size={32} class="[&_rect]:fill-inverse-foreground [&_path]:stroke-inverse" /><span class="text-[17px] font-semibold">Solde</span></div>
		<div class="max-w-md">
			<p class="text-[28px] leading-tight font-semibold tracking-tight">Chaque euro a un rôle.<br />Vous savez toujours ce qui reste.</p>
			<p class="text-inverse-muted mt-4 text-[15px]">Budget par enveloppes, import bancaire sans doublon, rapprochement prouvé. Hébergé chez vous.</p>
		</div>
		<p class="text-inverse-muted text-xs">Vos données ne quittent pas ce serveur.</p>
	</aside>

	<div class="flex items-center justify-center p-6">
		<div class="w-full max-w-sm">
			<div class="mb-8 flex items-center gap-2.5 lg:hidden"><Logo size={32} /><span class="text-[17px] font-semibold">Solde</span></div>
			<h1 class="text-[24px] font-semibold tracking-tight">Connexion</h1>
			<p class="text-muted-foreground mt-1.5 text-sm">Utilisez les identifiants fournis par votre administrateur.</p>
			<form method="POST" use:enhance class="mt-7 flex flex-col gap-4">
				<div class="flex flex-col gap-1.5">
					<Label for="email">Email</Label>
					<Input id="email" name="email" type="email" autocomplete="email" bind:value={$form.email} />
					{#if $errors.email}
						<p class="text-destructive text-sm">{$errors.email}</p>
					{/if}
				</div>
				<div class="flex flex-col gap-1.5">
					<Label for="password">Mot de passe</Label>
					<Input
						id="password"
						name="password"
						type="password"
						autocomplete="current-password"
						bind:value={$form.password}
					/>
					{#if $errors.password}
						<p class="text-destructive text-sm">{$errors.password}</p>
					{/if}
				</div>
				{#if serverError}
					<p role="alert" class="border-warning-border bg-warning-bg text-warning-foreground rounded-[10px] border px-3 py-2 text-sm">{serverError}</p>
				{/if}
				<Button type="submit" size="lg" disabled={$submitting} class="mt-2">
					{$submitting ? 'Connexion…' : 'Se connecter'}
				</Button>
			</form>
			<p class="text-subtle-foreground mt-6 text-xs">Mot de passe oublié ? Demandez à l’administrateur de le réinitialiser.</p>
		</div>
	</div>
</div>
