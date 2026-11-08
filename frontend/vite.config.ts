import { paraglideVitePlugin } from '@inlang/paraglide-js';
import tailwindcss from '@tailwindcss/vite';
import adapter from '@sveltejs/adapter-static';
import { sveltekit } from '@sveltejs/kit/vite';
import { defineConfig } from 'vite';

export default defineConfig({
	plugins: [
		tailwindcss(),
		sveltekit({
			compilerOptions: {
				// Force runes mode for the project, except for libraries. Can be removed in svelte 6.
				runes: ({ filename }) => filename.split(/[/\\]/).includes('node_modules') ? undefined : true
			},

			// Static SPA build: no SvelteKit server, all data fetching is
			// client-side against the FastAPI API. FastAPI's app.frontend()
			// serves the resulting build/ directory.
			adapter: adapter({ fallback: 'index.html' })
		}),

		paraglideVitePlugin({
			project: './project.inlang',
			outdir: './src/lib/paraglide',
			emitTsDeclarations: true
		})
	],

	// Dev-only: `vite dev` and the FastAPI backend run as separate processes
	// on separate ports. In production they're one origin (app.frontend()),
	// so this proxy only matters for local development. SOLDE_API_URL points it
	// at another backend (e.g. a throwaway demo database on another port).
	server: {
		proxy: {
			'/api': process.env.SOLDE_API_URL ?? 'http://localhost:8000'
		}
	}
});
