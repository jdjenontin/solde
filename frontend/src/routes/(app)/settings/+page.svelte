<script lang="ts">
	import { onMount } from 'svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Badge } from '#lib/components/ui/badge/index.js';
	import * as Card from '#lib/components/ui/card/index.js';
	import * as AlertDialog from '#lib/components/ui/alert-dialog/index.js';
	import * as Table from '#lib/components/ui/table/index.js';
	import { auth } from '#lib/state/auth.svelte.js';
	import { api, errorMessage } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';
	import { userRoleLabels } from '#lib/features/settings/schema.js';
	import InviteUserDialog from '#lib/features/settings/InviteUserDialog.svelte';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Switch } from '#lib/components/ui/switch/index.js';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import { setMode, userPrefersMode } from 'mode-watcher';
	import { formatDate } from '#lib/date.js';
	import { cn } from '#lib/utils.js';

	type NotificationPreferences = components['schemas']['NotificationPreferences'];
	type NotificationKind = components['schemas']['NotificationKind'];
	type BackupStatusRead = components['schemas']['BackupStatusRead'];

	// ── Notifications (NOTIF-1) ────────────────────────────────────────────
	const kinds: { kind: NotificationKind; label: string; hint: string }[] = [
		{ kind: 'BILL_DUE', label: 'Facture à échéance', hint: 'Avant une échéance à confirmer (les automatiques ne préviennent pas)' },
		{ kind: 'OVERSPENT', label: 'Enveloppe dépassée', hint: 'Dès qu’un reste passe sous zéro' },
		{ kind: 'LOW_BALANCE_AHEAD', label: 'Solde négatif prévu', hint: 'Quand la prévision à 90 jours passe sous zéro' },
		{ kind: 'PRICE_INCREASE', label: 'Hausse de prix d’un abonnement', hint: 'Comparée au prélèvement précédent' },
		{ kind: 'NEW_RECURRING', label: 'Nouvelle récurrence détectée', hint: 'Une seule fois par récurrence' },
		{ kind: 'SPENDING_UP', label: 'Dépense en hausse', hint: 'Par rapport à vos mois habituels' },
		{ kind: 'SPENDING_DOWN', label: 'Dépense en baisse', hint: 'La bonne nouvelle, aussi' },
		{ kind: 'GOAL_REACHED', label: 'Objectif atteint', hint: 'Une fois, quand la cible est atteinte' }
	];
	let prefs = $state<NotificationPreferences | null>(null);
	let prefsError = $state<string | null>(null);
	async function savePrefs(next: NotificationPreferences) {
		const previous = prefs;
		prefs = next;
		const { data, error: apiError } = await api.PUT('/api/v1/notifications/preferences', { body: next });
		if (apiError) {
			prefs = previous;
			prefsError = errorMessage(apiError, 'Impossible d’enregistrer les préférences.');
		} else prefs = data ?? next;
	}
	function toggleKind(kind: NotificationKind, on: boolean) {
		if (!prefs) return;
		const disabled = new Set(prefs.disabled_kinds ?? []);
		if (on) disabled.delete(kind);
		else disabled.add(kind);
		savePrefs({ ...prefs, disabled_kinds: [...disabled] });
	}

	// ── Mon compte (PATCH /auth/me) ────────────────────────────────────────
	let displayName = $state(auth.user?.display_name ?? '');
	let currentPassword = $state('');
	let newPassword = $state('');
	let profileMessage = $state<{ ok: boolean; text: string } | null>(null);
	async function saveProfile(event: SubmitEvent) {
		event.preventDefault();
		profileMessage = null;
		const body: components['schemas']['ProfileUpdate'] = { display_name: displayName.trim() || null };
		if (newPassword) {
			body.new_password = newPassword;
			body.current_password = currentPassword;
		}
		const { data, error: apiError } = await api.PATCH('/api/v1/auth/me', { body });
		if (apiError || !data) {
			profileMessage = { ok: false, text: newPassword ? 'Mot de passe actuel incorrect, ou nouveau mot de passe refusé.' : errorMessage(apiError, 'Impossible d’enregistrer.') };
			return;
		}
		auth.user = data;
		currentPassword = '';
		newPassword = '';
		profileMessage = { ok: true, text: 'Enregistré.' };
	}

	// ── Sauvegardes (admin) ────────────────────────────────────────────────
	let backup = $state<BackupStatusRead | null>(null);

	const themes = [
		{ v: 'light', l: 'Clair' },
		{ v: 'dark', l: 'Sombre' },
		{ v: 'system', l: 'Système' }
	] as const;

	type UserRead = components['schemas']['UserRead'];

	let users = $state<UserRead[]>([]);
	let loadingUsers = $state(false);
	let usersError = $state<string | null>(null);
	let inviteOpen = $state(false);

	let exporting = $state<'json' | 'csv' | null>(null);
	let exportError = $state<string | null>(null);

	/** The server names the file in `Content-Disposition`; fall back only if a
	 * proxy stripped the header. */
	function filenameFrom(response: Response, fallback: string): string {
		const match = /filename="([^"]+)"/.exec(response.headers.get('content-disposition') ?? '');
		return match ? match[1] : fallback;
	}

	async function exportData(format: 'json' | 'csv') {
		exporting = format;
		exportError = null;

		// `parseAs: 'blob'` because the payload is a download, not something the
		// page renders — the JSON variant can be large and the CSV one is a zip.
		const { data, error: apiError, response } = await api.GET('/api/v1/export', {
			params: { query: { format } },
			parseAs: 'blob'
		});

		if (apiError || !data) {
			exportError = errorMessage(apiError, "L'export a échoué.");
			exporting = null;
			return;
		}

		const url = URL.createObjectURL(data as Blob);
		const link = document.createElement('a');
		link.href = url;
		link.download = filenameFrom(response, `solde-export.${format === 'csv' ? 'zip' : 'json'}`);
		link.click();
		URL.revokeObjectURL(url);
		exporting = null;
	}

	const isAdmin = $derived(auth.user?.role === 'ADMIN');

	async function loadUsers() {
		loadingUsers = true;
		const { data, error: apiError } = await api.GET('/api/v1/users');
		if (apiError) {
			usersError = errorMessage(apiError, 'Impossible de charger les utilisateurs.');
		} else {
			users = data ?? [];
		}
		loadingUsers = false;
	}

	onMount(async () => {
		if (isAdmin) loadUsers();
		const [p, b] = await Promise.all([api.GET('/api/v1/notifications/preferences'), isAdmin ? api.GET('/api/v1/system/backup') : null]);
		prefs = p.data ?? null;
		backup = b?.data ?? null;
	});

	function handleInvited(user: UserRead) {
		users = [...users, user];
		inviteOpen = false;
	}

	// USR-3c — admin edits. The server refuses self-deactivation and touching
	// the last admin (422); the client only hides the obviously wrong buttons
	// and lets the error message carry the rest.
	type UserUpdate = components['schemas']['UserUpdate'];

	let updatingId = $state<string | null>(null);
	let pendingDeactivation = $state<UserRead | null>(null);

	async function patchUser(user: UserRead, body: UserUpdate) {
		updatingId = user.id;
		usersError = null;
		const { data, error: apiError } = await api.PATCH('/api/v1/users/{user_id}', {
			params: { path: { user_id: user.id } },
			body
		});
		if (apiError || !data) {
			usersError = errorMessage(apiError, "Impossible de modifier cet utilisateur.");
		} else {
			users = users.map((u) => (u.id === data.id ? data : u));
		}
		updatingId = null;
	}

	function isSelf(user: UserRead): boolean {
		return user.id === auth.user?.id;
	}

	async function confirmDeactivation() {
		const target = pendingDeactivation;
		pendingDeactivation = null;
		if (target) await patchUser(target, { is_active: false });
	}
</script>

{#snippet userActions(user: UserRead)}
	<div class="flex flex-wrap justify-end gap-1">
		{#if !isSelf(user)}
			{#if user.role === 'ADMIN'}
				<Button
					variant="ghost"
					size="sm"
					disabled={updatingId !== null}
					onclick={() => patchUser(user, { role: 'MEMBER' })}
				>
					Rétrograder
				</Button>
			{:else}
				<Button
					variant="ghost"
					size="sm"
					disabled={updatingId !== null}
					onclick={() => patchUser(user, { role: 'ADMIN' })}
				>
					Promouvoir admin
				</Button>
			{/if}
			{#if user.is_active}
				<Button
					variant="ghost"
					size="sm"
					class="text-destructive"
					disabled={updatingId !== null}
					onclick={() => (pendingDeactivation = user)}
				>
					Désactiver
				</Button>
			{:else}
				<Button
					variant="outline"
					size="sm"
					disabled={updatingId !== null}
					onclick={() => patchUser(user, { is_active: true })}
				>
					Réactiver
				</Button>
			{/if}
		{/if}
	</div>
{/snippet}

<div class="flex flex-col gap-5">
	<PageHeader title="Réglages" />
	<nav aria-label="Sections des réglages" class="flex flex-wrap gap-1.5 text-[13px]">
		{#each [['#preferences', 'Préférences'], ['#notifications', 'Notifications'], ['#me', 'Mon compte'], ['#data', 'Données & sauvegardes'], ...(isAdmin ? [['#users', 'Utilisateurs']] : [])] as [href, label] (href)}
			<a {href} class="bg-card text-subtle-foreground hover:text-foreground rounded-full border px-3 py-1.5">{label}</a>
		{/each}
	</nav>

	<Card.Root id="preferences" class="scroll-mt-6">
		<Card.Header><Card.Title>Préférences</Card.Title></Card.Header>
		<Card.Content class="flex flex-col gap-4 text-sm">
			<div class="flex flex-wrap items-center justify-between gap-3">
				<div><div class="font-medium">Thème</div><div class="text-muted-foreground text-[13px]">Suit le système tant que vous n’avez pas choisi</div></div>
				<div role="radiogroup" aria-label="Thème" class="bg-secondary flex gap-0.5 rounded-[10px] p-[3px]">
					{#each themes as t (t.v)}
						<button type="button" role="radio" aria-checked={userPrefersMode.current === t.v} class={cn('h-8 rounded-lg px-3.5 text-[13px]', userPrefersMode.current === t.v ? 'bg-card font-semibold shadow-xs' : 'text-subtle-foreground')} onclick={() => setMode(t.v)}>{t.l}</button>
					{/each}
				</div>
			</div>
			<div class="border-border-soft flex items-center justify-between gap-3 border-t pt-3.5"><div><div class="font-medium">Langue</div><div class="text-muted-foreground text-[13px]">Seul le français est disponible pour l’instant</div></div><span>Français</span></div>
			<div class="border-border-soft flex items-center justify-between gap-3 border-t pt-3.5"><div><div class="font-medium">Devise</div><div class="text-muted-foreground text-[13px]">Tous les comptes sont en euros</div></div><span>EUR · 1 234,56 €</span></div>
		</Card.Content>
	</Card.Root>

	<Card.Root id="notifications" class="scroll-mt-6">
		<Card.Header><Card.Title>Notifications dans l’application</Card.Title><Card.Description>Ce qui peut allumer la cloche. Une notification ignorée ne revient pas.</Card.Description></Card.Header>
		<Card.Content class="flex flex-col text-sm">
			{#if prefs}
				{#each kinds as k (k.kind)}
					<label class="border-border-soft flex min-h-12 items-center justify-between gap-3 border-t py-1.5 first:border-t-0">
						<span><span class="block">{k.label}</span><span class="text-muted-foreground block text-xs">{k.hint}</span></span>
						<Switch checked={!(prefs.disabled_kinds ?? []).includes(k.kind)} onCheckedChange={(v) => toggleKind(k.kind, v)} />
					</label>
				{/each}
				<label class="border-border-soft flex items-center justify-between gap-3 border-t pt-3">
					<span>Prévenir les factures <span class="text-muted-foreground">jours avant</span></span>
					<Input type="number" min="0" max="30" class="w-20 text-right" value={String(prefs.bill_due_days)} onchange={(e) => savePrefs({ ...prefs!, bill_due_days: Math.max(0, Math.min(30, Number((e.currentTarget as HTMLInputElement).value) || 0)) })} />
				</label>
			{:else}
				<p class="text-muted-foreground">Chargement…</p>
			{/if}
			{#if prefsError}<p role="alert" class="text-destructive mt-2">{prefsError}</p>{/if}
		</Card.Content>
	</Card.Root>

	<Card.Root id="me" class="scroll-mt-6">
		<Card.Header><Card.Title>Mon compte</Card.Title><Card.Description>{auth.user?.email} · {auth.user ? userRoleLabels[auth.user.role] : ''}</Card.Description></Card.Header>
		<Card.Content>
			<form onsubmit={saveProfile} class="grid gap-3 sm:grid-cols-3">
				<label class="flex flex-col gap-1.5 text-xs font-medium">Nom affiché<Input bind:value={displayName} autocomplete="name" /></label>
				<label class="flex flex-col gap-1.5 text-xs font-medium">Mot de passe actuel<Input type="password" bind:value={currentPassword} autocomplete="current-password" /></label>
				<label class="flex flex-col gap-1.5 text-xs font-medium">Nouveau mot de passe<Input type="password" bind:value={newPassword} autocomplete="new-password" /></label>
				<div class="flex items-center gap-3 sm:col-span-3">
					<Button type="submit" disabled={!!newPassword && !currentPassword}>Enregistrer</Button>
					{#if profileMessage}<span role="status" class={profileMessage.ok ? 'text-positive text-sm' : 'text-destructive text-sm'}>{profileMessage.text}</span>{/if}
				</div>
			</form>
		</Card.Content>
	</Card.Root>

	<Card.Root id="data" class="scroll-mt-6">
		<Card.Header>
			<Card.Title>Exporter mes données</Card.Title>
			<Card.Description>
				Toutes vos données : comptes, catégories, transactions, budgets et objectifs.
			</Card.Description>
		</Card.Header>
		<Card.Content class="flex flex-col gap-3">
			{#if exportError}
				<p class="text-destructive text-sm">{exportError}</p>
			{/if}
			<div class="flex flex-wrap gap-2">
				<Button
					variant="outline"
					size="sm"
					disabled={exporting !== null}
					onclick={() => exportData('csv')}
				>
					{exporting === 'csv' ? 'Export en cours…' : 'CSV (archive zip)'}
				</Button>
				<Button
					variant="outline"
					size="sm"
					disabled={exporting !== null}
					onclick={() => exportData('json')}
				>
					{exporting === 'json' ? 'Export en cours…' : 'JSON'}
				</Button>
			</div>
			<p class="text-muted-foreground text-xs">
				L'archive CSV contient un fichier par table. Les montants sont en centimes.
			</p>
		</Card.Content>
	</Card.Root>

	{#if isAdmin}
		<Card.Root>
			<Card.Header><Card.Title>Sauvegardes</Card.Title><Card.Description>Base complète, pièces jointes comprises. La restauration se fait sur le serveur : <code class="font-mono">just restore FICHIER</code>.</Card.Description></Card.Header>
			<Card.Content class="text-sm">
				{#if backup?.last_backup_at}
					<p>Dernière sauvegarde : <strong>{formatDate(backup.last_backup_at)}</strong>{backup.filename ? ` · ${backup.filename}` : ''}{backup.size_bytes ? ` · ${(backup.size_bytes / 1024 / 1024).toFixed(1).replace('.', ',')} Mo` : ''}</p>
				{:else}
					<p class="text-negative">Aucune sauvegarde enregistrée. Lancez <code class="font-mono">just backup</code> ou activez le profil compose <code class="font-mono">backup</code>.</p>
				{/if}
			</Card.Content>
		</Card.Root>
	{/if}

	{#if isAdmin}
		<Card.Root id="users" class="scroll-mt-6">
			<Card.Header>
				<Card.Title class="flex items-center justify-between gap-2">
					<span>Utilisateurs</span>
					<Button size="sm" onclick={() => (inviteOpen = true)}>Inviter</Button>
				</Card.Title>
			</Card.Header>
			<Card.Content>
				{#if usersError}
					<p class="text-destructive text-sm">{usersError}</p>
				{/if}
				{#if loadingUsers}
					<p class="text-muted-foreground text-sm">Chargement…</p>
				{:else}
					<div class="hidden rounded-xl border sm:block">
						<Table.Root>
							<Table.Header>
								<Table.Row>
									<Table.Head>Email</Table.Head>
									<Table.Head>Nom</Table.Head>
									<Table.Head>Rôle</Table.Head>
									<Table.Head>Statut</Table.Head>
									<Table.Head class="text-right">Actions</Table.Head>
								</Table.Row>
							</Table.Header>
							<Table.Body>
								{#each users as user (user.id)}
									<Table.Row>
										<Table.Cell>{user.email}</Table.Cell>
										<Table.Cell>{user.display_name ?? '—'}</Table.Cell>
										<Table.Cell>{userRoleLabels[user.role]}</Table.Cell>
										<Table.Cell>
											<Badge variant={user.is_active ? 'secondary' : 'outline'}>
												{user.is_active ? 'Actif' : 'Désactivé'}
											</Badge>
										</Table.Cell>
										<Table.Cell class="text-right">{@render userActions(user)}</Table.Cell>
									</Table.Row>
								{/each}
							</Table.Body>
						</Table.Root>
					</div>

					<div class="flex flex-col gap-2 sm:hidden">
						{#each users as user (user.id)}
							<div class="rounded-xl border p-3">
								<div class="flex items-center justify-between gap-2">
									<p class="truncate text-sm font-medium">{user.email}</p>
									<Badge variant={user.is_active ? 'secondary' : 'outline'}>
										{user.is_active ? 'Actif' : 'Désactivé'}
									</Badge>
								</div>
								<p class="text-muted-foreground mt-1 text-xs">
									{user.display_name ?? '—'} · {userRoleLabels[user.role]}
								</p>
								<div class="mt-2">{@render userActions(user)}</div>
							</div>
						{/each}
					</div>
				{/if}
			</Card.Content>
		</Card.Root>
	{/if}
</div>

<InviteUserDialog bind:open={inviteOpen} onSaved={handleInvited} />

<AlertDialog.Root
	open={pendingDeactivation !== null}
	onOpenChange={(open) => {
		if (!open) pendingDeactivation = null;
	}}
>
	<AlertDialog.Content>
		<AlertDialog.Header>
			<AlertDialog.Title>Désactiver ce compte ?</AlertDialog.Title>
			<AlertDialog.Description>
				{pendingDeactivation?.email} ne pourra plus se connecter et ses sessions en cours seront
				refusées dès la prochaine requête. Ses données sont conservées ; vous pourrez le réactiver.
			</AlertDialog.Description>
		</AlertDialog.Header>
		<AlertDialog.Footer>
			<AlertDialog.Cancel>Annuler</AlertDialog.Cancel>
			<AlertDialog.Action variant="destructive" onclick={confirmDeactivation}>
				Désactiver
			</AlertDialog.Action>
		</AlertDialog.Footer>
	</AlertDialog.Content>
</AlertDialog.Root>
