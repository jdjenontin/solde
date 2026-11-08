import type { SubNavItem } from '#lib/components/page/SubNav.svelte';

export const transactionTabs: SubNavItem[] = [
	{ href: '/transactions', label: 'Registre' },
	{ href: '/transactions/payees', label: 'Bénéficiaires' },
	{ href: '/rules', label: 'Règles' }
];
