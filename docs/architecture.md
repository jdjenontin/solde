# Architecture

How Solde is put together: topology, layering, where the correctness rules live, how a
request flows, and how it is built, tested and deployed. Versions and the reasons for each
dependency are in [tech-stack.md](tech-stack.md).

## 1. At a glance

A **single-origin** app: one FastAPI process serves the JSON API under `/api/v1` and the
pre-built SvelteKit SPA (through `app.frontend()`), backed by PostgreSQL. It ships as one
Docker image, or deploys to FastAPI Cloud from `backend/`.

```mermaid
flowchart LR
    B["Browser<br/>SvelteKit SPA<br/>openapi-fetch + cookie session"]
    P["Reverse proxy (optional)<br/>TLS termination"]
    subgraph APP["One process (Docker image or FastAPI Cloud)"]
      direction TB
      MW["Middleware<br/>request logging → CSRF"]
      API["/api/v1 routers"]
      SPA["app.frontend()<br/>static SPA + index.html fallback"]
      JOB["Lifespan<br/>migrate + seed, auto-post sweep"]
    end
    PG[("PostgreSQL 18")]
    B -->|HTTPS, same origin| P --> MW
    MW --> API
    MW --> SPA
    API --> PG
    JOB --> PG
```

**The API is the product boundary.** The SPA is just a client of it; nothing but the API
talks to the database. No reverse proxy ships in `compose.yaml`; put one in front for TLS.

## 2. Principles

1. **Thin routes, fat services.** Routers parse, call one service function, and return. All
   rules live in services, testable without HTTP.
2. **A pure correctness core.** Money (`core/money.py`), loan maths (`core/loans.py`), the
   budget recurrence, recurrence expansion, dedup classification and the parsers are plain
   functions, unit-tested with no database.
3. **ORM for CRUD, SQL for analytics, behind one repository seam.** A repository method
   may use SQLModel or hand-written SQLAlchemy Core (balances, budget aggregates, dedup
   lookups, report replays); the service never knows which.
4. **Derived, never stored.** Balances, envelope figures, goal progress, loan schedules,
   forecasts and insights are computed per request. There is no balance column and no cache.
5. **Invariants defended in depth.** Services give friendly errors; database constraints
   are the backstop (§7).
6. **Separate read and write schemas.** Request and response models are distinct Pydantic
   classes, so the OpenAPI document, and therefore the generated TypeScript, is precise.
7. **Money is integer centimes everywhere.** No float crosses any boundary.

## 3. Backend layering

```mermaid
flowchart TD
    R["api/ — routers<br/>parse, depend, delegate"] --> S["services/ — business rules<br/>own the single commit"]
    S --> REPO["repositories/ — all data access<br/>user_id-scoped, never commit"]
    S --> CORE["core/ — money, loans, errors,<br/>security, config"]
    REPO --> M["models/ — SQLModel tables"]
    REPO --> DB[(PostgreSQL)]
    R -.request/response.-> SCH["schemas/ — Pydantic read/write models"]
```

- **`api/`**: one router per resource, mounted under `/api/v1` by `api/__init__.py`. Route
  dependencies come from `core/deps.py` as `Annotated` aliases: `CurrentUser`, `AdminUser`,
  `DbSession`.
- **`services/`**: business logic and invariants, and the **unit-of-work boundary**: the
  outermost service function commits once (§3.1). Services return read models (for example
  `accounts.to_reads`, `transactions.to_reads`) rather than ORM rows.
- **`repositories/`**: every query. A table repository subclasses `ScopedRepository[Model]`
  (`repositories/base.py`): reads go through `_scoped`, which always filters on `user_id`,
  and `require(user_id, id)` is the fetch-or-404 services use instead of checking for `None`.
- **`models/`**: SQLModel tables, all imported by `models/__init__.py` so Alembic sees the
  whole metadata.
- **`core/`**: `config`, `db` (engine, `get_session`, `advisory_lock`), `security` (Argon2,
  signed session cookie, `current_user`), `csrf`, `ratelimit`, `money`, `loans`, `errors`,
  `logging`, `deps`.

Where the hard parts live:

| Concern | Code | Doc |
|---|---|---|
| Account balances, the valuation rule | `services/accounts.balances()` / `_balances` | [ledger.md §5](ledger.md#5-adjustments-and-valuations) |
| Budget math | `services/budgets.py` + `repositories/budgets.py` | [budget.md](budget.md) |
| Import and dedup | `services/import_parsing.py`, `import_dedup.py`, `imports.py` | [import.md](import.md) |
| Recurrence, schedules, detection | `services/recurrence.py`, `schedules.py`, `detection.py` | [automation.md](automation.md) |
| Rules and aliases | `services/rules.py` | [automation.md](automation.md#3-rules) |
| Reports, forecast, insights | `services/reports.py`, `insights.py`, `notifications.py` | [reports.md](reports.md) |
| Loan amortisation, debt payoff | `core/loans.py` (pure) + `services/loans.py` | [ledger.md §6](ledger.md#6-loans) |

### 3.1 The unit of work

If each repository committed on its own, a transfer (two rows) or an import (many rows)
could half-succeed. The rule that prevents it: **one `Session` per request; repositories
share it and never commit; the outermost service commits once.**

```python
# core/db.py — one session (unit of work) per request
def get_session() -> Iterator[Session]:
    with Session(engine) as session:          # rolls back on any exception
        yield session

# api/transfers.py — thin
@router.post("/transfers", status_code=201)
def create_transfer(body: TransferCreate, user: CurrentUser, session: DbSession) -> TransferRead:
    return transfers_service.create_transfer(session, user, body)

# services/transfers.py — owns the commit
def create_transfer(session, user, body):
    accounts = AccountRepository(session)          # same session…
    src = accounts.require(user.id, body.from_account_id)
    dst = accounts.require(user.id, body.to_account_id)
    group_id = uuid4()
    txns = TransactionRepository(session)          # …shared across repositories
    txns.add(_leg(src, -body.amount, group_id))    # staged
    txns.add(_leg(dst, +body.amount, group_id))    # staged
    session.commit()                               # both legs land, or neither does
```

Services take the session as an explicit argument (`create(session, user, data)`), so a
service is a plain function callable from a test, a script or the background sweep. **No
service ever creates its own session.** Non-request callers (the lifespan jobs, the seed
script) create one at their outer boundary and pass it in. If signatures get noisy, a
service can become a class built by a `Depends(get_session)` factory; because that
dependency is cached per request, the unit of work is unchanged.

## 4. Request lifecycle

Creating a split transaction:

```mermaid
sequenceDiagram
    participant C as SPA (openapi-fetch)
    participant MW as Middleware
    participant R as api/transactions.py
    participant S as services/transactions.py
    participant Repo as repositories
    participant DB as PostgreSQL
    C->>MW: POST /api/v1/transactions + X-CSRF-Token
    MW->>MW: log request id, check CSRF cookie == header
    MW->>R: forward
    R->>R: CurrentUser (signed cookie), DbSession, validate body
    R->>S: create_transaction(session, user, body)
    S->>S: sign vs type, category type, split sum (else 422)
    S->>S: rules fill blanks, compute fingerprint
    S->>Repo: add(txn + splits + tags)
    S->>DB: session.commit()
    S-->>R: TransactionRead
    R-->>C: 201 + typed body (balances re-derive on next read)
```

Reads that need derived numbers go through the repository method that computes them
(raw SQL inside); nothing is materialised.

## 5. Background work

There is no external scheduler. The FastAPI lifespan (`app/main.py` → `app/jobs.py`) does
two things, both safe on several instances at once:

```mermaid
flowchart TD
    START([process start]) --> MIG{MIGRATE_ON_STARTUP?}
    MIG -- yes --> LOCK1["advisory lock (wait)<br/>alembic upgrade head<br/>seed first admin if no users"]
    MIG -- no --> LOOP
    LOCK1 --> LOOP
    LOOP{"AUTO_POST_INTERVAL_MINUTES > 0?"} -- no --> SERVE([serve])
    LOOP -- yes --> SWEEP["every N minutes (and at start):<br/>try-lock; skip if another instance holds it"]
    SWEEP --> POST["post every due auto_post occurrence<br/>(idempotent on (scheduled_id, date))"]
    POST --> NOTIF["refresh every user's notifications<br/>(INSERT … ON CONFLICT DO NOTHING)"]
    NOTIF --> SWEEP
```

`GET /notifications` also refreshes before it reads, so nothing depends on the sweep
having run.

## 6. File structure

### 6.1 Backend

```text
backend/
├── pyproject.toml             # deps, ruff + pytest config, [tool.fastapi] entrypoint
├── uv.lock
├── alembic.ini
├── .fastapicloudignore        # what `fastapi deploy` uploads (un-ignores frontend_build/)
├── frontend_build/            # SPA build copied here (git-ignored); served by app.frontend()
├── app/
│   ├── main.py                # FastAPI app: lifespan, middleware, handlers, routers, SPA
│   ├── jobs.py                # migrate + seed, auto-post + notifications sweep
│   ├── seed.py                # first admin + default French category tree
│   ├── scripts/export_openapi.py
│   ├── core/                  # config, db, security, csrf, ratelimit, money, loans,
│   │                          # errors, logging, deps
│   ├── models/                # one module per table family; enums.py; _util.py
│   ├── schemas/               # Pydantic read/write models, one module per resource
│   ├── api/                   # one router per resource (22 modules)
│   ├── services/              # business logic, one module per domain
│   └── repositories/          # base.py (ScopedRepository) + one per table family,
│                              # plus reports.py, detection.py, export.py
├── migrations/
│   ├── env.py                 # target_metadata = SQLModel.metadata
│   └── versions/              # 14 hand-reviewed migrations
└── tests/
    ├── conftest.py            # testcontainers Postgres, fixtures, client
    ├── factories.py           # polyfactory
    ├── unit/                  # pure logic, no DB
    └── integration/           # API + real Postgres
```

### 6.2 Frontend

A client-rendered SPA (adapter-static). All data goes through the typed `openapi-fetch`
client; state is Svelte 5 runes; forms are Superforms in SPA mode.

```text
frontend/
├── vite.config.ts             # sveltekit (runes, adapter-static fallback index.html),
│                              # tailwind, paraglide, dev proxy /api → :8000
├── components.json            # shadcn-svelte config
├── project.inlang/ messages/  # Paraglide (base locale fr; catalogue still a stub)
├── playwright.config.ts
├── e2e/                       # core-loop.spec.ts + an OFX fixture
├── static/                    # favicons, robots.txt
└── src/
    ├── hooks.ts               # Paraglide reroute
    ├── hooks.server.ts        # build-time only: stamps lang/dir into the fallback page
    ├── lib/
    │   ├── api/               # schema.d.ts (generated, committed) + client.ts
    │   ├── components/        # Amount, MoneyPill, MoneyInput, SearchSelect, charts…
    │   │   ├── page/          # PageHeader, SubNav
    │   │   ├── shell/         # AppRail, MobileHeader/Tabs, MoreSheet, CommandPalette,
    │   │   │                  # NotificationsPanel
    │   │   └── ui/            # shadcn-svelte primitives
    │   ├── features/          # per-domain components + Zod schemas
    │   ├── state/             # auth.svelte.ts, shell.svelte.ts
    │   └── money.ts date.ts envelope.ts insights.ts nav.ts utils.ts
    └── routes/
        ├── (auth)/login/
        └── (app)/             # shell + auth guard; one folder per page
```

Pages and components: [ui-pages.md](ui-pages.md). Visual system:
[design-system.md](design-system.md).

### 6.3 Repository

```text
solde/
├── backend/  frontend/        # the two halves
├── docker/Dockerfile          # one multi-stage image
├── scripts/                   # backup.sh, restore.sh, backup_roundtrip.sh
├── docs/                      # these documents
├── .claude/skills/solde-dev/  # the coding-agent skill that points into docs/
├── .github/workflows/ci.yml
├── compose.yaml               # postgres + app (+ optional backup profile)
├── justfile                   # every dev task
└── .env.example
```

Backend and frontend live together so type generation (backend OpenAPI → frontend
`schema.d.ts`) and the single image are easy to wire.

## 7. Where invariants are enforced

| Invariant | Service layer | Database |
|---|---|---|
| Split lines sum to the parent | `services/transactions.py` → `422 SPLIT_SUM_MISMATCH` | — (service only) |
| Transfer = two zero-summing legs | `services/transfers.py` writes, edits and deletes the pair in one commit | shared `transfer_group_id`, one DB transaction |
| `TRANSFER` ⇒ no category | service sets `category_id = NULL`; `/transactions` refuses `type=TRANSFER` | — (service only) |
| Sign matches type; category type matches | `services/transactions.py` → `422` | — |
| Reconciled rows are immutable | `services/transactions.py`, `transfers.py` → `422` | — |
| OFX id unique per account | `import_dedup.py` | partial unique `(account_id, external_id)` |
| An occurrence posts at most once | `services/schedules.py` checks first | partial unique `(scheduled_id, date)` |
| Money is integer centimes | `core/money.py` raises on `float` | `BIGINT` columns |
| Balance = start + Σ amount | derived in `services/accounts` | no balance column |
| One allocation per category-month | upsert in `repositories/budgets.py` | unique `(category_id, month)` |
| One goal per category | `409` in `services/goals.py` | unique `savings_goals.category_id` |
| One statement close per account-date | `services/reconciliations.py` | unique `(account_id, statement_date)` |
| Unique names per user (payee, tag, saved search) | `409` in services | unique `(user_id, name)` |
| One payee per alias pattern | `422` in `services/rules.py` | — (plain index on `(user_id, pattern)`) |
| User isolation | `ScopedRepository` filters every read on `user_id` | `user_id` foreign keys |

A unique-constraint race that slips past a service check becomes a `409 CONFLICT` through
a global `IntegrityError` handler rather than a 500.

## 8. Cross-cutting concerns

- **Configuration.** `core/config.py` (pydantic-settings) reads the environment and the
  repo-root `.env`. `SECRET_KEY` is required. A `postgresql://` `DATABASE_URL` is rewritten
  to `postgresql+psycopg://`. The full list is in `.env.example`.
- **Authentication.** Email + password, Argon2 via pwdlib. Login sets an httpOnly,
  `SameSite=Lax` cookie holding the user id signed with itsdangerous (lifetime
  `SESSION_MAX_AGE_DAYS`, `Secure` from `SESSION_COOKIE_SECURE`). `current_user` rejects a
  bad signature or an inactive user on every request. There is no bearer-token transport.
- **CSRF** (`core/csrf.py`). Double-submit: any response without one sets a readable
  `solde_csrf` cookie, and every unsafe method must echo it in `X-CSRF-Token`, or get
  `403 CSRF_FAILED`. The SPA client does this automatically.
- **Rate limiting** (`core/ratelimit.py`). A per-IP request rate on `/auth/*` plus a
  per-account lockout after consecutive failed logins, both `429` with `Retry-After`. The
  counters live in process memory, so with several instances each limits on its own.
- **Errors.** One envelope, `{"error": {"code", "message", "details"}}`. Services raise
  `DomainError` subclasses (`core/errors.py`); FastAPI validation errors are re-shaped into
  `400 VALIDATION_ERROR`. With `DEBUG=true` the envelope names the file and line that
  rejected the request.
- **Logging** (`core/logging.py`). Stdlib logging with uvicorn's formatter, and a
  `RequestLoggingMiddleware` that stamps a request id and times each request. With
  `DEBUG=true` it also logs query params, headers and bodies, redacting sensitive keys
  and never reading uploads into memory.
- **Time.** "Today" and "the current month" are read in `TIMEZONE` (default
  `Europe/Paris`), matching what the user's browser considers today.
- **Locale.** The backend stores locale-neutral data (centimes, ISO dates) and writes
  English error messages; the client formats with `Intl` `fr-FR` and writes the French.

## 9. Data and migrations

- The SQLModel classes create the tables; [schema.dbml](schema.dbml) documents them and
  must be kept in step.
- **Alembic** with `target_metadata = SQLModel.metadata`. **Autogenerated migrations are
  always hand-reviewed**: autogenerate misses some type, server-default and enum changes.
  Enum value changes are written by hand.
- Migrations are additive, expand then contract: FastAPI Cloud rollouts overlap old and
  new code.
- The app migrates itself at startup when `MIGRATE_ON_STARTUP=true` (the Docker image sets
  it). Locally it is `just migrate`.
- The first-run seed (`app/seed.py`) creates the admin from `ADMIN_EMAIL` /
  `ADMIN_PASSWORD` **and** the default French category tree, in one commit, only while the
  users table is empty, so it is safe on every start.

## 10. Testing

The invariants are the test suite: about 500 backend tests (pytest).

- **Unit** (`tests/unit`): money, the budget recurrence and its worked example, dedup
  classification, OFX/CSV parsing, rule matching, recurrence expansion, detection, loan
  schedules and debt payoff, forecast maths. No database.
- **Integration** (`tests/integration`): the API against **real PostgreSQL through
  testcontainers**, never SQLite, because the dedup, budget and report SQL needs the real
  engine. Covers every resource, the conservation identity, import round-trips (re-import
  is a clean duplicate, undo restores balances), CSRF and rate limits.
- **End-to-end** (`frontend/e2e/core-loop.spec.ts`, `just e2e`): Playwright over the built
  SPA served by FastAPI, on a throwaway `solde_e2e` database. Login → account → expense →
  OFX import → assign budget, then asserts the conservation identity through the API.
- **Frontend checks**: `svelte-check` in CI; no unit tests for components.

Test file basenames must be unique across `unit/` and `integration/` (pytest's rootdir
import mode).

## 11. Build, CI and deployment

**Type generation.** `just gen-types` exports `backend/openapi.json` with
`app/scripts/export_openapi.py`, then runs `openapi-typescript` into
`frontend/src/lib/api/schema.d.ts`, which is committed. CI fails if it drifts.

**CI** (`.github/workflows/ci.yml`, on pushes to `main` and every pull request): five
independent jobs.

```mermaid
flowchart LR
    PUSH([push / PR]) --> BE["backend<br/>uv sync · ruff · pytest"]
    PUSH --> FE["frontend<br/>pnpm install · svelte-check · build"]
    PUSH --> TD["types-drift<br/>gen-types · git diff --exit-code"]
    PUSH --> BR["backup-roundtrip<br/>just backup-check"]
    PUSH --> E2E["e2e<br/>just e2e (report on failure)"]
```

**Docker image** (`docker/Dockerfile`). Stage 1 (`node:26-slim`, pnpm through corepack)
builds the SPA; stage 2 (`python:3.15-slim`, `uv sync --frozen --no-default-groups`)
copies it to `backend/frontend_build/`, runs as a non-root user, sets
`MIGRATE_ON_STARTUP=true`, and starts `fastapi run`.

**Compose** (`compose.yaml`). `postgres` (18-alpine) and `app`, with healthchecks, plus an
opt-in `backup` profile: a sidecar that dumps daily into `./backups`, records the run in
`backup_runs`, and prunes after `BACKUP_KEEP_DAYS`.

**FastAPI Cloud.** `just deploy` builds the SPA into `backend/frontend_build/` and runs
`fastapi deploy` from `backend/`. The runtime scales to zero and overlaps old and new code
during rollouts, which is why import drafts live in Postgres, startup work takes advisory
locks, connections use `pool_pre_ping`, and migrations stay expand-then-contract. Several
instances are safe; only the login rate-limit counters are per process.

**Backups.** `just backup` / `restore` / `backup-check` wrap `pg_dump -Fc` and
`pg_restore --clean --if-exists`, run inside the compose `postgres` container so client
and server versions always match. Attachments are bytes in Postgres, so the dump covers
them. Instructions: the root [README](../README.md#backups).

## 12. Conventions

- Money columns: signed `BIGINT` centimes (inflow positive). The one exception is
  `loan_details.interest_rate`, `numeric(6,3)`, `Decimal` in code.
- IDs are UUIDs. Timestamps are `timestamptz`; accounting dates are `date`.
- Enums are UPPER_SNAKE native PostgreSQL enums; free-form kinds (notification kinds,
  rule fields) are text validated by the API models.
- API: `/api/v1`, plural resources, `user_id` never in a path or body.
- Services take `(session, user, …)` explicitly and are the only layer that commits.
- Python: ruff, line length 100, `py315` target. Format only the files you touch.
