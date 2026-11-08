<script module lang="ts">
	export type TrendPoint = {
		key: string;
		/** Axis label, already localised (`Mars 2026`). */
		label: string;
		/** Signed integer centimes. */
		value: number;
	};
</script>

<script lang="ts">
	import Amount from '#lib/components/Amount.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import ChevronLeft from '@lucide/svelte/icons/chevron-left';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';

	let {
		points,
		caption,
		navigable = false,
		markers = [],
		onpick
	}: {
		points: TrendPoint[];
		/** What the hovered value *is* (`Valeur nette`) — a single series needs
		 *  no legend box, the caption names it. */
		caption: string;
		/** Step through the points one by one: ‹ › buttons beside the readout,
		 *  and ←/→ (Maj = ×7), Début/Fin once the chart has focus. */
		navigable?: boolean;
		/** Points to flag with a dashed rule and a short label (`A`, `B`). */
		markers?: { key: string; label: string }[];
		/** Called with the point under the pointer when the chart is clicked. */
		onpick?: (point: TrendPoint) => void;
	} = $props();

	// A fixed viewBox scaled by CSS: one coordinate system to reason about,
	// while `vector-effect` keeps the stroke 2px at any rendered width.
	const W = 720;
	const H = 180;
	const PAD_Y = 12;

	let hoveredIndex = $state<number | null>(null);
	// Where the ‹ › / arrow-key cursor sits, by key so a reload (a new range,
	// another interval) never leaves it on a different date; else the latest.
	let cursorKey = $state<string | null>(null);
	const cursorIndex = $derived(points.findIndex((p) => p.key === cursorKey));
	const activeIndex = $derived(
		hoveredIndex !== null
			? Math.min(hoveredIndex, points.length - 1)
			: cursorIndex === -1
				? points.length - 1
				: cursorIndex
	);
	const active = $derived(points[activeIndex]);

	const scale = $derived.by(() => {
		const values = points.map((p) => p.value);
		// Always include zero: a net-worth line that never touches the baseline
		// still needs it as the reference the eye reads magnitude against.
		const min = Math.min(0, ...values);
		const max = Math.max(0, ...values);
		const span = max - min || 1;
		return {
			x: (i: number) => (points.length === 1 ? W / 2 : (i / (points.length - 1)) * W),
			y: (v: number) => H - PAD_Y - ((v - min) / span) * (H - PAD_Y * 2),
			zeroY: H - PAD_Y - ((0 - min) / span) * (H - PAD_Y * 2)
		};
	});

	const linePath = $derived(
		points.map((p, i) => `${i === 0 ? 'M' : 'L'}${scale.x(i)},${scale.y(p.value)}`).join(' ')
	);
	const areaPath = $derived(
		points.length === 0
			? ''
			: `${linePath} L${scale.x(points.length - 1)},${scale.zeroY} L${scale.x(0)},${scale.zeroY} Z`
	);

	const markerLines = $derived(
		markers.flatMap((m) => {
			const index = points.findIndex((p) => p.key === m.key);
			return index === -1 ? [] : [{ ...m, x: scale.x(index) }];
		})
	);

	function indexAt(event: PointerEvent | MouseEvent): number {
		const rect = (event.currentTarget as SVGElement).getBoundingClientRect();
		const ratio = (event.clientX - rect.left) / rect.width;
		return Math.min(points.length - 1, Math.max(0, Math.round(ratio * (points.length - 1))));
	}

	function onPointerMove(event: PointerEvent) {
		hoveredIndex = indexAt(event);
	}

	function step(delta: number) {
		hoveredIndex = null;
		cursorKey = points[Math.min(points.length - 1, Math.max(0, activeIndex + delta))].key;
	}

	function onKeyDown(event: KeyboardEvent) {
		if (!navigable) return;
		const stride = event.shiftKey ? 7 : 1;
		if (event.key === 'ArrowLeft') step(-stride);
		else if (event.key === 'ArrowRight') step(stride);
		else if (event.key === 'Home') step(-points.length);
		else if (event.key === 'End') step(points.length);
		else return;
		event.preventDefault();
	}

	function onClick(event: MouseEvent) {
		if (!onpick) return;
		const point = points[indexAt(event)];
		cursorKey = point.key;
		onpick(point);
	}
</script>

{#if points.length === 0}
	<p class="text-muted-foreground text-sm">Pas encore de données.</p>
{:else}
	<div class="flex flex-col gap-3">
		<!-- The readout replaces a floating tooltip: same information, no
		     positioning to get wrong, and it works on touch. -->
		<div class="flex items-center gap-2">
			{#if navigable}
				<Button
					variant="ghost"
					size="icon-sm"
					aria-label="Point précédent"
					disabled={activeIndex === 0}
					onclick={() => step(-1)}
				>
					<ChevronLeft />
				</Button>
			{/if}
			<div class="flex min-w-0 flex-wrap items-baseline gap-x-2">
				<Amount cents={active.value} tone="balance" class="text-2xl font-semibold" />
				<span class="text-muted-foreground text-xs">
					{caption} · {active.label}
				</span>
			</div>
			{#if navigable}
				<Button
					variant="ghost"
					size="icon-sm"
					class="ml-auto"
					aria-label="Point suivant"
					disabled={activeIndex === points.length - 1}
					onclick={() => step(1)}
				>
					<ChevronRight />
				</Button>
			{/if}
		</div>

		<!-- Focusable only when `navigable`, and then its role is `slider` — the
		     check can't see through the dynamic role. -->
		<!-- svelte-ignore a11y_no_noninteractive_tabindex -->
		<svg
			viewBox={`0 0 ${W} ${H}`}
			class={[
				'h-40 w-full touch-none rounded-sm outline-none focus-visible:ring-2 focus-visible:ring-ring',
				onpick && 'cursor-crosshair'
			]}
			role={navigable ? 'slider' : 'img'}
			tabindex={navigable ? 0 : undefined}
			aria-label={navigable
				? caption
				: `${caption} : ${points.map((p) => `${p.label} ${p.value / 100} €`).join(', ')}`}
			aria-valuemin={navigable ? 0 : undefined}
			aria-valuemax={navigable ? points.length - 1 : undefined}
			aria-valuenow={navigable ? activeIndex : undefined}
			aria-valuetext={navigable ? `${active.label} : ${active.value / 100} €` : undefined}
			onpointermove={onPointerMove}
			onpointerleave={() => (hoveredIndex = null)}
			onkeydown={onKeyDown}
			onclick={onClick}
		>
			<line
				x1="0"
				x2={W}
				y1={scale.zeroY}
				y2={scale.zeroY}
				stroke="var(--border)"
				stroke-width="1"
				vector-effect="non-scaling-stroke"
			/>
			<path d={areaPath} fill="var(--primary)" opacity="0.1" />
			{#each markerLines as marker (marker.label)}
				<line
					x1={marker.x}
					x2={marker.x}
					y1="0"
					y2={H}
					stroke="var(--muted-foreground)"
					stroke-width="1"
					stroke-dasharray="4 3"
					vector-effect="non-scaling-stroke"
				/>
			{/each}
			<path
				d={linePath}
				fill="none"
				stroke="var(--primary)"
				stroke-width="2"
				stroke-linejoin="round"
				stroke-linecap="round"
				vector-effect="non-scaling-stroke"
			/>
			<line
				x1={scale.x(activeIndex)}
				x2={scale.x(activeIndex)}
				y1="0"
				y2={H}
				stroke="var(--border)"
				stroke-width="1"
				vector-effect="non-scaling-stroke"
			/>
			<!-- A ring of the card surface so the marker stays legible where it
			     crosses the line it sits on. -->
			<circle
				cx={scale.x(activeIndex)}
				cy={scale.y(active.value)}
				r="5"
				fill="var(--primary)"
				stroke="var(--card)"
				stroke-width="2"
				vector-effect="non-scaling-stroke"
			/>
		</svg>

		{#if markerLines.length > 0}
			<!-- Marker labels sit in HTML under the chart: SVG text would stretch
			     with the viewBox's non-uniform scaling. -->
			<div class="relative h-4 text-xs font-medium">
				{#each markerLines as marker (marker.label)}
					<span
						class="text-muted-foreground absolute -translate-x-1/2"
						style:left={`${(marker.x / W) * 100}%`}
					>
						{marker.label}
					</span>
				{/each}
			</div>
		{/if}

		<div class="text-muted-foreground flex justify-between text-xs">
			<span>{points[0].label}</span>
			<span>{points[points.length - 1].label}</span>
		</div>
	</div>
{/if}
