<script lang="ts">
	import { cn } from '#lib/utils.js';

	let {
		size = 24,
		variant = 'tile',
		class: className
	}: {
		size?: number;
		/** `tile` = the app icon (filled rounded square, knocked-out S) — use it
		 *  wherever the mark stands alone. `mark` = the bare S in
		 *  `currentColor`, for tinting against an existing surface. */
		variant?: 'tile' | 'mark';
		class?: string;
	} = $props();
</script>

<!-- The Solde monogram: an S drawn as two 270° elliptical arcs of one radius,
     round-capped — same geometry at every size, so it stays legible down to
     16px. Colours come from the tokens, never hardcoded (the static
     `favicon.svg` carries its own copy because it renders outside the app). -->
<svg
	width={size}
	height={size}
	viewBox="0 0 32 32"
	fill="none"
	role="img"
	aria-label="Solde"
	class={cn('shrink-0', className)}
>
	{#if variant === 'tile'}
		<rect width="32" height="32" rx="8" class="fill-foreground" />
		<path
			d="M22.5 11 A6 4.3 0 1 0 16 15.3 A6 4.3 0 1 1 9.5 19.6"
			class="stroke-background"
			stroke-width="3.3"
			stroke-linecap="round"
		/>
	{:else}
		<path
			d="M23 10 A7 5 0 1 0 16 15 A7 5 0 1 1 9 20"
			stroke="currentColor"
			stroke-width="4"
			stroke-linecap="round"
		/>
	{/if}
</svg>
