<script lang="ts">
	import { cn } from '#lib/utils.js';
	import { ENVELOPE_CHIP, type EnvelopeKind } from '#lib/envelope.js';

	let { kind, class: className }: { kind: EnvelopeKind; class?: string } = $props();

	// Dépassé = filled orange (a problem), Rythme = outlined orange (a
	// heads-up), Épuisé = quiet grey (spent on purpose is not a problem).
	const tone: Record<EnvelopeKind, string> = {
		ok: '',
		over: 'bg-negative-bg text-negative',
		pace: 'border-warning-border text-warning border',
		spent: 'bg-muted text-subtle-foreground'
	};
</script>

{#if ENVELOPE_CHIP[kind]}
	<span class={cn('rounded-full px-1.5 py-px text-[11px] font-semibold whitespace-nowrap', tone[kind], className)}
		>{ENVELOPE_CHIP[kind]}</span
	>
{/if}
