import { api, errorCode } from '#lib/api/client.js';
import type { components } from '#lib/api/schema.js';

type UserRead = components['schemas']['UserRead'];

class AuthState {
	user = $state<UserRead | null>(null);
	isLoading = $state(true);

	/** GET /auth/me — call once on app load to restore the session. */
	async refresh(): Promise<void> {
		this.isLoading = true;
		const { data, error } = await api.GET('/api/v1/auth/me');
		this.user = error ? null : (data ?? null);
		this.isLoading = false;
	}

	async login(email: string, password: string): Promise<void> {
		const { data, error } = await api.POST('/api/v1/auth/login', {
			body: { email, password }
		});
		if (error) {
			throw new Error(
				errorCode(error) === 'TOO_MANY_REQUESTS'
					? 'Trop de tentatives. Réessayez dans quelques minutes.'
					: 'Email ou mot de passe incorrect.'
			);
		}
		this.user = data;
	}

	async logout(): Promise<void> {
		await api.POST('/api/v1/auth/logout');
		this.user = null;
	}
}

export const auth = new AuthState();
