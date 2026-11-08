<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import AppRail from '#lib/components/shell/AppRail.svelte';
	import MobileHeader from '#lib/components/shell/MobileHeader.svelte';
	import MobileTabs from '#lib/components/shell/MobileTabs.svelte';
	import MoreSheet from '#lib/components/shell/MoreSheet.svelte';
	import CommandPalette from '#lib/components/shell/CommandPalette.svelte';
	import NotificationsPanel from '#lib/components/shell/NotificationsPanel.svelte';
	import { sections, settingsSection } from '#lib/nav.js';
	import { auth } from '#lib/state/auth.svelte.js';
	import { shell } from '#lib/state/shell.svelte.js';

	let { children } = $props();

	$effect(() => {
		auth.refresh().then(async () => {
			if (!auth.user) {
				goto('/login');
				return;
			}
			await shell.refresh();
			// A brand-new instance has nothing to show: send it through setup
			// once, rather than rendering a page of zeros.
			if (shell.accounts.length === 0 && page.url.pathname !== '/welcome') goto('/welcome');
		});
	});

	// Keep the bell honest without polling hard: re-read on every navigation.
	$effect(() => {
		void page.url.pathname;
		if (auth.user) shell.refreshUnread();
	});

	async function handleLogout() {
		await auth.logout();
		await goto('/login');
	}

	const userLabel = $derived(auth.user ? (auth.user.display_name ?? auth.user.email) : '');

	// NFR-7 — global shortcuts. Never while typing; ⌘K works everywhere.
	const goKeys = new Map<string, string>(
		[...sections, settingsSection].flatMap((s) => ('key' in s ? [[s.key, s.href] as [string, string]] : []))
	);
	goKeys.set('h', '/');
	let pendingG = false;
	let gTimer: ReturnType<typeof setTimeout> | undefined;

	function typing(target: EventTarget | null): boolean {
		const el = target as HTMLElement | null;
		return !!el && (el.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName));
	}

	function onkeydown(event: KeyboardEvent) {
		if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
			event.preventDefault();
			shell.commandOpen = !shell.commandOpen;
			return;
		}
		if (event.metaKey || event.ctrlKey || event.altKey || typing(event.target)) return;
		if (shell.commandOpen || shell.notificationsOpen || document.querySelector('[role="dialog"]')) return;
		const key = event.key.toLowerCase();
		if (pendingG) {
			pendingG = false;
			clearTimeout(gTimer);
			const href = goKeys.get(key);
			if (href) {
				event.preventDefault();
				goto(href);
			}
			return;
		}
		switch (key) {
			case 'g':
				pendingG = true;
				gTimer = setTimeout(() => (pendingG = false), 1200);
				break;
			case 'n':
				event.preventDefault();
				goto('/transactions?new=1');
				break;
			case 'i':
				event.preventDefault();
				goto('/import');
				break;
			case 'm':
				event.preventDefault();
				goto('/budget?move=1');
				break;
			case '/':
				// Pages with a list search listen for this and focus it.
				if (window.dispatchEvent(new CustomEvent('solde:focus-search', { cancelable: true })) === false) {
					event.preventDefault();
				}
				break;
			case '?':
				event.preventDefault();
				shell.commandOpen = true;
				break;
		}
	}
</script>

<svelte:window {onkeydown} />

{#if auth.isLoading}
	<div class="text-muted-foreground flex min-h-svh items-center justify-center">Chargement…</div>
{:else if auth.user && page.url.pathname === '/welcome'}
	<main class="min-h-svh px-4 sm:px-6">{@render children()}</main>
{:else if auth.user}
	<div class="flex min-h-svh">
		<AppRail class="hidden lg:flex" {userLabel} onLogout={handleLogout} />
		<!-- `min-w-0`: a flex child defaults to `min-width: auto` and refuses to
		     shrink below its content, so a wide table would scroll the whole page
		     sideways instead of inside its own `overflow-x-auto` box. -->
		<div class="flex min-w-0 flex-1 flex-col">
			<MobileHeader class="lg:hidden" />
			<main class="min-w-0 flex-1 px-4 pt-5 pb-28 sm:px-6 lg:px-10 lg:pt-6 lg:pb-12">
				{@render children()}
			</main>
		</div>
		<MobileTabs class="lg:hidden" />
	</div>
	<MoreSheet onLogout={handleLogout} />
	<CommandPalette />
	<NotificationsPanel />
{/if}
