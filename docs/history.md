# History

How Solde got here, release by release, and the decisions that shaped it. The other
documents describe the app as it is; this one records why it is that way. Release
planning documents were condensed into this page when the repository went public.

```mermaid
timeline
    title Solde releases (2026)
    July 31 : v1 — the core loop
    August : v2.0 Finish the line
           : v2.1 Automation and foresight
    September 5 : v2.2 Detection and insights
    September 13 : v3.0 Trust the tool
                 : v3.1 The real balance sheet
    October 26 : Dependency refresh and API reshape
    October 27 : v3.2 Attention
               : Frontend rebuilt to the redesign
```

## v1 — the core loop (2026-07-31)

**Goal:** log in, set up accounts, import a bank file without duplicates, categorise into a
zero-based envelope budget with rollover, track a savings goal, and see it all on a
dashboard, in French and in euros.

Built as vertical slices (each milestone shipped API and UI together), walking skeleton
first: foundations → accounts and categories → the ledger → import and dedup → the budget
engine → goals → dashboard → hardening. The acceptance tests at the end of
[import.md](import.md) and [budget.md](budget.md) became real tests.

Decisions that changed during the build:

- **Goals are funded by assignment, not transfers.** The spec had goals funded by transfers
  into a linked savings account. A goal became a category with a target, so funding it is
  assignment; this removed earmark drift and kept the conservation identity intact.
- **Column auto-detection replaced saved import profiles.** Detecting columns from the
  header row each time is less state, and works on the first import from a new bank.
- **No import tables.** A batch is an `import_batch_id` stamp on each row; history is
  derived by grouping it.
- **Import undo got built anyway** (it was deferred), because derived balances made it
  nearly free.
- **A lenient OFX fallback** was added because real exports violate the spec.
- **Reconcile-on-import:** matching an incoming bank row to a hand-entered one required
  fingerprinting *every* transaction.

v1 shipped without data export, trend reports, CSRF protection, rate limiting, CI or backups.

## v2.0 — Finish the line (August)

Closed what v1 shipped without: full data export (JSON, and a zip of CSVs because one flat
file can't carry a relational export), CSRF double-submit and login rate limiting, the
net-worth and cash-flow trends with dashboard drill-down, category reordering, and
`exclude_from_budget`, whose spending flows through Ready-to-Assign with the conservation
identity intact.

## v2.1 — Automation and foresight (2026-08-25)

The headline theme, chosen because manual upkeep is the first reason finance tools get
abandoned.

- **Recurring transactions:** RRULE templates, computed upcoming occurrences (no phantom
  pending rows), prompt-to-confirm by default, and post-once guaranteed by a partial unique
  index.
- **Rules and payee aliases:** normalised text matching, first match by priority wins, rules
  fill blanks and never overwrite, `exclude` pre-sets a skip instead of dropping a row.
- **Foresight:** the forecast (count every euro once; never project income that hasn't
  arrived), safe-to-spend read straight from the budget, and the subscription tracker.

## v2.2 — Detection and insights (2026-09-05)

Recurring detection (a suggestion is a pre-filled schedule that starts in the *future*, so
accepting one can never backfill history; dismissals are stored on the group) and the
insights feed (like is compared with like, pro-rated month-to-date, floors on percent and
amount, an empty feed is a valid answer). One new table: the dismissals.

## v3.0 — Trust the tool and v3.1 — The real balance sheet (2026-09-13)

**Decisions (2026-09-12):** one user for now and EUR only, so households and multi-currency
stay deferred. The user holds both a loan and an investment account, so valuations and loan
terms are in scope. Adjustments are a system category rather than a new transaction type.
No SMTP, so no email digest. CI on GitHub Actions. Reconciliation undo is latest-only.

- **v3.0, infrastructure debt:** CI (five jobs), `just backup` / `restore` / `backup-check`
  and the compose backup profile, the Playwright core-loop smoke, user deactivation with a
  last-admin guard, the dark-mode toggle and date-range presets.
- **v3.1, honest balances:** adjustments, guided statement reconciliation (a close is a
  proof, computed from reconciled rows so late bank rows land in the next close),
  valuations for off-budget accounts (a valuation is a fact; balances still derive), loan
  terms with a derived amortisation schedule, and the trends and budget-performance reports.

## Dependency refresh and API reshape (2026-10-26)

Python 3.15, PostgreSQL 18, SQLAlchemy 2.1, FastAPI 0.162, SvelteKit 3, Node 26. The API was
reshaped where it bought fewer endpoints; **no feature was removed** except the unused
bearer-token transport.

**Upgrading an install from PostgreSQL 17.** Compose now mounts a new `solde_pg18_data`
volume (PostgreSQL 18 images keep their data one directory lower), so the old data doesn't
carry over by itself. With the *old* checkout, take a dump (`just backup`); with the new
one, bring the database up (`just dev-db`) and `just restore backups/solde-<stamp>.dump`,
then start the app. The old volume is left untouched as the rollback.

- `POST /accounts/{id}/archive` and `POST /categories/{id}/archive` became `PATCH` with
  `is_active` / `is_archived`; the status endpoints folded into `PATCH /transactions/{id}`
  and the bulk `PATCH /transactions`; `/networth` became `/reports/net-worth`;
  `GET /accounts/{id}/balance` and `POST /schedules/run-auto-post` were removed; login
  returns the user instead of a token.
- The auto-post sweep moved in-process (the FastAPI lifespan). Export became table-driven,
  after the hand-kept list had silently missed four tables. One balance rule
  (`services/accounts`) replaced several copies.
- **FastAPI Cloud readiness (2026-10-27):** import previews moved from process memory to
  `import_drafts`; migrations and the first-admin seed run at startup under an advisory
  lock (the Docker entrypoint script went away); the sweep takes a try-lock; `pool_pre_ping`.

## v3.2 — Attention, and the frontend rebuild (2026-10-27)

- **In-app notifications** composed from the insights, upcoming bills and goals, refreshed
  on read and by the sweep, deduplicated on `(kind, subject, period)`. The design called for
  a client-fired refresh and a cron script; neither was needed once the sweep was in-process.
- **Debt payoff** (snowball vs avalanche), **attachments** (bytes in Postgres rather than on
  disk, because FastAPI Cloud has no persistent filesystem, and `pg_dump` then covers
  receipts), **saved searches**, and keyboard shortcuts.
- **Every API gap the redesign showed:** bulk recategorise, tag and delete; category merge
  and reorder; rule match counts and previews; payee usage and alias provenance (and alias
  learning from import corrections); import row reasons, category sources and draft expiry;
  the register's running balance; account flows; envelope history; ⌘K search; editing your
  own account; the backup status.
- **The frontend was rebuilt** to a new design: blue for available money and the main action,
  orange only for problems, one dark hero per page, a home page around safe-to-spend, a
  first-run welcome flow, the ⌘K palette and a notifications panel. See
  [design-system.md](design-system.md) and [ui-pages.md](ui-pages.md).
- **Skipping a schedule occurrence** (REC-6), for bills the import already brought in.

## Since

- **2026-11-07:** filtering the register by category matches split lines too, so the
  register and the envelope agree, and a split row shows that category's share.
- **2026-12-19:** a valuation dated in the future no longer moves a balance. The account
  cards started from the latest valuation whatever its date, so one mistyped entry replaced
  today's value there, and in net worth and loan projections. Future dates are now refused
  on entry, and one already stored is ignored until its day comes (delete it if it was a typo).
