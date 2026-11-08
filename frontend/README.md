# Solde: frontend

SvelteKit 3 / Svelte 5 SPA (`adapter-static`), Tailwind 4, shadcn-svelte,
Superforms + Zod, Paraglide (French). It talks to the backend through
`openapi-fetch`, typed by `src/lib/api/schema.d.ts`, which is generated from the
backend's OpenAPI document. Never edit that file by hand; run `just gen-types`
from the repo root.

```sh
pnpm install
pnpm dev      # http://localhost:5173, proxies /api to the backend on :8000
pnpm check    # svelte-check
pnpm build    # static SPA in build/, which `just build-frontend` copies to the backend
```

Layout:

- `src/routes/`: pages
- `src/lib/features/<domain>/`: feature components (accounts, budget, import…)
- `src/lib/components/`: shared components; `components/ui/` is shadcn-svelte
- `e2e/`: the Playwright smoke over the core loop (`just e2e` from the repo root)

Setup, deployment and the design docs are in the [root README](../README.md).
