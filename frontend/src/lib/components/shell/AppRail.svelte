<script lang="ts">
	import { page } from '$app/state';
	import { mode, toggleMode } from 'mode-watcher';
	import Bell from '@lucide/svelte/icons/bell';
	import Search from '@lucide/svelte/icons/search';
	import Moon from '@lucide/svelte/icons/moon';
	import Sun from '@lucide/svelte/icons/sun';
	import LogOut from '@lucide/svelte/icons/log-out';
	import Logo from '#lib/components/Logo.svelte';
	import { sections, settingsSection, activeSectionId } from '#lib/nav.js';
	import { shell } from '#lib/state/shell.svelte.js';
	import { formatCentimes } from '#lib/money.js';
	import { cn } from '#lib/utils.js';

	let {
		userLabel,
		onLogout,
		class: className
	}: { userLabel: string; onLogout: () => void; class?: string } = $props();

	const active = $derived(activeSectionId(page.url.pathname));
	const initials = $derived(
		userLabel
			.trim()
			.split(/\s+/)
			.slice(0, 2)
			.map((p) => p[0]?.toUpperCase())
			.join('') || '?'
	);
	// The rail lists only the accounts that feed the budget: they are the ones
	// whose balance changes day to day. The rest live on Comptes.
	const budgetAccounts = $derived(shell.accounts.filter((a) => a.on_budget).slice(0, 5));
	const themeLabel = $derived(mode.current === 'dark' ? 'Passer au thème clair' : 'Passer au thème sombre');

	const itemClass = (on: boolean) =>
		cn(
			'flex min-h-10 items-center gap-3 rounded-lg px-2.5 text-sm transition-colors',
			on
				? 'bg-accent text-foreground font-semibold'
				: 'text-subtle-foreground hover:bg-accent/60 hover:text-foreground font-medium'
		);
</script>

<aside
	class={cn(
		'bg-card sticky top-0 flex h-svh w-60 shrink-0 flex-col gap-5 overflow-y-auto border-r px-3.5 py-5',
		className
	)}
>
	<div class="flex items-center gap-2.5 px-1.5">
		<Logo size={26} />
		<span class="flex-1 text-lg font-bold tracking-tight">Solde</span>
		<button
			type="button"
			class="text-subtle-foreground hover:bg-accent relative grid size-10 place-items-center rounded-lg"
			aria-label={shell.unreadCount ? `Notifications, ${shell.unreadCount} non lues` : 'Notifications'}
			onclick={() => (shell.notificationsOpen = true)}
		>
			<Bell class="size-[18px]" />
			{#if shell.unreadCount}
				<span
					class="bg-negative-strong absolute top-1.5 right-1.5 min-w-4 rounded-full px-1 text-center text-[10px] leading-4 font-bold text-white"
					>{shell.unreadCount}</span
				>
			{/if}
		</button>
	</div>

	<button
		type="button"
		class="text-muted-foreground hover:border-input flex h-10 items-center gap-2.5 rounded-lg border px-2.5 text-left text-sm"
		onclick={() => (shell.commandOpen = true)}
	>
		<Search class="size-4" />
		<span class="flex-1">Rechercher…</span>
		<kbd class="rounded border px-1.5 font-mono text-[11px]">⌘K</kbd>
	</button>

	<nav aria-label="Navigation principale" class="flex flex-col gap-0.5">
		{#each sections as item (item.id)}
			<a
				href={item.href}
				aria-current={active === item.id ? 'page' : undefined}
				class={itemClass(active === item.id)}
			>
				<item.icon class="size-[18px]" />
				<span class="flex-1">{item.label}</span>
				{#if item.id === 'import' && shell.importDraft}
					<span class="bg-primary text-primary-foreground rounded-full px-2 py-0.5 text-[11px] font-semibold"
						>{shell.importDraft.rows}</span
					>
				{/if}
			</a>
		{/each}
	</nav>

	{#if budgetAccounts.length}
		<div class="border-border-soft flex flex-col gap-0.5 border-t pt-3">
			<div class="text-muted-foreground px-2.5 pb-1.5 text-[11px] font-semibold tracking-wider uppercase">
				Comptes budgétés
			</div>
			{#each budgetAccounts as account (account.id)}
				<a
					href={`/accounts/${account.id}`}
					class="text-subtle-foreground hover:bg-accent/60 flex justify-between gap-2 rounded-lg px-2.5 py-1.5 text-[13px]"
				>
					<span class="truncate">{account.name}</span>
					<span class={account.balance < 0 && !account.is_liability ? 'text-negative' : 'text-foreground'}
						>{formatCentimes(account.balance)}</span
					>
				</a>
			{/each}
			<a href="/accounts" class="text-positive px-2.5 py-1.5 text-[13px] hover:underline">Tous les comptes</a>
		</div>
	{/if}

	<div class="flex-1"></div>

	<div class="border-border-soft flex flex-col gap-0.5 border-t pt-3">
		<a
			href={settingsSection.href}
			aria-current={active === 'settings' ? 'page' : undefined}
			class={itemClass(active === 'settings')}
		>
			<settingsSection.icon class="size-[18px]" />{settingsSection.label}
		</a>
		<div class="flex items-center gap-2.5 px-1.5 pt-2">
			<span
				aria-hidden="true"
				class="bg-accent text-subtle-foreground grid size-8 shrink-0 place-items-center rounded-full text-xs font-semibold"
				>{initials}</span
			>
			<span class="text-subtle-foreground min-w-0 flex-1 truncate text-[13px]">{userLabel}</span>
			<button
				type="button"
				class="text-subtle-foreground hover:bg-accent grid size-9 place-items-center rounded-lg"
				aria-label={themeLabel}
				title={themeLabel}
				onclick={toggleMode}
			>
				{#if mode.current === 'dark'}<Sun class="size-[17px]" />{:else}<Moon class="size-[17px]" />{/if}
			</button>
			<button
				type="button"
				class="text-subtle-foreground hover:bg-accent grid size-9 place-items-center rounded-lg"
				aria-label="Se déconnecter"
				title="Se déconnecter"
				onclick={onLogout}
			>
				<LogOut class="size-[17px]" />
			</button>
		</div>
	</div>
</aside>
