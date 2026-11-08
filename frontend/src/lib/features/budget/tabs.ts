import type { SubNavItem } from '#lib/components/page/SubNav.svelte';

/** Budget's sub-pages, shared by each of them so the tabs never disagree. */
export const budgetTabs: SubNavItem[] = [
	{ href: '/budget', label: 'Mois' },
	{ href: '/budget/categories', label: 'Catégories' },
	{ href: '/budget/tags', label: 'Étiquettes' },
	{ href: '/goals', label: 'Objectifs' }
];
