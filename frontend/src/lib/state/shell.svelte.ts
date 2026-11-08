import { api } from '#lib/api/client.js';
import type { components } from '#lib/api/schema.js';

type AccountRead = components['schemas']['AccountRead'];

const DRAFT_KEY = 'solde.importDraft';

/** An import preview the server still holds (`import_drafts`, 45-min TTL).
 *  Remembered in the browser so a reload — or a phone that slept — can resume
 *  it instead of forcing a re-upload. The server stays the source of truth:
 *  `GET /imports/{batch_id}` 404s once it expired. */
export interface ImportDraftRef {
	batchId: string;
	accountName: string;
	rows: number;
	expiresAt: string;
}

function readDraft(): ImportDraftRef | null {
	try {
		const raw = localStorage.getItem(DRAFT_KEY);
		if (!raw) return null;
		const draft = JSON.parse(raw) as ImportDraftRef;
		return new Date(draft.expiresAt) > new Date() ? draft : null;
	} catch {
		return null;
	}
}

/** App-wide UI state the shell owns: what the sidebar shows, which overlay is
 *  open. Pages own their own data; they call `refreshAccounts()` after a
 *  write that moves a balance so the sidebar never shows a stale figure. */
class ShellState {
	accounts = $state<AccountRead[]>([]);
	unreadCount = $state(0);
	commandOpen = $state(false);
	notificationsOpen = $state(false);
	moreOpen = $state(false);
	importDraft = $state<ImportDraftRef | null>(null);

	async refreshAccounts(): Promise<void> {
		const { data } = await api.GET('/api/v1/accounts', { params: { query: { active: true } } });
		if (data) this.accounts = data;
	}

	async refreshUnread(): Promise<void> {
		const { data } = await api.GET('/api/v1/notifications', { params: { query: { unread: true } } });
		if (data) this.unreadCount = data.unread_count;
	}

	loadDraft(): void {
		this.importDraft = readDraft();
	}

	rememberDraft(draft: ImportDraftRef | null): void {
		this.importDraft = draft;
		try {
			if (draft) localStorage.setItem(DRAFT_KEY, JSON.stringify(draft));
			else localStorage.removeItem(DRAFT_KEY);
		} catch {
			// Private mode / blocked storage: resuming is a convenience, not a need.
		}
	}

	async refresh(): Promise<void> {
		this.loadDraft();
		await Promise.all([this.refreshAccounts(), this.refreshUnread()]);
	}
}

export const shell = new ShellState();
