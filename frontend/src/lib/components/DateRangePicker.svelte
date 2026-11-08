<script lang="ts">
	import { parseDate } from '@internationalized/date';
	import type { DateRange } from 'bits-ui';
	import CalendarIcon from '@lucide/svelte/icons/calendar';
	import { Button } from '#lib/components/ui/button/index.js';
	import { RangeCalendar } from '#lib/components/ui/range-calendar/index.js';
	import * as Popover from '#lib/components/ui/popover/index.js';
	import { cn } from '#lib/utils.js';
	import { dateRangePresets, presetDateRange, type DateRangePresetId } from '#lib/date.js';

	// Dates flow through the app as plain ISO strings (`YYYY-MM-DD`) — this
	// component is the only place that touches @internationalized/date,
	// converting at its boundary.
	let {
		from = $bindable(''),
		to = $bindable(''),
		placeholder = 'Toute la période',
		class: className,
		onChange
	}: {
		from?: string;
		to?: string;
		placeholder?: string;
		class?: string;
		onChange?: () => void;
	} = $props();

	let open = $state(false);

	const rangeValue = $derived<DateRange>({
		start: from ? parseDate(from) : undefined,
		end: to ? parseDate(to) : undefined
	});

	function displayLabel(iso: string): string {
		const [y, m, d] = iso.split('-');
		return `${d}/${m}/${y}`;
	}

	const label = $derived.by(() => {
		if (from && to) return `${displayLabel(from)} – ${displayLabel(to)}`;
		if (from) return `À partir du ${displayLabel(from)}`;
		if (to) return `Jusqu'au ${displayLabel(to)}`;
		return placeholder;
	});

	// DASH-5 — one click for the ranges people actually ask for; the calendar
	// stays for anything custom.
	function applyPreset(preset: DateRangePresetId) {
		const range = presetDateRange(preset);
		from = range.from;
		to = range.to;
		onChange?.();
		open = false;
	}

	function handleChange(next: DateRange) {
		from = next.start ? next.start.toString() : '';
		to = next.end ? next.end.toString() : '';
		onChange?.();
		if (next.start && next.end) open = false;
	}
</script>

<Popover.Root bind:open>
	<Popover.Trigger>
		{#snippet child({ props })}
			<Button
				type="button"
				variant="outline"
				class={cn(
					'justify-start text-left font-normal',
					!from && !to && 'text-muted-foreground',
					className
				)}
				{...props}
			>
				<CalendarIcon class="size-4" />
				{label}
			</Button>
		{/snippet}
	</Popover.Trigger>
	<Popover.Content class="w-auto p-0" align="start">
		<div class="flex flex-col sm:flex-row">
			<div class="flex flex-row flex-wrap gap-1 border-b p-2 sm:flex-col sm:border-r sm:border-b-0">
				{#each dateRangePresets as preset (preset.id)}
					<Button
						type="button"
						variant="ghost"
						size="sm"
						class="justify-start font-normal"
						onclick={() => applyPreset(preset.id)}
					>
						{preset.label}
					</Button>
				{/each}
			</div>
			<RangeCalendar value={rangeValue} onValueChange={handleChange} locale="fr-FR" numberOfMonths={2} />
		</div>
	</Popover.Content>
</Popover.Root>
