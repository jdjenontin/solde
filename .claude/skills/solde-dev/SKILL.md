---
name: solde-dev
description: >-
  Development assistant for Solde — a self-hosted personal-finance / zero-based
  envelope-budgeting app (FastAPI + SQLModel + SvelteKit, Python 3.15, PostgreSQL 18).
  Use this skill for ANY work on the Solde codebase: writing or reviewing backend
  or frontend code, adding features, models, Alembic migrations, API endpoints,
  the envelope-budget engine, savings goals, or the CSV/OFX import + deduplication
  pipeline. Consult it whenever a task mentions Solde, or its domain — accounts,
  transactions, transfers, splits, categories/envelopes, budgets, savings goals,
  payees, schedules, rules, reconciliation, reports, dashboards, bank import — or
  references any of the Solde docs in docs/, EVEN IF the user doesn't explicitly ask
  for the docs. It keeps changes consistent with the project's correctness invariants
  (integer-centime money, derived balances, envelope conservation, dedup) and its
  layered architecture.
---

# Solde — Development Assistant

Solde is a **self-hosted personal-finance manager** for a small trusted group whose data
stays private to each user: accounts, transactions, **zero-based envelope budgeting**,
savings goals, schedules and rules, reports and forecasts, and **CSV/OFX import with
deduplication**. Single-currency (EUR), French UI.

**The design lives in `docs/` at the repository root**, written as-built. Read the
document that governs your task (map below) instead of re-deriving decisions. When the
code and a document disagree, the code wins and the document is the bug: fix it in the
same change.

Your job when this skill is active: implement and review Solde code that **honours the
design and never breaks the correctness spine below**. When a request conflicts with an
invariant, surface the conflict rather than silently violating it.

## Document map — open the one that governs your task

| Task | Read |
|------|------|
| Orientation, glossary, principles | `docs/README.md` |
| Structure, layering, unit of work, jobs, CI, deploy | `docs/architecture.md` |
| Libraries and why they're there | `docs/tech-stack.md` |
| Entities, relationships, invariants | `docs/data-model.md` |
| The schema, column by column | `docs/schema.dbml` |
| Transactions, transfers, splits, statuses, reconciliation, adjustments, valuations, loans, attachments | `docs/ledger.md` |
| **Any budget / envelope / goal math** | `docs/budget.md` |
| **Any import / dedup work** | `docs/import.md` |
| Schedules, skips, auto-post, rules, payee aliases, recurring detection | `docs/automation.md` |
| Net worth, cash flow, forecast, safe-to-spend, insights, trends, debt payoff, notifications | `docs/reports.md` |
| Adding or changing an endpoint | `docs/api.md` |
| **Visual system: tokens, colours, components** | `docs/design-system.md` |
| Pages, layout, routes, deep links, shortcuts | `docs/ui-pages.md` |
| What's built, deferred, out of scope; requirement IDs | `docs/features.md` |
| Why things are the way they are; release history | `docs/history.md` |

## The correctness spine — never violate these

These invariants are what make a finance app trustworthy. Treat any change that breaks one
as a bug, whatever was asked.

1. **Money is integer centimes, never float.** `12,34 €` → `1234`. Amounts are signed
   `BIGINT` (inflow +, outflow −). Parse through `core/money` (`Decimal` only while parsing
   and inside `core/loans.py`, never stored). A `float` anywhere in the money path is a
   defect.
2. **Balances are derived, never stored.** `balance = start + Σ amount`, where start is the
   latest valuation on or before the date (off-budget accounts only) or else
   `opening_balance`. No balance column, no code path that writes one. Same for envelope
   figures, goal progress and loan schedules.
3. **Transfers are two linked rows** sharing `transfer_group_id`, summing to zero, created,
   edited and deleted as a pair; `type = TRANSFER` carries no category.
4. **Splits sum to the parent amount** (else `422`). A split row has `is_split = true`,
   null `category_id`, and its lines carry the categories.
5. **Dedup is occurrence-count (multiset) matching, not naive equality.** OFX `FITID` is the
   strong key (partial unique `(account_id, external_id)`); the `fingerprint`, computed for
   **every** transaction including manual ones, pairs incoming occurrences one-to-one with
   stored ones, so two genuine same-day, same-amount purchases aren't merged. Fuzzy
   near-matches go to **review, never auto-dropped**; confirming a manual match
   **reconciles** it. Nothing is written until the user confirms the preview; every
   inserted row carries `import_batch_id` for one-shot undo.
6. **The budget conserves money.** `ready_to_assign + Σ available = Σ on-budget balances`,
   with Ready-to-Assign defined as the residual. Positive leftovers carry only if
   `rollover_enabled`; **overspend never carries**. Income feeds RTA, not an envelope's
   activity. `exclude_from_budget` categories (including the `ADJUSTMENT` system category)
   are left out of envelopes, so their spending flows through RTA.
7. **Every query is `user_id`-scoped**, through `ScopedRepository`. No cross-user access.
8. **One classification axis: category = envelope.** Tags are the orthogonal axis. A goal is
   a category with a target, funded by assignment, never by a transaction. `on_budget`
   accounts feed RTA; all active accounts feed net worth.

**Domain rules that ride on the spine** (details in the governing doc):

- A recurring occurrence posts **at most once** (partial unique `(scheduled_id, date)`);
  `auto_post` and manual posting share one path. Skipped occurrences count nowhere.
- **Rules fill blanks, never overwrite**; first match by priority wins; text matches the
  normalised description; `exclude` only pre-sets an import row to skip.
- **A forecast counts every euro once and never projects income that hasn't arrived.**
- **A detected recurrence is a proposal that starts in the future** (`dtstart` = the next
  expected occurrence), so accepting one can never backfill history.
- **An insight compares like with like or stays silent.**
- **A reconciliation never moves money and is a proof, not a draft**; undo is latest-only;
  a row locked by a close stays `RECONCILED` until the close is undone.
- **Ledger should have seen it → adjustment; ledger can't see it → valuation.** Valuations
  are refused on on-budget accounts.
- **Loan figures are derived, never stored**: `Decimal` only inside `core/loans.py`, every
  returned field `int` centimes.

## Architecture rules

- **Layering:** `api → services → repositories → DB`. Thin routes (parse, call a service,
  return); business logic and invariants live in **services**.
- **Repositories own ALL data access.** They receive the request's `Session`, scope by
  `user_id`, and use SQLModel for CRUD or SQLAlchemy Core for analytics; the service never
  knows which. Repositories **never commit**.
- **Unit of work:** the request creates the session (`get_session`), services take it as an
  argument, and the **outermost service commits once**. A service must **never** create its
  own session. Background jobs and scripts create one at their outer boundary.
- **Separate read/write Pydantic schemas**, distinct from the ORM models, so the OpenAPI
  document and the generated TypeScript stay precise.
- **Layout:** `app/core/`, `app/models/`, `app/schemas/`, `app/api/`, `app/services/`,
  `app/repositories/`, `app/jobs.py` (startup migration + the auto-post/notifications
  sweep). The SPA is served by FastAPI `app.frontend()`. Full tree: `docs/architecture.md` §6.

## Stack

Python 3.15, **sync** FastAPI + SQLModel + SQLAlchemy 2.1, psycopg 3, PostgreSQL 18, Alembic
(**hand-review autogenerated migrations**; enum changes are manual). Auth: pwdlib/Argon2,
a signed httpOnly cookie session (itsdangerous), double-submit CSRF, in-memory login rate
limits. Import: ofxtools (strict) + a regex fallback, charset-normalizer. Recurrence:
python-dateutil. Frontend: SvelteKit 3 / Svelte 5 SPA (adapter-static), Tailwind 4,
shadcn-svelte on bits-ui, Superforms + Zod, Paraglide (fr), hand-written SVG charts (no
chart or table library), openapi-typescript + openapi-fetch. Details: `docs/tech-stack.md`.

## Frontend / UI conventions

Build with **shadcn-svelte primitives** and the existing components using the **design
tokens** (`docs/design-system.md`); page structure in `docs/ui-pages.md`. Light and dark
both come from the tokens.

- **Tokens are the source of styling** (`bg-card`, `text-muted-foreground`,
  `text-subtle-foreground`, `border-border-soft`, `bg-primary-tint`, `bg-inverse`,
  `text-positive`, `text-negative`, `bg-warning-bg`). Never hardcode hex in components.
- **The money-colour rule (critical):** **blue (`text-positive`) = income / money available;
  orange (`text-negative`) = a problem**: overspend, a negative À affecter, an overdrawn
  *asset* account, a forecast below zero. Normal expenses, transfers and a **liability's**
  negative balance stay ink; check `is_liability` before reaching for orange. Render money
  through `Amount` / `MoneyPill`, never colour it ad hoc.
- **Money formatting:** state holds integer centimes; render with `formatCentimes()` →
  `1 234,56 €`; parse with `parseAmountToCentimes()`. Never float maths on money.
- **Dates:** `formatDate()` → `DD/MM/YYYY`; today is `todayIso()` (local), never
  `toISOString().slice(0,10)`.
- **Copy:** the UI is French; server messages are English, so match on `errorCode()` and
  write French copy.
- **Patterns:** one dark `bg-inverse` hero per page; cards `rounded-2xl border p-5`, no
  shadow; `PageHeader` + `SubNav`; status by shape (dashed / outlined ✓ / filled 🔒);
  destructive buttons are outlined orange; every destructive action goes through
  `AlertDialog`; lists that grow with the user's data use `SearchSelect`. Every dialog a link
  might open has a query-param deep link (`docs/ui-pages.md` §1).

Frontend pitfalls to reject: colouring expenses or a loan's balance orange; hardcoded colours
or spacing instead of tokens; dynamic Tailwind class names (they're purged; use an inline
`style` for computed grids); money or dates formatted without the helpers; a bespoke
component where a primitive or an existing feature component would do; a horizontal page
scroll at 390 px.

## Workflow

- **Read the governing doc first**; the hard decisions are made, don't reinvent them.
- **Adding an entity or field** touches, in order: SQLModel model → Alembic migration
  (hand-reviewed) → read/write schemas → repository → service → router → `just gen-types`
  (commit `schema.d.ts`; CI fails on drift) → frontend → `docs/schema.dbml` and the
  governing doc.
- **Tests:** unit-test the pure core (money, budget maths, dedup, parsing, recurrence,
  loans) with no DB; integration-test against **real Postgres via testcontainers**, never
  SQLite. Keep test file basenames unique across `tests/unit` and `tests/integration`.
- **Run:** `just test-backend`, `just lint`, `cd frontend && pnpm check`; `just e2e` for the
  core loop. Format only the files you touched (`ruff format <files>`), not the tree.
- **Documentation is part of the change:** a behaviour change updates the doc that
  describes it, in the same commit.

### Navigating the code with ripwire (if installed)

If `ripwire` is on PATH (`ripwire . --verb`), use it instead of grepping or reading whole
files; the `ripwire-*` skills carry the full verb set. The Solde moments where one verb pays
for itself:

| Solde moment | Run |
|--------------|-----|
| Starting a multi-symbol feature | `ripwire . --pack-task="<the task, naming the endpoint/table>"` |
| "Where is X computed": a balance, RTA, a fingerprint, the forecast average | `ripwire . --for="<in words>"` |
| Reading one service/repository function | `ripwire . --expand=backend/app/services/reports.py:net_worth` |
| About to add a route / service / repository method | `ripwire . --exemplar="<what you're writing>"` |
| Touching the spine: money helpers, `transaction_sums`, budget aggregates, dedup, `validate_category_type`, the status ladder | `ripwire . --impact=SYM` **before** editing |
| Adding a field to an entity | `ripwire . --uses=<ModelName>` |
| A failing test or a stack trace | `ripwire . --from-trace=-` with the trace on stdin |
| Before saying a task is done | `ripwire . --quality-delta`, then `--edit-check=SYM` on changed public symbols, then `--affected=<files>` and run those tests |

## Common pitfalls to reject

- Float or `Decimal` for *stored* money; any `balance` column.
- "fingerprint exists → duplicate" (silently drops legitimate same-day repeats).
- Auto-dropping fuzzy dedup matches instead of routing them to review.
- Putting income into an envelope's `activity`.
- Carrying a negative envelope balance into the next month.
- A valuation on an on-budget account, or an adjustment that edits `opening_balance`.
- A service opening its own DB session, or a repository committing.
- Missing `user_id` scoping in a repository query.
- Reusing one Pydantic model as table + every API shape.
- Storing a computed figure (forecast, loan schedule, insight) instead of deriving it.
- Async FastAPI/SQLModel "for scale": the app is intentionally sync.

When in doubt, the whole system reduces to one spine: **integer-centime money, derived
balances, and the budget conservation identity.** Protect those and most correctness follows.
