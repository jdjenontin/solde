/** The French copy for insights and notifications. The server ships figures,
 *  not sentences (every other server message is English), so the wording for
 *  each `kind` lives here — once, shared by the home feed, the bell panel and
 *  the reports. Amounts stay integer centimes until `formatCentimes`. */

import type { components } from '#lib/api/schema.js';
import { formatCentimes } from '#lib/money.js';
import { formatDate } from '#lib/date.js';

type InsightRead = components['schemas']['InsightRead'];
type NotificationRead = components['schemas']['NotificationRead'];
type UpcomingOccurrence = components['schemas']['UpcomingOccurrence'];
type GoalRead = components['schemas']['GoalRead'];

/** `warn` = orange (something to fix or a heads-up), `good` = blue (money went
 *  the right way), `info` = ink. Follows the money rule, not the severity. */
export type Tone = 'warn' | 'good' | 'info';

export interface Message {
	title: string;
	body: string;
	href: string;
	action: string;
	tone: Tone;
}

function percent(value: number | null | undefined): string {
	if (value === null || value === undefined) return '';
	return `${value > 0 ? '+' : '−'}${Math.abs(value)} %`;
}

export function insightMessage(insight: InsightRead, asOf = ''): Message {
	switch (insight.kind) {
		case 'SPENDING_UP':
			return {
				title: `${insight.subject} ${percent(insight.delta_pct)} par rapport à vos habitudes`,
				body: `${formatCentimes(Math.abs(insight.amount))} ce mois-ci, contre ${formatCentimes(Math.abs(insight.baseline ?? 0))} d’habitude à cette date.`,
				href: insight.category_id ? `/budget?category=${insight.category_id}` : '/reports',
				action: 'Voir',
				tone: 'warn'
			};
		case 'SPENDING_DOWN':
			return {
				title: `${insight.subject} ${percent(insight.delta_pct)}`,
				body: `${formatCentimes(Math.abs(insight.amount))} contre ${formatCentimes(Math.abs(insight.baseline ?? 0))} d’habitude à cette date.`,
				href: '/reports',
				action: 'Voir',
				tone: 'good'
			};
		case 'OVERSPENT':
			// The magnitude, not the signed figure: "dépasse de −14 €" reads as a
			// double negative.
			return {
				title: `${insight.subject} dépasse de ${formatCentimes(Math.abs(insight.amount))}`,
				body: 'Couvrez-le depuis une autre enveloppe ou depuis À affecter.',
				href: '/budget?filter=over',
				action: 'Couvrir',
				tone: 'warn'
			};
		case 'LOW_BALANCE_AHEAD':
			// "Prévu" would be wrong for a balance that is *already* under.
			return {
				title:
					insight.occurs_on && insight.occurs_on > asOf
						? `Solde négatif prévu le ${formatDate(insight.occurs_on)}`
						: 'Solde négatif dès aujourd’hui',
				body: `La projection descend jusqu’à ${formatCentimes(insight.amount)}.`,
				href: '/',
				action: 'Prévision',
				tone: 'warn'
			};
		case 'PRICE_INCREASE':
			return {
				title: `${insight.subject || 'Un abonnement'} passe à ${formatCentimes(Math.abs(insight.amount))}`,
				body: `Avant : ${formatCentimes(Math.abs(insight.baseline ?? 0))}${insight.occurs_on ? ` · prélèvement du ${formatDate(insight.occurs_on)}` : ''}.`,
				href: '/schedules#subscriptions',
				action: 'Abonnements',
				tone: 'warn'
			};
		case 'NEW_RECURRING':
			return {
				title: `Nouvelle récurrence : ${insight.subject}`,
				body: `Environ ${formatCentimes(Math.abs(insight.amount))}${insight.occurs_on ? `, prochaine fois vers le ${formatDate(insight.occurs_on)}` : ''}.`,
				href: '/schedules#detected',
				action: 'Créer l’échéance',
				tone: 'info'
			};
	}
}

export function notificationMessage(n: NotificationRead): Message {
	switch (n.kind) {
		case 'BILL_DUE': {
			const occ = n.payload as unknown as UpcomingOccurrence;
			return {
				title: `${occ.description ?? 'Échéance'} le ${formatDate(occ.date)} : ${formatCentimes(Math.abs(occ.amount))}`,
				body: occ.is_overdue ? 'En retard — à confirmer.' : 'Échéance à confirmer.',
				href: '/schedules',
				action: 'Voir l’échéance',
				tone: occ.is_overdue ? 'warn' : 'info'
			};
		}
		case 'GOAL_REACHED': {
			const goal = n.payload as unknown as GoalRead;
			return {
				title: `Objectif atteint : ${goal.name}`,
				body: `${formatCentimes(goal.progress)} mis de côté sur ${formatCentimes(goal.target_amount)}.`,
				href: '/goals',
				action: 'Voir l’objectif',
				tone: 'good'
			};
		}
		default:
			return insightMessage(n.payload as unknown as InsightRead);
	}
}
