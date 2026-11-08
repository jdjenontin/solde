<script lang="ts">
	import * as Card from '#lib/components/ui/card/index.js';
	import * as Table from '#lib/components/ui/table/index.js';
	import { Badge } from '#lib/components/ui/badge/index.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import Amount from '#lib/components/Amount.svelte';
	import { formatDate } from '#lib/date.js';
	import type { components } from '#lib/api/schema.js';

	type UpcomingRead = components['schemas']['UpcomingRead'];
	type UpcomingOccurrence = components['schemas']['UpcomingOccurrence'];

	let {
		report,
		accountNameById,
		categoryNameById,
		pendingKey,
		onConfirm,
		onSkip,
		onRestore
	}: {
		report: UpcomingRead | null;
		accountNameById: Map<string, string>;
		categoryNameById: Map<string, string>;
		/** `scheduleId|date` of the occurrence currently being posted. */
		pendingKey: string | null;
		onConfirm: (occurrence: UpcomingOccurrence) => void;
		/** Set one occurrence aside — e.g. the import already brought it in. */
		onSkip: (occurrence: UpcomingOccurrence) => void;
		onRestore: (occurrence: UpcomingOccurrence) => void;
	} = $props();

	const occurrences = $derived(report?.occurrences ?? []);
	const overdue = $derived(occurrences.filter((o) => o.is_overdue && !o.is_posted && !o.is_skipped));

	function keyOf(occurrence: UpcomingOccurrence): string {
		return `${occurrence.schedule_id}|${occurrence.date}`;
	}
</script>

<Card.Root>
	<Card.Header>
		<Card.Title>À venir</Card.Title>
		<Card.Description>
			Ces échéances sont calculées : rien n'entre au registre tant que vous ne confirmez pas.
			Déjà arrivée par un import ? Sautez-la, elle ne sera ni comptée ni enregistrée.
		</Card.Description>
	</Card.Header>
	<Card.Content class="flex flex-col gap-4">
		{#if occurrences.length === 0}
			<p class="text-muted-foreground text-sm">Aucune échéance sur la période.</p>
		{:else}
			{#if overdue.length > 0}
				<p class="text-sm">
					<span class="font-medium">{overdue.length}</span>
					échéance{overdue.length > 1 ? 's' : ''} en attente de confirmation.
				</p>
			{/if}

			<div class="rounded-xl border">
				<Table.Root>
					<Table.Header>
						<Table.Row>
							<Table.Head>Date</Table.Head>
							<Table.Head>Libellé</Table.Head>
							<Table.Head class="text-right">Montant</Table.Head>
							<Table.Head></Table.Head>
						</Table.Row>
					</Table.Header>
					<Table.Body>
						{#each occurrences as occurrence (keyOf(occurrence))}
							<Table.Row>
								<Table.Cell class="whitespace-nowrap">
									<span class="flex flex-col items-start gap-1">
										{formatDate(occurrence.date)}
										{#if occurrence.is_posted}
											<Badge variant="secondary">Enregistrée</Badge>
										{:else if occurrence.is_skipped}
											<Badge variant="outline" class="text-muted-foreground border-dashed">Sautée</Badge>
										{:else if occurrence.is_overdue}
											<Badge variant="outline">En attente</Badge>
										{/if}
									</span>
								</Table.Cell>
								<Table.Cell>
									<span class="block max-w-36 truncate" title={occurrence.description ?? undefined}>{occurrence.description ?? '—'}</span>
									<span class="text-muted-foreground block max-w-36 truncate text-xs">
										{[
											accountNameById.get(occurrence.account_id),
											occurrence.category_id ? categoryNameById.get(occurrence.category_id) : null
										]
											.filter(Boolean)
											.join(' · ')}
									</span>
								</Table.Cell>
								<Table.Cell class="text-right">
									<!-- `signed`: income green, an ordinary outgoing bill stays
									     neutral. A due bill is not an error. -->
									<Amount cents={occurrence.amount} tone="signed" class={occurrence.is_skipped ? 'text-muted-foreground line-through' : ''} />
								</Table.Cell>
								<Table.Cell class="text-right">
									<div class="flex items-center justify-end gap-1.5">
										{#if occurrence.is_posted}
											<span class="text-muted-foreground text-xs">—</span>
										{:else if occurrence.is_skipped}
											<Button variant="ghost" size="sm" disabled={pendingKey !== null} onclick={() => onRestore(occurrence)}>
												Rétablir
											</Button>
										{:else}
											{#if occurrence.auto_post}
												<span class="text-muted-foreground text-xs">Automatique</span>
											{:else}
												<Button
													variant="outline"
													size="sm"
													disabled={pendingKey !== null}
													onclick={() => onConfirm(occurrence)}
												>
													{pendingKey === keyOf(occurrence) ? 'Confirmation…' : 'Confirmer'}
												</Button>
											{/if}
											<Button
												variant="ghost"
												size="sm"
												disabled={pendingKey !== null}
												title="Ne pas compter cette échéance — par exemple si un import l’a déjà apportée"
												onclick={() => onSkip(occurrence)}
											>
												Sauter
											</Button>
										{/if}
									</div>
								</Table.Cell>
							</Table.Row>
						{/each}
					</Table.Body>
				</Table.Root>
			</div>

			{#if report && report.impact.length > 0}
				<div class="flex flex-col gap-2">
					<h3 class="text-muted-foreground text-xs font-medium uppercase">Impact projeté</h3>
					{#each report.impact as impact (impact.account_id)}
						<div class="flex items-center justify-between gap-2 text-sm">
							<span>{accountNameById.get(impact.account_id) ?? ''}</span>
							<span class="flex items-center gap-2">
								<Amount cents={impact.current_balance} tone="plain" class="text-muted-foreground" />
								<span class="text-muted-foreground">→</span>
								<!-- `balance`: red only if the projection lands negative — the
								     warning this view exists to give. -->
								<Amount cents={impact.projected_balance} tone="balance" class="font-medium" />
							</span>
						</div>
					{/each}
				</div>
			{/if}
		{/if}
	</Card.Content>
</Card.Root>
