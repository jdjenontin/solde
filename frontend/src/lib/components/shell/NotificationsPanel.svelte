<script lang="ts">
	import { goto } from '$app/navigation';
	import TrendingUp from '@lucide/svelte/icons/trending-up';
	import TrendingDown from '@lucide/svelte/icons/trending-down';
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import CalendarDays from '@lucide/svelte/icons/calendar-days';
	import Repeat from '@lucide/svelte/icons/repeat';
	import Target from '@lucide/svelte/icons/target';
	import * as Sheet from '#lib/components/ui/sheet/index.js';
	import { api } from '#lib/api/client.js';
	import type { components } from '#lib/api/schema.js';
	import { notificationMessage } from '#lib/insights.js';
	import { shell } from '#lib/state/shell.svelte.js';
	import { cn } from '#lib/utils.js';

	type NotificationRead = components['schemas']['NotificationRead'];
	type Kind = NotificationRead['kind'];

	let items = $state<NotificationRead[]>([]);
	let unreadOnly = $state(true);
	let loading = $state(false);

	const icons: Record<Kind, typeof TrendingUp> = {
		SPENDING_UP: TrendingUp,
		SPENDING_DOWN: TrendingDown,
		OVERSPENT: CircleAlert,
		LOW_BALANCE_AHEAD: CircleAlert,
		PRICE_INCREASE: TrendingUp,
		NEW_RECURRING: Repeat,
		BILL_DUE: CalendarDays,
		GOAL_REACHED: Target
	};

	async function load() {
		loading = true;
		const { data } = await api.GET('/api/v1/notifications', { params: { query: { unread: unreadOnly } } });
		if (data) {
			items = data.notifications;
			shell.unreadCount = data.unread_count;
		}
		loading = false;
	}

	$effect(() => {
		void unreadOnly;
		if (shell.notificationsOpen) load();
	});

	async function openItem(n: NotificationRead, href: string) {
		if (!n.read_at) await api.POST('/api/v1/notifications/{notification_id}/read', { params: { path: { notification_id: n.id } } });
		shell.notificationsOpen = false;
		await shell.refreshUnread();
		goto(href);
	}

	async function dismiss(n: NotificationRead) {
		await api.POST('/api/v1/notifications/{notification_id}/dismiss', { params: { path: { notification_id: n.id } } });
		await load();
	}

	async function readAll() {
		await api.POST('/api/v1/notifications/read-all');
		await load();
	}

	function when(iso: string): string {
		const minutes = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
		if (minutes < 60) return `${Math.max(1, minutes)} min`;
		const hours = Math.round(minutes / 60);
		if (hours < 24) return `${hours} h`;
		const days = Math.round(hours / 24);
		return days === 1 ? 'hier' : `${days} j`;
	}
</script>

<Sheet.Root bind:open={shell.notificationsOpen}>
	<Sheet.Content side="right" class="w-full gap-0 p-0 sm:max-w-md">
		<Sheet.Header class="flex-row items-center justify-between gap-3 px-5 pt-5 pb-3 pr-14">
			<Sheet.Title class="text-lg font-semibold">Notifications</Sheet.Title>
			<button type="button" class="text-positive text-[13px] hover:underline" onclick={readAll}>Tout marquer comme lu</button>
		</Sheet.Header>
		<div role="tablist" aria-label="Filtre" class="border-border-soft flex gap-1 border-b px-5 pb-3">
			<button
				type="button"
				role="tab"
				aria-selected={unreadOnly}
				class={cn('h-8 rounded-lg px-3 text-[13px]', unreadOnly ? 'bg-foreground text-background' : 'text-subtle-foreground')}
				onclick={() => (unreadOnly = true)}>Non lues · {shell.unreadCount}</button
			>
			<button
				type="button"
				role="tab"
				aria-selected={!unreadOnly}
				class={cn('h-8 rounded-lg px-3 text-[13px]', !unreadOnly ? 'bg-foreground text-background' : 'text-subtle-foreground')}
				onclick={() => (unreadOnly = false)}>Toutes</button
			>
		</div>
		<div class="flex-1 overflow-y-auto">
			{#each items as n (n.id)}
				{@const msg = notificationMessage(n)}
				{@const Icon = icons[n.kind]}
				<article class={cn('border-border-soft flex gap-3 border-b px-5 py-3.5', n.read_at && 'bg-surface-2 opacity-75')}>
					<span
						class={cn(
							'grid size-8 shrink-0 place-items-center rounded-lg',
							msg.tone === 'warn' ? 'bg-warning-bg text-negative' : 'bg-primary-tint text-positive'
						)}
					>
						<Icon class="size-4" />
					</span>
					<div class="flex min-w-0 flex-1 flex-col gap-1">
						<div class="flex justify-between gap-2">
							<span class="text-sm font-semibold">{msg.title}</span>
							<span class="text-muted-foreground shrink-0 text-xs">{when(n.created_at)}</span>
						</div>
						<p class="text-subtle-foreground text-[13px] leading-snug">{msg.body}</p>
						<div class="mt-0.5 flex gap-3 text-[13px]">
							<button type="button" class="text-positive hover:underline" onclick={() => openItem(n, msg.href)}>{msg.action}</button>
							<button type="button" class="text-muted-foreground hover:underline" onclick={() => dismiss(n)}>Ignorer</button>
						</div>
					</div>
					{#if !n.read_at}
						<span role="img" aria-label="Non lue" class="bg-primary mt-1.5 size-2 shrink-0 rounded-full"></span>
					{/if}
				</article>
			{:else}
				<p class="text-muted-foreground px-5 py-10 text-center text-sm">
					{loading ? 'Chargement…' : unreadOnly ? 'Tout est lu. Rien ne demande votre attention.' : 'Aucune notification.'}
				</p>
			{/each}
		</div>
		<div class="border-border-soft text-muted-foreground flex justify-between border-t px-5 py-3 text-[13px]">
			<span>Une notification ignorée ne revient pas.</span>
			<a href="/settings#notifications" class="text-positive hover:underline" onclick={() => (shell.notificationsOpen = false)}>Réglages</a>
		</div>
	</Sheet.Content>
</Sheet.Root>
