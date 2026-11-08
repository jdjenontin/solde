import type { SearchOption } from '#lib/components/SearchSelect.svelte';

interface CategoryLike {
	id: string;
	parent_id: string | null;
	name: string;
}

/** `SearchSelect` options for the `pick`ed categories, grouped under their
 *  parent's name in `all`'s order. A group is an option of its own only when
 *  none of its children are picked — money can sit on a childless group,
 *  never on a parent. */
export function categoryOptions<T extends CategoryLike>(
	all: CategoryLike[],
	pick: T[],
	hint?: (category: T) => string
): SearchOption[] {
	const picked = new Map(pick.map((c) => [c.id, c]));
	const option = (c: T, group?: string): SearchOption => ({ value: c.id, label: c.name, group, hint: hint?.(c) });
	const out: SearchOption[] = [];
	for (const root of all) {
		if (root.parent_id !== null) continue;
		const children = all.flatMap((c) => (c.parent_id === root.id && picked.has(c.id) ? [picked.get(c.id)!] : []));
		if (children.length) out.push(...children.map((c) => option(c, root.name)));
		else if (picked.has(root.id)) out.push(option(picked.get(root.id)!));
	}
	return out;
}
