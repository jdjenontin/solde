# API reference

The HTTP contract: conventions, then every endpoint by resource. **The source of truth is
the routers in `backend/app/api/`**; the live OpenAPI document is at `/docs` and
`/openapi.json` on a running instance, and `just gen-types` turns it into
`frontend/src/lib/api/schema.d.ts`. The rules behind each resource live in the domain
documents linked from each section.

## 1. Conventions

- **Base path** `/api/v1`; every path below is relative to it.
- **Auth.** The signed httpOnly session cookie set by `POST /auth/login`, the only
  transport. **`user_id` never appears in a path or body**: the server derives it, and
  there is no way to address another user's data. Admin-only routes return `403` to members.
- **CSRF.** Every response that arrives without one sets a readable `solde_csrf` cookie;
  every `POST` / `PUT` / `PATCH` / `DELETE` must echo it in `X-CSRF-Token`, or get
  `403 CSRF_FAILED`.
- **Rate limits.** `/auth/*` is capped per IP, and consecutive failed logins lock the
  account (`LOGIN_MAX_ATTEMPTS`, `LOGIN_LOCKOUT_SECONDS`). Both return `429` with
  `Retry-After` and `details.retry_after_seconds`.
- **Money is integer centimes**, always: `-1234` is −12,34 €. Never send or expect a float.
- **Dates** are ISO date-only (`2026-03-12`); timestamps are RFC 3339; budget months and
  report bounds are `YYYY-MM`.
- **IDs** are UUIDs.
- **Partial updates.** `PATCH` applies only the keys sent (`exclude_unset`), so
  `"parent_id": null` clears a field while omitting it leaves it alone.
- **Pagination.** `GET /transactions` takes `limit` (default 50, max 200) and an opaque
  `cursor` (keyset on `date desc, id`) and returns `{data, next_cursor}`. Other lists are
  plain arrays of small, bounded collections.
- **Concurrency.** Last write wins; no `If-Match`. Import commit is naturally single-shot.

### Errors

One envelope, the right status:

```json
{ "error": { "code": "SPLIT_SUM_MISMATCH", "message": "Splits (-5678) must equal the transaction amount (-5000).", "details": {} } }
```

| Status | Codes | When |
|---|---|---|
| 400 | `VALIDATION_ERROR` | The request shape is wrong (`details.errors`). FastAPI's validation errors are re-shaped into this, not 422. |
| 401 | `UNAUTHORIZED` | No valid session. |
| 403 | `FORBIDDEN`, `CSRF_FAILED` | Not allowed; missing or wrong CSRF header. |
| 404 | `NOT_FOUND` | Missing, or another user's. |
| 409 | `CONFLICT` | A unique key (also raised by the database as a backstop). |
| 422 | `UNPROCESSABLE`, `SPLIT_SUM_MISMATCH`, `RECONCILIATION_MISMATCH` | A business rule the services enforce. |
| 429 | `TOO_MANY_REQUESTS` | Rate-limited or locked out. |

Messages are English; the client matches on `code` and writes French copy.

## 2. Auth and users

| Method | Path | Purpose |
|---|---|---|
| POST | `/auth/login` | email + password → session cookie; returns the `UserRead` |
| POST | `/auth/logout` | end the session |
| GET | `/auth/me` | the current user |
| PATCH | `/auth/me` | `display_name`; `new_password` requires `current_password` (422 otherwise) |
| GET / POST | `/users` | *(admin)* list / create (invite) |
| PATCH | `/users/{id}` | *(admin)* `display_name`, `role`, `is_active`. Refuses self-deactivation and losing the last active admin (422). An inactive user's sessions fail on the next request. |

## 3. Accounts

Rules: [ledger.md](ledger.md).

| Method | Path | Purpose |
|---|---|---|
| GET / POST | `/accounts` | list with derived balances (`?active=`, `?on_budget=`, `?type=`) / create |
| GET / PATCH | `/accounts/{id}` | one / edit; `{"is_active": false}` archives |
| POST | `/accounts/{id}/adjustments` | `{date, amount, note?}` → one transaction on the `ADJUSTMENT` category |
| GET / POST | `/accounts/{id}/valuations` | list / upsert `{date, value, note?}` (off-budget only, not in the future, sign follows `is_liability`) |
| DELETE | `/accounts/{id}/valuations/{vid}` | remove; balances fall back |
| GET | `/accounts/{id}/reconcile` | `?statement_date=&statement_balance=` → preview: `reconciled_balance`, `candidates` (cleared ones `suggested`), `difference`, `latest_statement_date` |
| GET / POST | `/accounts/{id}/reconciliations` | history (newest first, `transaction_count`) / close `{statement_date, statement_balance, transaction_ids}` |
| DELETE | `/accounts/{id}/reconciliations/{rid}` | undo the latest close only (409 otherwise) |
| GET / PUT / DELETE | `/accounts/{id}/loan` | `LOAN` terms + derived projection: `outstanding`, `payoff_date`, `remaining_interest`, `payments_remaining`, `schedule[]` |
| GET | `/accounts/{id}/flows` | `?from=&to=` → income, expense, transfers in/out, `net_contributions`, `gain` |

An account read carries everything the client must not compute itself:

```json
{
  "id": "…", "name": "Compte courant", "type": "CHECKING",
  "on_budget": true, "is_liability": false, "currency": "EUR",
  "balance": 128450, "cleared_balance": 125000, "reconciled_balance": 120000,
  "latest_valuation_date": null, "last_imported_at": "…", "last_reconciled_on": "2026-10-31"
}
```

## 4. Categories, payees and tags

Rules: [budget.md](budget.md), [ledger.md §8](ledger.md#8-payees-and-tags),
[automation.md §4](automation.md#4-payee-aliases).

| Method | Path | Purpose |
|---|---|---|
| GET / POST | `/categories` | flat list, parents before children (`?type=`, `?include_archived=`) / create |
| PATCH | `/categories/{id}` | rename, recolour, `rollover_enabled`, `exclude_from_budget`, reparent, `is_archived` (`type` is fixed) |
| POST | `/categories/reorder` | `{ids}` → `sort_order` follows the list |
| POST | `/categories/{id}/merge` | `{source_category_ids}` fold into `{id}` |
| GET / POST | `/payees` | autocomplete (`?search=`, with `transaction_count`, `last_used`) / create |
| PATCH | `/payees/{id}` | rename, `default_category_id` |
| POST | `/payees/{id}/merge` | `{source_payee_ids}` → `{payee, merged_payee_ids, transactions_repointed}` |
| GET / POST | `/payees/{id}/aliases` | list / add `{pattern, match_type}` |
| DELETE | `/payees/{id}/aliases/{alias_id}` | remove one |
| GET / POST | `/tags` | list (`?search=`) / create |
| PATCH / DELETE | `/tags/{id}` | rename / delete (cascades links) |

There is no `DELETE` for categories or payees: archiving and merging are the removal paths,
so history stays intact. Names are unique per user (`409`).

## 5. Budget and goals

Rules: [budget.md](budget.md).

| Method | Path | Purpose |
|---|---|---|
| GET | `/budget/{YYYY-MM}` | the month view: per-category own + `rollup_*` figures, `total_*`, `ready_to_assign` |
| PUT | `/budget/{YYYY-MM}/categories/{id}` | set `assigned_amount` (expense categories only) |
| POST | `/budget/{YYYY-MM}/move` | `{from_category_id, to_category_id, amount}` between two envelopes |
| GET | `/budget/{YYYY-MM}/categories/{id}/history` | `?months=6` → past months, `average_activity`, `suggested_assigned` |
| GET / POST | `/goals` | list with `progress`, `percent` / create (exactly one of `category_id`, `name`) |
| GET / PATCH / DELETE | `/goals/{id}` | one / edit target, date, status / delete (the category stays) |

Both budget writes **return the recomputed month view**, so `ready_to_assign` and every
`available` stay consistent in one round-trip:

```json
{
  "month": "2026-03", "ready_to_assign": 12300,
  "total_assigned": 40000, "total_activity": -35678, "total_available": 4322,
  "categories": [
    { "category_id": "…", "name": "Courses", "parent_id": "…",
      "assigned": 40000, "activity": -35678, "available": 4322,
      "rollup_assigned": 40000, "rollup_activity": -35678, "rollup_available": 4322,
      "rollover_enabled": true }
  ]
}
```

## 6. Transactions and transfers

Rules: [ledger.md](ledger.md).

| Method | Path | Purpose |
|---|---|---|
| GET | `/transactions` | filtered, keyset-paginated list |
| POST | `/transactions` | create income / expense, with optional splits and tags |
| PATCH | `/transactions` | bulk edit, all or nothing: `{ids, status?, category_id?, add_tag_ids?, remove_tag_ids?}` |
| POST | `/transactions/bulk-delete` | `{ids}`, all or nothing |
| GET / PATCH / DELETE | `/transactions/{id}` | one (with splits, tags) / edit, including `status` / delete |
| GET / POST | `/transactions/{id}/attachments` | list / upload (multipart `file`) |
| GET / DELETE | `/transactions/{id}/attachments/{aid}` | the file inline / detach |
| POST | `/transfers` | `{from_account_id, to_account_id, amount, date, note?}` → the linked pair |
| GET / PATCH / DELETE | `/transfers/{group_id}` | both legs / edit both / delete both |

**Filters on `GET /transactions`** (the `TransactionFilters` model, also used by saved
searches): `account_id`, `category_id` (own category **or** a split line), `payee_id`,
`tag_id`, `status`, `type`, `date_from`, `date_to`, `amount_min`, `amount_max`, `q` (text
over description, note and payee), `has_split`. With `account_id`, rows carry
`running_balance`.

```json
{
  "account_id": "…", "date": "2026-03-12", "amount": -5678,
  "type": "EXPENSE", "status": "CLEARED",
  "payee_name": "E.Leclerc",
  "splits": [
    { "category_id": "…", "amount": -4000 },
    { "category_id": "…", "amount": -1678 }
  ],
  "tag_ids": ["…"]
}
```

## 7. Import

Rules: [import.md](import.md). Nothing is written until commit.

| Method | Path | Purpose |
|---|---|---|
| POST | `/imports/inspect` | multipart `file` → format, delimiter, headers, sample rows, `suggested_mapping` (null if unrecognised; none for OFX) |
| POST | `/imports` | multipart `file`, `account_id`, optional `mapping` (JSON) → a draft preview |
| GET | `/imports` | committed batches: `batch_id`, `account_id`, `count`, `date_from`, `date_to`, `imported_at` |
| GET | `/imports/{batch_id}` | re-fetch a live draft (404 once expired) |
| POST | `/imports/{batch_id}/commit` | per-row decisions → `{batch_id, committed: {new, skipped, reconciled}}` |
| DELETE | `/imports/{batch_id}` | **undo** a committed import |

The preview classifies every row:

```json
{
  "batch_id": "…", "account_id": "…", "format": "CSV", "expires_at": "…",
  "counts": { "new": 12, "duplicate": 30, "review": 2 },
  "rows": [
    { "row_id": "r1", "date": "2026-03-12", "amount": -1234,
      "raw_description": "CB LECLERC 4412 LYON 12/03",
      "classification": "NEW", "reason": null,
      "matched_transaction_id": null,
      "suggested_payee": { "id": "…", "name": "E.Leclerc" },
      "suggested_category_id": "…", "category_source": "PAYEE" }
  ]
}
```

`classification` is `NEW` / `DUPLICATE` / `NEEDS_REVIEW`; `reason` is `EXTERNAL_ID`,
`FINGERPRINT`, `FUZZY` or `REPEATED_IN_FILE`; `category_source` is `RULE` or `PAYEE`.

The commit sends a decision per row; omitted rows follow their classification (`NEW` and
`NEEDS_REVIEW` import, `DUPLICATE` skips; a rule-excluded row skips):

```json
{ "rows": [
  { "row_id": "r1", "action": "import", "category_id": "…", "payee_name": "E.Leclerc" },
  { "row_id": "r2", "action": "skip" },
  { "row_id": "r7", "action": "reconcile", "target_transaction_id": "…" }
] }
```

`reconcile` enriches the matched existing row instead of inserting a twin; it is refused if
the target is on another account, disagrees on amount, or is already reconciled.

## 8. Schedules and rules

Rules: [automation.md](automation.md).

| Method | Path | Purpose |
|---|---|---|
| GET / POST | `/schedules` | list (`?is_active=`) / create |
| GET | `/schedules/upcoming` | `?until=` (≤ 730 days) → computed occurrences + projected impact |
| GET | `/schedules/suggestions` | `?lookback_months=` → detected recurrences as pre-filled create bodies |
| POST / DELETE | `/schedules/suggestions/{signature}/dismiss` | stop suggesting one / undo |
| GET / PATCH / DELETE | `/schedules/{id}` | one / edit (pause with `is_active`) / delete (posted transactions stay) |
| POST | `/schedules/{id}/post` | `{date?}` → post one occurrence (409 if already posted) |
| POST | `/schedules/{id}/skips` | `{date}` → skip one occurrence |
| DELETE | `/schedules/{id}/skips/{date}` | restore it |
| GET / POST | `/rules` | list in evaluation order, with `match_count` / create |
| POST | `/rules/preview` | `{conditions}` → `{match_count, sample}` (5 newest) |
| POST | `/rules/apply` | retroactive run: filters, `only_uncategorised`, `dry_run` |
| PATCH / DELETE | `/rules/{id}` | edit / delete |

## 9. Reports

Rules: [reports.md](reports.md).

| Method | Path | Purpose |
|---|---|---|
| GET | `/reports/net-worth` | `?from=&to=&interval=month\|day` → trend (assets, liabilities, receivables, net worth) |
| GET | `/reports/net-worth/compare` | `?date_a=&date_b=` → per-account balances and deltas |
| GET | `/reports/cash-flow` | `?from=&to=&interval=month` → income, expense, net per month |
| GET | `/reports/forecast` | `?until=` → daily projection, `low_point`, `first_negative_date`, `safe_to_spend` |
| GET | `/reports/subscriptions` | expense schedules with `monthly_cost` and price changes |
| GET | `/reports/insights` | ranked observations (≤ 8) |
| POST | `/reports/insights/{insight_id}/dismiss` | hide it, and dismiss its notification |
| GET | `/reports/trends` | `?group_by=category\|payee&from=&to=` → per group per month, `mom_pct`, `yoy_pct` |
| GET | `/reports/budget-performance` | `?months=12` → per envelope over/under history |
| GET | `/reports/debt-payoff` | `?strategy=snowball\|avalanche&extra=` → per-loan plan + `comparison` |

## 10. Notifications, search and data

| Method | Path | Purpose |
|---|---|---|
| GET | `/notifications` | `?unread=` → `{unread_count, notifications}`, newest first; refreshes first |
| POST | `/notifications/{id}/read` | mark one read |
| POST | `/notifications/read-all` | mark all read |
| POST | `/notifications/{id}/dismiss` | dismiss for good |
| GET / PUT | `/notifications/preferences` | `{disabled_kinds, bill_due_days}` |
| GET / POST | `/saved-searches` | list / create `{name, filters}` (filters validated as `TransactionFilters`; unknown keys 400) |
| PATCH / DELETE | `/saved-searches/{id}` | rename, edit, reorder / delete |
| GET | `/search` | `?q=&limit=5` → ⌘K results: categories, accounts, payees (prefix matches first), transactions |
| GET | `/export` | `?format=json\|csv` → every user-owned table (JSON document, or a zip of CSVs with a README); never `password_hash` |
| GET | `/system/backup` | *(admin)* the latest recorded backup run, or all-null |

**Export** is table-driven from the SQLModel metadata (`repositories/export.py`): every
table with a `user_id`, plus split lines and tag links through their transaction, so a new
table is exported the day it lands. Columns mirror storage (money stays integer centimes);
the JSON carries `format_version: "2"`. Import drafts and notifications (transient or
derived) are not exported, and neither are attachment bytes: `pg_dump` backs those up.
