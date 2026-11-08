<script lang="ts">
	import { Input } from '#lib/components/ui/input/index.js';
	import type { HTMLInputAttributes } from 'svelte/elements';

	type Props = Omit<HTMLInputAttributes, 'value' | 'type' | 'inputmode' | 'files'> & {
		value?: string;
		/** Allow a leading `-` — only for fields that accept an outflow
		 * (opening balance of a debt account, correcting an allocation). Fields
		 * whose sign is decided elsewhere (a transaction's type toggle) leave
		 * this off so the sign can't be entered twice. */
		allowNegative?: boolean;
	};

	let { value = $bindable(''), allowNegative = false, ...restProps }: Props = $props();

	// Money stays a *string* here — the fr-FR comma is the decimal separator and
	// `parseAmountToCentimes` owns the conversion to integer centimes. That rules
	// out `type="number"`, whose value is a float and whose comma handling is
	// browser-locale-dependent; the keystroke filter below does the job instead.
	//
	// Deliberately permissive: this matches an amount *mid-typing*, so `""` and
	// `"12,"` pass. Final validation stays with the zod schema.
	const partialAmount = $derived(
		allowNegative ? /^-?\d*(?:[.,]\d{0,2})?$/ : /^\d*(?:[.,]\d{0,2})?$/
	);

	function handleBeforeInput(event: InputEvent & { currentTarget: HTMLInputElement }) {
		// Deletions, undo and redo carry no data and can never introduce a letter.
		const incoming = event.data ?? event.dataTransfer?.getData('text/plain') ?? '';
		if (!incoming) return;

		const input = event.currentTarget;
		const start = input.selectionStart ?? input.value.length;
		const end = input.selectionEnd ?? start;

		// A pasted amount often arrives formatted ("1 234,56 €"). Keep its digits
		// and separator rather than rejecting the whole paste.
		const cleaned = incoming.replace(/[^\d.,-]/g, '');
		if (!cleaned) {
			// Nothing usable (a pasted description) — leave the field as it was
			// rather than wiping the selection it would have replaced.
			event.preventDefault();
			return;
		}
		const next = input.value.slice(0, start) + cleaned + input.value.slice(end);

		if (!partialAmount.test(next)) {
			event.preventDefault();
			return;
		}
		if (cleaned !== incoming) {
			// `setRangeText` doesn't fire `input`, so the binding is updated by hand.
			event.preventDefault();
			input.setRangeText(cleaned, start, end, 'end');
			value = input.value;
		}
	}
</script>

<Input
	bind:value
	type="text"
	inputmode="decimal"
	autocomplete="off"
	onbeforeinput={handleBeforeInput}
	{...restProps}
/>
