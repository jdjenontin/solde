# Solde

Self-hosted personal-finance manager built around zero-based envelope budgeting.

![The budget page: money still to assign, what is left by envelope group, and an overspent envelope with one-click cover options](docs/images/budget.png)

- **Accounts and transactions**: checking, savings, credit, loans and investments,
  with transfers, splits, tags, attachments and guided statement reconciliation.
- **Envelope budget**: every euro gets a job; move money between envelopes, carry
  balances over, and track savings goals.
- **Bank import**: CSV and OFX with column auto-detection, deduplication, payee
  normalisation and rules, tolerant of the non-conformant files real French banks
  export.
- **Recurring transactions and foresight**: schedules that post themselves,
  detected subscriptions, a cash-flow forecast and safe-to-spend.
- **Reports**: net worth, cash flow, spending trends, budget performance, debt
  payoff, plus in-app notifications.
- **Your data**: full JSON/CSV export and scripted, verified Postgres backups.

Single-currency (EUR); the UI is in French. Money is stored as integer centimes
and every balance is derived from the ledger, never stored.

## Stack

FastAPI (sync) + SQLModel + PostgreSQL 18 on the backend; SvelteKit (SPA) +
Tailwind + shadcn-svelte on the frontend, served from the same origin via
`app.frontend()`. The documentation lives in [`docs/`](docs/README.md): start with
[architecture](docs/architecture.md) and the [data model](docs/data-model.md).

## Self-hosting with Docker Compose

```bash
cp .env.example .env
# edit .env: set SECRET_KEY to a long random string, ADMIN_EMAIL / ADMIN_PASSWORD
# to your first admin, and a real POSTGRES_PASSWORD
docker compose up -d --build   # http://localhost:8000
```

The app container migrates the database and creates the first admin at startup
(only while there are no users), so there's nothing else to run. Put it behind
an HTTPS reverse proxy and set `SESSION_COOKIE_SECURE=true` for anything beyond
your own machine. Then turn on scheduled backups (see [Backups](#backups)).

Compose reads these from `.env`; the full list with comments is in
[`.env.example`](.env.example):

| Variable | Default | What it does |
|---|---|---|
| `SECRET_KEY` | none, required | signs session cookies |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | none | the first admin, created only while there are no users |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | `solde` | the database and its credentials |
| `TIMEZONE` | `Europe/Paris` | what the server means by "today" and "this month" |
| `SESSION_COOKIE_SECURE` | `true` (`.env.example` sets `false`) | `true` behind HTTPS; `false` only to log in over plain HTTP |
| `SESSION_MAX_AGE_DAYS` | `30` | how long a login lasts |
| `AUTO_POST_INTERVAL_MINUTES` | `60` | how often due schedules are posted (`0` turns it off) |
| `APP_PORT` | `8000` | host port the app is published on |
| `BACKUP_KEEP_DAYS` | `30` | how long backup archives are kept |

`DATABASE_URL` and `MIGRATE_ON_STARTUP` in `.env` are for local development
only; under Compose the database URL is built from the `POSTGRES_*` values and
the image always migrates at startup.

## Quickstart (dev)

Requires [`just`](https://github.com/casey/just), `uv` (Python 3.15 is fetched
from `backend/.python-version`), Node 26 (`frontend/.nvmrc`) with pnpm 12
(pinned by `packageManager`), and Docker (for local Postgres 18 and for the
backend test suite, which runs against a real Postgres via testcontainers).

```bash
cp .env.example .env        # then edit values as needed
(cd frontend && pnpm install)

just dev-db                 # start Postgres
just migrate                # apply schema
just seed                   # create the first admin user (from .env)

just backend                # http://localhost:8000
just frontend               # http://localhost:5173, proxies /api to the backend
```

Log in with `ADMIN_EMAIL` / `ADMIN_PASSWORD` from `.env`. The backend's Python
dependencies install themselves on the first `uv run`.

## Other tasks

```bash
just test-backend           # backend unit + integration tests (needs Docker)
just lint                   # ruff
(cd frontend && pnpm check) # svelte-check: frontend types
just e2e                    # Playwright smoke over the core loop (see below)
just gen-types              # export the OpenAPI schema, regenerate the frontend TS types
just migration "add x"      # autogenerate an Alembic migration (review it by hand)
just build-frontend         # build the SPA into backend/frontend_build/, served on :8000
just backend-debug          # backend with full request logging (query, headers, body)
just dev-db-down            # stop the dev Postgres
```

The design, data model and domain rules are documented in [`docs/`](docs/README.md).

## Deploying to FastAPI Cloud

The app directory is `backend/` (entrypoint `app.main:app` in its
`pyproject.toml`). FastAPI Cloud builds only the Python side, so the SPA is
built locally and uploaded with it:

```bash
cd backend && uv run fastapi login   # once
just deploy                          # build the SPA, then `fastapi deploy` from backend/
```

Before the first deploy, attach a Postgres database (the Neon integration sets
`DATABASE_URL`) and set these on the app:

| Variable | Value |
|---|---|
| `SECRET_KEY` | a long random string — mark it **secret** |
| `SESSION_COOKIE_SECURE` | `true` |
| `MIGRATE_ON_STARTUP` | `true` — there is no release step, so the app migrates itself at boot (one instance at a time) |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | the first admin, seeded only while there are no users |
| `TIMEZONE` | optional, default `Europe/Paris` |

FastAPI Cloud scales to zero when idle; the `auto_post` sweep runs whenever an
instance starts and hourly while one is up. Deploy with `just deploy` rather
than the GitHub integration, which doesn't build the frontend.

## Backups

Backups are `pg_dump -Fc` archives of the compose Postgres, taken from inside
the `postgres` container so the client always matches the server.

```bash
just backup                  # -> backups/solde-YYYYMMDD-HHMMSS.dump (30-day rotation)
just backup /mnt/nas/solde   # any directory
just backup-check            # prove it: dump, restore into a scratch DB, compare row counts
```

For scheduled backups, the `backup` compose profile runs a sidecar that
dumps daily into `./backups` and prunes archives older than `BACKUP_KEEP_DAYS`
(default 30). Start it alongside the app with:

```bash
docker compose --profile backup up -d
```

Copy `./backups` somewhere off the machine — a backup on the same disk is a
convenience, not a backup.

### Restoring

```bash
docker compose stop app                              # nothing may write during the restore
just restore backups/solde-20260913-001011.dump      # replaces the whole database
docker compose start app                             # runs `alembic upgrade head` on boot
```

The restore replaces every object in the target database (`pg_restore --clean
--if-exists`), so the result is exactly the archive. On a brand-new host: bring
up `postgres`, restore, then start `app`. To inspect an archive without touching
the live data, restore it into another database: `RESTORE_DB=solde_inspect just
restore FILE`.

A new PostgreSQL major version gets a new Compose volume, so upgrading is a
backup with the old stack and a restore into the new one.

## End-to-end smoke

`just e2e` runs one Playwright spec (`frontend/e2e/core-loop.spec.ts`) over the
core loop — login → add account → add expense → import an OFX → assign budget —
and asserts the budget conservation identity through the API. It runs against
what production runs: the built SPA served by FastAPI, on a throwaway
`solde_e2e` database in the compose Postgres that is dropped and recreated each
time. Needs `just dev-db` and, once, the browser:

```bash
cd frontend && pnpm exec playwright install chromium
```

## Continuous integration

`.github/workflows/ci.yml` runs on every push to `main` and every pull request,
five independent jobs: `backend` (ruff + pytest, Postgres via testcontainers),
`frontend` (svelte-check + build), `types-drift` (regenerates
`frontend/src/lib/api/schema.d.ts` from the live OpenAPI document and fails if
it differs from the committed file — run `just gen-types` and commit),
`backup-roundtrip` (`just backup-check`) and `e2e` (`just e2e`, with the
Playwright report uploaded as an artifact on failure).

## Repository layout

```text
backend/          FastAPI app (api -> services -> repositories -> DB), Alembic migrations, tests
frontend/         SvelteKit SPA and the Playwright smoke
docker/           Dockerfile for the production image
scripts/          backup, restore and backup round-trip scripts
docs/             architecture, data model, domain rules, API, UI (start at docs/README.md)
.claude/skills/solde-dev/
                  the coding-agent skill: the invariants and conventions, pointing into docs/
```

## License

[MIT](LICENSE)
