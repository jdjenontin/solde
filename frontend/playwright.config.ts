import { defineConfig, devices } from '@playwright/test';

// E2E smoke (v3.0). Runs against what production runs: the built SPA served
// by FastAPI. `just e2e` prepares a throwaway database, migrates + seeds it,
// builds the SPA and exports the env this config forwards to uvicorn.
const port = Number(process.env.E2E_PORT ?? 8765);
const baseURL = process.env.E2E_BASE_URL ?? `http://127.0.0.1:${port}`;

export default defineConfig({
	testDir: './e2e',
	timeout: 60_000,
	fullyParallel: false,
	workers: 1,
	retries: process.env.CI ? 1 : 0,
	reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
	use: {
		baseURL,
		locale: 'fr-FR',
		timezoneId: 'Europe/Paris',
		trace: 'retain-on-failure',
		screenshot: 'only-on-failure'
	},
	projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
	webServer: process.env.E2E_BASE_URL
		? undefined
		: {
				command: `cd ../backend && uv run uvicorn app.main:app --host 127.0.0.1 --port ${port}`,
				url: `${baseURL}/api/v1/auth/me`,
				// The seeded DB and secrets come from `just e2e`; a stale dev
				// server on the same port would run against the wrong database.
				reuseExistingServer: false,
				timeout: 120_000,
				stdout: 'ignore',
				stderr: 'pipe'
			}
});
