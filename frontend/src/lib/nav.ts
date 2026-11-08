import House from '@lucide/svelte/icons/house';
import Mail from '@lucide/svelte/icons/mail';
import ArrowLeftRight from '@lucide/svelte/icons/arrow-left-right';
import Inbox from '@lucide/svelte/icons/inbox';
import Wallet from '@lucide/svelte/icons/wallet';
import CalendarDays from '@lucide/svelte/icons/calendar-days';
import Target from '@lucide/svelte/icons/target';
import ChartColumn from '@lucide/svelte/icons/chart-column';
import SlidersHorizontal from '@lucide/svelte/icons/sliders-horizontal';

/** The one navigation map: the desktop rail, the mobile tab bar + "Plus"
 *  sheet and the ⌘K palette all read it, so a section can't exist in one and
 *  not the others. `match` lists the route prefixes that light the item up
 *  (sub-pages such as Catégories belong to Budget). */
export const sections = [
	{ id: 'home', href: '/', label: 'Accueil', icon: House, match: ['/'] },
	{ id: 'budget', href: '/budget', label: 'Budget', icon: Mail, match: ['/budget', '/goals'], key: 'b' },
	{ id: 'transactions', href: '/transactions', label: 'Transactions', icon: ArrowLeftRight, match: ['/transactions', '/rules'], key: 't' },
	{ id: 'import', href: '/import', label: 'Importer', icon: Inbox, match: ['/import'], key: 'i' },
	{ id: 'accounts', href: '/accounts', label: 'Comptes', icon: Wallet, match: ['/accounts'], key: 'a' },
	{ id: 'schedules', href: '/schedules', label: 'Échéances', icon: CalendarDays, match: ['/schedules'], key: 'e' },
	{ id: 'goals', href: '/goals', label: 'Objectifs', icon: Target, match: ['/goals'], key: 'o' },
	{ id: 'reports', href: '/reports', label: 'Rapports', icon: ChartColumn, match: ['/reports'], key: 'r' }
] as const;

export const settingsSection = {
	id: 'settings',
	href: '/settings',
	label: 'Réglages',
	icon: SlidersHorizontal,
	match: ['/settings'],
	key: 's'
} as const;

export function isActive(match: readonly string[], pathname: string): boolean {
	return match.some((prefix) =>
		prefix === '/' ? pathname === '/' : pathname === prefix || pathname.startsWith(`${prefix}/`)
	);
}

/** Goals live under Budget's sub-nav but keep their own rail entry; light
 *  only the more specific one. */
export function activeSectionId(pathname: string): string | null {
	if (isActive(['/goals'], pathname)) return 'goals';
	const hit = [...sections, settingsSection].find((s) => s.id !== 'goals' && isActive(s.match, pathname));
	return hit?.id ?? null;
}
