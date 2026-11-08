<script lang="ts" module>
	export interface SearchOption {
		value: string;
		label: string;
		/** Heading the option sits under; consecutive options sharing one are
		 *  rendered as a group, and searching a heading lists its options. */
		group?: string;
		/** Right-aligned secondary text — an envelope's available amount… */
		hint?: string;
	}

	/** Case- and accent-insensitive, so « epargne » finds « Épargne ». */
	export const fold = (text: string) => text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
</script>

<script lang="ts">
	import type { Snippet } from 'svelte';
	import { Command } from 'bits-ui';
	import CheckIcon from '@lucide/svelte/icons/check';
	import ChevronDownIcon from '@lucide/svelte/icons/chevron-down';
	import SearchIcon from '@lucide/svelte/icons/search';
	import * as Popover from '#lib/components/ui/popover/index.js';
	import { cn } from '#lib/utils.js';

	// A Select with a search box: same trigger look, but the list filters as
	// you type. For lists that grow with the user's data (categories, payees,
	// tags) — short fixed enums stay on the plain Select.
	let {
		value = $bindable(''),
		options,
		placeholder = 'Choisir',
		searchPlaceholder = 'Rechercher…',
		onValueChange,
		id,
		disabled = false,
		class: className,
		contentClass,
		'aria-label': ariaLabel,
		display
	}: {
		value?: string;
		options: SearchOption[];
		placeholder?: string;
		searchPlaceholder?: string;
		onValueChange?: (value: string) => void;
		id?: string;
		disabled?: boolean;
		class?: string;
		contentClass?: string;
		'aria-label'?: string;
		/** Replaces the trigger's label, for richer triggers. */
		display?: Snippet;
	} = $props();

	let open = $state(false);
	let query = $state('');
	// Command keys items by value; prefix so an empty "Tous / Aucune" value
	// is still a real key.
	const key = (v: string) => `o:${v}`;
	let highlighted = $state('');

	const selected = $derived(options.find((o) => o.value === value));
	const shown = $derived.by(() => {
		const q = fold(query.trim());
		if (!q) return options;
		return options.filter((o) => fold(o.label).includes(q) || (o.group !== undefined && fold(o.group).includes(q)));
	});
	const blocks = $derived.by(() => {
		const out: { group?: string; items: SearchOption[] }[] = [];
		for (const o of shown) {
			const last = out.at(-1);
			if (last && last.group === o.group) last.items.push(o);
			else out.push({ group: o.group, items: [o] });
		}
		return out;
	});

	$effect(() => {
		if (open) highlighted = selected ? key(selected.value) : '';
		else query = '';
	});

	function choose(v: string) {
		open = false;
		if (v === value) return;
		value = v;
		onValueChange?.(v);
	}
</script>

{#snippet item(o: SearchOption)}
	<Command.Item
		value={key(o.value)}
		onSelect={() => choose(o.value)}
		class="data-selected:bg-accent data-selected:text-accent-foreground relative flex w-full cursor-default items-center gap-2 rounded-sm py-1.5 pr-8 pl-2 text-sm outline-hidden select-none"
	>
		<span class="min-w-0 flex-1 truncate">{o.label}</span>
		{#if o.hint}<span class="text-muted-foreground shrink-0 text-xs">{o.hint}</span>{/if}
		{#if o.value === value}
			<span class="absolute end-2 flex size-3.5 items-center justify-center"><CheckIcon class="size-4" /></span>
		{/if}
	</Command.Item>
{/snippet}

<Popover.Root bind:open>
	<Popover.Trigger {disabled}>
		{#snippet child({ props })}
			<button
				{...props}
				type="button"
				{id}
				aria-label={ariaLabel}
				data-slot="select-trigger"
				data-size="default"
				data-placeholder={selected ? undefined : ''}
				class={cn(
					'border-input data-placeholder:text-muted-foreground dark:bg-input/30 dark:hover:bg-input/50 focus-visible:border-ring focus-visible:ring-ring/50 aria-invalid:ring-destructive/20 dark:aria-invalid:ring-destructive/40 aria-invalid:border-destructive dark:aria-invalid:border-destructive/50 bg-card flex w-fit items-center justify-between gap-1.5 rounded-[10px] border py-2 pr-2 pl-3 text-sm whitespace-nowrap transition-[color,box-shadow] outline-none focus-visible:ring-3 aria-invalid:ring-3 disabled:cursor-not-allowed disabled:opacity-50 data-[size=default]:h-10',
					className
				)}
			>
				{#if display}{@render display()}{:else}<span class="truncate">{selected?.label ?? placeholder}</span>{/if}
				<ChevronDownIcon class="text-muted-foreground pointer-events-none size-4 shrink-0" />
			</button>
		{/snippet}
	</Popover.Trigger>
	<Popover.Content align="start" class={cn('w-(--bits-popover-anchor-width) min-w-56 gap-0 overflow-hidden p-0', contentClass)}>
		<Command.Root shouldFilter={false} loop bind:value={highlighted}>
			<div class="border-border-soft flex items-center gap-2 border-b px-3">
				<SearchIcon class="text-muted-foreground size-4 shrink-0" />
				<Command.Input
					bind:value={query}
					placeholder={searchPlaceholder}
					class="placeholder:text-muted-foreground h-10 w-full border-0 bg-transparent px-0 text-sm outline-none focus:ring-0"
				/>
			</div>
			<Command.List class="max-h-72 overflow-y-auto p-1">
				<Command.Viewport>
					{#if shown.length === 0}
						<p class="text-muted-foreground py-6 text-center text-sm">Aucun résultat</p>
					{/if}
					{#each blocks as block, i (`${i}:${block.group ?? ''}`)}
						{#if i > 0}<Command.Separator class="bg-border-soft -mx-1 my-1 h-px" />{/if}
						{#if block.group !== undefined}
							<Command.Group>
								<Command.GroupHeading class="text-muted-foreground px-2 py-1.5 text-xs">{block.group}</Command.GroupHeading>
								<Command.GroupItems>
									{#each block.items as o (o.value)}{@render item(o)}{/each}
								</Command.GroupItems>
							</Command.Group>
						{:else}
							{#each block.items as o (o.value)}{@render item(o)}{/each}
						{/if}
					{/each}
				</Command.Viewport>
			</Command.List>
		</Command.Root>
	</Popover.Content>
</Popover.Root>
