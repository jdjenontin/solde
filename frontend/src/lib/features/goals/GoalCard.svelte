<script lang="ts" module>
	import type { components } from '#lib/api/schema.js';
	type GoalRead = components['schemas']['GoalRead'];

	/** Whole months from today until `target` (at least 1), or null. */
	export function monthsLeft(target: string | null, now = new Date()): number | null {
		if (!target) return null;
		const [y, m] = target.split('-').map(Number);
		return Math.max(1, (y - now.getFullYear()) * 12 + (m - 1 - now.getMonth()));
	}

	/** What to put aside each month to land on the target date. */
	export function monthlyNeed(goal: GoalRead): number | null {
		const months = monthsLeft(goal.target_date);
		const left = goal.target_amount - goal.progress;
		if (months === null || left <= 0) return null;
		return Math.ceil(left / months);
	}

	export type Pacing = 'ahead' | 'on-track' | 'behind' | null;

	/** Presentation-only: progress against the share of time elapsed since the
	 *  goal was created. Never stored, never authoritative. */
	export function pacing(goal: GoalRead, now = Date.now()): { pace: Pacing; elapsed: number | null } {
		if (goal.status !== 'ACTIVE' || !goal.target_date) return { pace: null, elapsed: null };
		const start = new Date(goal.created_at).getTime();
		const end = new Date(goal.target_date).getTime();
		if (end <= start) return { pace: null, elapsed: null };
		const elapsed = Math.min(1, Math.max(0, (now - start) / (end - start)));
		const done = goal.percent / 100;
		return { pace: done >= elapsed + 0.1 ? 'ahead' : done >= elapsed - 0.05 ? 'on-track' : 'behind', elapsed };
	}
</script>

<script lang="ts">
	import Ellipsis from '@lucide/svelte/icons/ellipsis';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Popover from '#lib/components/ui/popover/index.js';
	import { formatCentimes } from '#lib/money.js';
	import { formatDate } from '#lib/date.js';
	import { cn } from '#lib/utils.js';

	let {
		goal,
		envelopeName,
		assignedThisMonth,
		onFund,
		onEdit,
		onStatus,
		onDelete
	}: {
		goal: GoalRead;
		envelopeName: string;
		assignedThisMonth: number;
		onFund: (goal: GoalRead) => void;
		onEdit: (goal: GoalRead) => void;
		onStatus: (goal: GoalRead, status: GoalRead['status']) => void;
		onDelete: (goal: GoalRead) => void;
	} = $props();

	let menuOpen = $state(false);
	const { pace, elapsed } = $derived(pacing(goal));
	const need = $derived(monthlyNeed(goal));
	const badge = $derived(
		pace === 'ahead'
			? { label: 'En avance', cls: 'bg-positive-bg text-positive' }
			: pace === 'on-track'
				? { label: 'Dans les temps', cls: 'bg-positive-bg text-positive' }
				: pace === 'behind'
					? { label: 'En retard', cls: 'border-warning-border text-warning border' }
					: goal.status === 'COMPLETED'
						? { label: 'Atteint', cls: 'bg-muted text-subtle-foreground' }
						: null
	);
</script>

<article class="bg-card flex flex-col gap-3.5 rounded-2xl border p-4.5">
	<div class="flex items-start justify-between gap-2">
		<div class="min-w-0">
			<h2 class="truncate text-base font-semibold">{goal.name}</h2>
			<div class="text-muted-foreground mt-0.5 text-xs">Enveloppe {envelopeName}</div>
		</div>
		{#if badge}<span class={cn('shrink-0 rounded-full px-2 py-0.5 text-[11px] font-semibold', badge.cls)}>{badge.label}</span>{/if}
	</div>
	<div>
		<div class="flex items-baseline justify-between text-[13px]">
			<span><strong class="text-lg">{formatCentimes(goal.progress)}</strong> <span class="text-muted-foreground">/ {formatCentimes(goal.target_amount)}</span></span>
			<span class="text-subtle-foreground">{Math.round(goal.percent)} %</span>
		</div>
		<div class="bg-track relative mt-2 h-2 rounded-full">
			<div class="bg-primary absolute inset-y-0 left-0 rounded-full" style={`width: ${Math.min(100, Math.max(0, goal.percent))}%`}></div>
			{#if elapsed !== null}
				<div class="bg-foreground absolute -top-1 h-4 w-0.5 rounded-full" style={`left: ${(elapsed * 100).toFixed(1)}%`} title="Temps écoulé"></div>
			{/if}
		</div>
		<div class="text-muted-foreground mt-1.5 flex justify-between text-xs">
			<span>{elapsed !== null ? '│ temps écoulé' : ''}</span>
			<span>{goal.target_date ? formatDate(goal.target_date) : 'Sans date'}</span>
		</div>
	</div>
	<p class="text-subtle-foreground text-[13px]">
		{#if goal.status === 'COMPLETED'}
			Objectif atteint. Archivez-le pour libérer l’enveloppe, ou dépensez-la.
		{:else if need !== null}
			{formatCentimes(need)}/mois pour tenir la date · {formatCentimes(assignedThisMonth)} ce mois
		{:else if goal.progress >= goal.target_amount}
			Cible atteinte — marquez-le comme terminé.
		{:else}
			{formatCentimes(assignedThisMonth)} affectés ce mois
		{/if}
	</p>
	<div class="flex gap-2">
		<Button class="flex-1" size="sm" disabled={goal.status !== 'ACTIVE'} onclick={() => onFund(goal)}>Provisionner</Button>
		<Button variant="outline" size="sm" onclick={() => onEdit(goal)}>Modifier</Button>
		<Popover.Root bind:open={menuOpen}>
			<Popover.Trigger>
				{#snippet child({ props })}
					<Button {...props} variant="outline" size="icon-sm" aria-label={`Plus d’actions pour ${goal.name}`}><Ellipsis class="size-4" /></Button>
				{/snippet}
			</Popover.Trigger>
			<Popover.Content class="w-48 p-1" align="end">
				{#if goal.status !== 'COMPLETED'}<button type="button" class="hover:bg-muted w-full rounded-md px-2.5 py-2 text-left text-sm" onclick={() => { menuOpen = false; onStatus(goal, 'COMPLETED'); }}>Marquer comme atteint</button>{/if}
				{#if goal.status !== 'ACTIVE'}<button type="button" class="hover:bg-muted w-full rounded-md px-2.5 py-2 text-left text-sm" onclick={() => { menuOpen = false; onStatus(goal, 'ACTIVE'); }}>Réactiver</button>{/if}
				{#if goal.status !== 'ARCHIVED'}<button type="button" class="hover:bg-muted w-full rounded-md px-2.5 py-2 text-left text-sm" onclick={() => { menuOpen = false; onStatus(goal, 'ARCHIVED'); }}>Archiver</button>{/if}
				<button type="button" class="text-destructive hover:bg-warning-bg w-full rounded-md px-2.5 py-2 text-left text-sm" onclick={() => { menuOpen = false; onDelete(goal); }}>Supprimer…</button>
			</Popover.Content>
		</Popover.Root>
	</div>
</article>
