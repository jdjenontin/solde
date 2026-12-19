<script lang="ts">
	import { parseDate, type DateValue } from '@internationalized/date';
	import CalendarIcon from '@lucide/svelte/icons/calendar';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Calendar } from '#lib/components/ui/calendar/index.js';
	import * as Popover from '#lib/components/ui/popover/index.js';
	import { cn } from '#lib/utils.js';

	// Dates flow through the app as plain ISO strings (`YYYY-MM-DD`, what the
	// API and superforms expect) — this component is the only place that
	// touches @internationalized/date, converting at its boundary.
	let {
		value = $bindable(''),
		id,
		disabled = false,
		placeholder = 'jj/mm/aaaa',
		max,
		class: className
	}: {
		value?: string;
		id?: string;
		disabled?: boolean;
		placeholder?: string;
		/** Latest selectable day, ISO — for facts that can't be in the future. */
		max?: string;
		class?: string;
	} = $props();

	let open = $state(false);

	const calendarValue = $derived<DateValue | undefined>(value ? parseDate(value) : undefined);

	function displayLabel(iso: string): string {
		const [y, m, d] = iso.split('-');
		return `${d}/${m}/${y}`;
	}

	function handleChange(next: DateValue | undefined) {
		value = next ? next.toString() : '';
		if (next) open = false;
	}
</script>

<Popover.Root bind:open>
	<Popover.Trigger {disabled}>
		{#snippet child({ props })}
			<Button
				{id}
				type="button"
				variant="outline"
				{disabled}
				class={cn(
					'w-full justify-start text-left font-normal',
					!value && 'text-muted-foreground',
					className
				)}
				{...props}
			>
				<CalendarIcon class="size-4" />
				{value ? displayLabel(value) : placeholder}
			</Button>
		{/snippet}
	</Popover.Trigger>
	<Popover.Content class="w-auto p-0" align="start">
		<Calendar
			type="single"
			value={calendarValue}
			onValueChange={handleChange}
			maxValue={max ? parseDate(max) : undefined}
			locale="fr-FR"
		/>
	</Popover.Content>
</Popover.Root>
