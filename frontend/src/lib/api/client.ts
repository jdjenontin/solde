import createClient from 'openapi-fetch';
import type { paths } from './schema';

// The generated `paths` keys already include the `/api/v1` prefix (it's
// baked into each router's operation path), so baseUrl stays empty — same
// origin, no double-prefixing.
export const api = createClient<paths>({
	baseUrl: '',
	credentials: 'include'
});

/** SEC-1: the server's double-submit cookie. Readable on purpose — a
 * cross-site page can make the browser *send* it but never *read* it, so
 * echoing it in a header is what proves the request came from our own code. */
const CSRF_COOKIE = 'solde_csrf';
const CSRF_HEADER = 'X-CSRF-Token';
const UNSAFE_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);

function csrfToken(): string | null {
	if (typeof document === 'undefined') return null;
	const match = document.cookie.match(new RegExp(`(?:^|;\\s*)${CSRF_COOKIE}=([^;]*)`));
	return match ? decodeURIComponent(match[1]) : null;
}

api.use({
	onRequest({ request }) {
		if (!UNSAFE_METHODS.has(request.method.toUpperCase())) return request;
		const token = csrfToken();
		if (token) request.headers.set(CSRF_HEADER, token);
		return request;
	}
});

/** The server's error envelope: `{ error: { code, message, details } }`. */
export interface ApiErrorBody {
	error: {
		code: string;
		message: string;
		details: Record<string, unknown>;
	};
}

export function errorMessage(body: unknown, fallback = 'Something went wrong.'): string {
	const maybeError = body as Partial<ApiErrorBody> | undefined;
	return maybeError?.error?.message ?? fallback;
}

/** The envelope's `code` (`CONFLICT`, `NOT_FOUND`, …), for the few places that
 * branch on the kind of failure. Server messages are English; a caller that
 * expects a particular failure should match on this and write its own French
 * copy rather than surfacing `errorMessage` to the user. */
export function errorCode(body: unknown): string | null {
	const maybeError = body as Partial<ApiErrorBody> | undefined;
	return maybeError?.error?.code ?? null;
}
