<script lang="ts">
	import * as Card from '#lib/components/ui/card/index.js';
	import { Badge } from '#lib/components/ui/badge/index.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import Amount from '#lib/components/Amount.svelte';
	import { formatDate } from '#lib/date.js';
	import type { components } from '#lib/api/schema.js';
	import Repeat from '@lucide/svelte/icons/repeat';

	type RecurringSuggestionsRead = components['schemas']['RecurringSuggestionsRead'];
	type RecurringSuggestionRead = components['schemas']['RecurringSuggestionRead'];

	let {
		report,
		categoryNameById,
		dismissed,
		onAccept,
		onDismiss,
		onRestore
	}: {
		report: RecurringSuggestionsRead | null;
		categoryNameById: Map<string, string>;
		/** The one just dismissed, kept around only long enough to offer the
		 *  undo — a mis-click shouldn't be permanent. */
		dismissed: RecurringSuggestionRead | null;
		onAccept: (suggestion: RecurringSuggestionRead) => void;
		onDismiss: (suggestion: RecurringSuggestionRead) => void;
		onRestore: (suggestion: RecurringSuggestionRead) => void;
	} = $props();

	const suggestions = $derived(report?.suggestions ?? []);

	// Three bands rather than a percentage: the score is a heuristic, and
	// showing "0,72" would suggest a precision it doesn't have.
	function confidenceLabel(confidence: number): string {
		if (confidence >= 0.8) return 'Très probable';
		if (confidence >= 0.6) return 'Probable';
		return 'À vérifier';
	}
</script>

{#if suggestions.length > 0 || dismissed}
	<Card.Root>
		<Card.Header>
			<Card.Title>Récurrences détectées</Card.Title>
			<Card.Description>
				Trouvées dans votre historique, pas encore déclarées. Rien n'est créé tant que vous ne
				validez pas.
			</Card.Description>
		</Card.Header>
		<Card.Content class="flex flex-col gap-3">
			{#if dismissed}
				<p class="text-muted-foreground flex flex-wrap items-center gap-2 text-sm">
					<span>« {dismissed.label} » ne sera plus proposée.</span>
					<Button variant="link" size="sm" class="h-auto p-0" onclick={() => onRestore(dismissed)}>
						Annuler
					</Button>
				</p>
			{/if}

			{#each suggestions as suggestion (suggestion.signature)}
				<div class="flex flex-wrap items-start justify-between gap-3 border-b pb-3 last:border-0 last:pb-0">
					<div class="flex min-w-0 gap-3">
						<Repeat class="text-muted-foreground mt-1 size-4 shrink-0" />
						<div class="flex min-w-0 flex-col gap-0.5">
							<div class="flex flex-wrap items-center gap-2">
								<span class="truncate font-medium">{suggestion.label}</span>
								<Badge variant="outline">{confidenceLabel(suggestion.confidence)}</Badge>
								{#if suggestion.amount_varies}
									<span class="text-muted-foreground text-xs">montant variable</span>
								{/if}
							</div>
							<span class="text-muted-foreground text-xs">
								{suggestion.rrule_label.toLowerCase()} · {suggestion.occurrences} fois depuis le
								{formatDate(suggestion.first_seen)}
								{#if suggestion.category_id}
									· {categoryNameById.get(suggestion.category_id) ?? ''}
								{/if}
							</span>
							<span class="text-muted-foreground text-xs">
								prochaine attendue le {formatDate(suggestion.next_expected_date)}
							</span>
						</div>
					</div>
					<div class="flex items-center gap-2">
						<Amount cents={suggestion.amount} class="font-medium" />
						<Button size="sm" onclick={() => onAccept(suggestion)}>Créer l'échéance</Button>
						<Button variant="ghost" size="sm" onclick={() => onDismiss(suggestion)}>Ignorer</Button>
					</div>
				</div>
			{/each}
		</Card.Content>
	</Card.Root>
{/if}
