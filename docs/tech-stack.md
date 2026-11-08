# Tech stack

Why each dependency is there. **Which version** is decided by `backend/pyproject.toml`,
`backend/uv.lock`, `frontend/package.json` and `frontend/pnpm-lock.yaml`; this document
only gives floors where a floor matters. How the pieces fit together is in
[architecture.md](architecture.md).

## 1. Decisions

| Decision | Choice | Why |
|---|---|---|
| Serving | **`app.frontend()`** (FastAPI ≥ 0.138) serves the SPA build; one origin | No CORS, no second service. API routes win; unknown paths fall back to `index.html`. |
| Frontend rendering | **adapter-static SPA** | A static `build/` for `app.frontend()`; no Node server in production. |
| Sync vs async | **Sync** SQLAlchemy/SQLModel | A handful of users means no concurrency pressure; budget and import work is CPU-bound; SQLModel's async path is the rough one. |
| ORM depth | SQLModel for CRUD, **SQLAlchemy Core** for analytics | Balances, budget aggregates, dedup and report replays are analytical queries. |
| Password hashing | **pwdlib** (Argon2id) | passlib is unmaintained and breaks on recent Pythons; FastAPI's docs moved to pwdlib. |
| Auth transport | **Signed cookie session only** | Same origin makes an httpOnly cookie the XSS-safe default. A token grant was dropped (2026-10) because no native client exists; the mobile UI is the responsive SPA. |
| Auth library | **Hand-rolled** | Login, an Argon2 check and a signed cookie are little code; `fastapi-users` would be more to understand than to write. |
| Driver | **psycopg 3** (sync, binary) | Maintained, modern; asyncpg only matters if the app goes async. |
| Background work | **In-process** (FastAPI lifespan + advisory locks) | No cron, no worker, no Redis; works on FastAPI Cloud, which has no release step. |
| Attachments | **Bytes in Postgres** (`attachment_blobs`) | FastAPI Cloud has no persistent disk, and `pg_dump` then backs receipts up for free. |

## 2. Backend

**Runtime: Python 3.15+.** Use the standard build, not free-threaded: nothing here
benefits from it.

**Core**
- `fastapi[standard]` (≥ 0.162): the app, plus uvicorn, the `fastapi` CLI (`run`,
  `deploy`), `python-multipart` (uploads) and `email-validator` (`EmailStr`).
- `pydantic` v2 + `pydantic-settings`: models and configuration.
- `sqlmodel` + SQLAlchemy 2.1: tables, and Core for analytical SQL.
- `alembic`: migrations, always hand-reviewed.
- `psycopg[binary]` 3.3: the driver.

**Auth**
- `pwdlib[argon2]`: `PasswordHash.recommended()`.
- `itsdangerous`: `URLSafeTimedSerializer` signs the user id in the session cookie.
  Starlette's `SessionMiddleware` is not used.

**Import**
- `ofxtools`: OFX v1 (SGML) and v2 (XML), FITID, amounts as `Decimal`. It validates the
  whole document, which real French exports often fail, so it is the strict first pass and
  a regex scan is the fallback ([import.md §4.1](import.md#41-ofx)).
- `charset-normalizer`: encoding detection for CSV and the lenient OFX path (French
  exports are often Latin-1).
- stdlib `csv` and `datetime.strptime` with explicit formats, tried French-first.

**Recurrence**
- `python-dateutil`: `rrule` expands RFC 5545 rules for schedules and detection.

**Money and dates**
- No library. `core/money.py` holds the integer-centime helpers and raises on `float`.
  `Decimal` appears only while parsing amounts and inside `core/loans.py`.

**Testing and quality**
- `pytest`, `httpx2` (the `TestClient` transport), `testcontainers[postgres]`,
  `polyfactory`, `coverage`.
- `ruff` (lint and format, line length 100, target `py315`). No mypy, no pre-commit.

**Considered, not adopted:** `slowapi` (the rate limiter is ~100 lines in
`core/ratelimit.py`), `structlog` (stdlib logging plus a middleware), APScheduler (the
lifespan loop is enough), `fastapi-users`.

**SQLModel gotchas**
- `int` maps to `INTEGER`: money columns force `BIGINT` with `sa_column=Column(BigInteger)`.
- Adding an enum value is a manual Alembic migration.
- Autogenerate needs every model imported and still misses some type and server-default
  changes; read each migration.

## 3. Frontend

**Core**
- Svelte 5 (runes forced on for app code) and **SvelteKit 3**, configured inside
  `vite.config.ts` (there is no `svelte.config.js`); `#lib` subpath imports.
- TypeScript 6, deliberately not 7: TS 7 is the native compiler without the JS API that
  svelte-check needs.
- Vite 8; Node 26 and pnpm 12 (pinned by `packageManager`).
- `@sveltejs/adapter-static` with `fallback: 'index.html'`; `ssr = false`. No server
  `load`, no form actions; `hooks.server.ts` only runs at build time.
- Tailwind CSS 4 (`@tailwindcss/vite`, `@tailwindcss/forms`), `tw-animate-css`.

**Components**
- **shadcn-svelte** on **bits-ui**: copied-in primitives in `src/lib/components/ui/`.
- `@lucide/svelte` icons; `@internationalized/date` behind the calendar pickers.
- `@fontsource-variable/geist` and `geist-mono`: the typefaces, self-hosted.
- `mode-watcher`: light / dark / system theme.
- `clsx`, `tailwind-merge`, `tailwind-variants`: class composition.

**Forms**
- `sveltekit-superforms` 3 (SPA mode) + `zod` 4.

**Tables and charts**
- Tables are CSS grids and shadcn `Table`s fed by server-side filtering and pagination,
  with card lists on small screens. No table library: `@tanstack/table-core` was dropped
  unused. If one is ever needed, do **not** use `@tanstack/svelte-table` v8 (no Svelte 5
  support).
- **No chart library.** `TrendChart` and `DivergingBarChart` are hand-written SVG;
  `DonutChart` is a CSS `conic-gradient`.
- No query cache (`@tanstack/svelte-query` is not used): each page fetches on mount and
  refetches after writes.

**i18n**
- **Paraglide** (`@inlang/paraglide-js`), base locale `fr`. The UI strings are still
  hardcoded French, so an English locale first needs them extracted into `messages/`.

**Money and dates on the client**
- No library: integer centimes on the wire, formatted with `Intl.NumberFormat` /
  `Intl.DateTimeFormat` in `fr-FR`.

**Typed API client**
- `openapi-typescript` generates types from FastAPI's OpenAPI 3.1 document;
  `openapi-fetch` is the typed `fetch` wrapper. Generation runs offline from an exported
  `openapi.json` (`just gen-types`), and CI fails on drift.
- Type quality follows schema hygiene: separate read and write Pydantic models give precise
  types (nested splits on create, enums like `'PENDING' | 'CLEARED' | 'RECONCILED'` on
  read). Money is `number` in TypeScript, so treating it as integer centimes stays a
  discipline.

**Testing**
- `@playwright/test`: one end-to-end spec over the core loop. `svelte-check` for types.
  No component unit tests.

## 4. Infrastructure

- **PostgreSQL 18** (`postgres:18-alpine` in compose; Neon on FastAPI Cloud).
- **Docker**: one multi-stage image (`node:26-slim` → `python:3.15-slim`), `uv` copied
  from its official image.
- **just**: the task runner for every dev command.
- **GitHub Actions**: CI ([architecture.md §11](architecture.md#11-build-ci-and-deployment)).
- **FastAPI Cloud** (optional): deploys `backend/` with the pre-built SPA.

When a major version moves (Python, PostgreSQL, SvelteKit, Node), check: compiled wheels
for the new Python; the PostgreSQL data volume (a new major gets a new compose volume,
dump and restore across it); TypeScript compatibility with svelte-check.
