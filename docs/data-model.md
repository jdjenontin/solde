# Data model

The entities, how they relate, and the invariants that keep the numbers honest. Column-level
detail is in [schema.dbml](schema.dbml); the SQLModel classes in `backend/app/models/` are
what actually create the tables.

**Keeping it honest:** a database change touches the model, a hand-reviewed migration, and
`schema.dbml`, in the same commit.

## 1. Conventions

- **UUID primary keys** everywhere: no enumeration, easy export and merge.
- **Money is integer centimes, never floating point.** `12,34 €` is `1234`. Amounts are
  signed `BIGINT`: **positive is inflow** to the account, negative is outflow.
- **Derived, not stored.** Account balances, envelope activity and available,
  Ready-to-Assign, goal progress, loan schedules and forecasts are computed from the ledger
  and the allocations. The only stored balance anchors are an account's `opening_balance`
  and its user-recorded valuations.
- **Dates and timestamps.** `date` for accounting dates (a transaction's date decides its
  budget month); `timestamptz` for `created_at` / `updated_at`.
- **Deletes.** Accounts (`is_active`) and categories (`is_archived`) are archived because
  they hold history. Transactions hard-delete (with confirmation), cascading to their split
  lines, tag links and attachments.
- **Ownership.** Every top-level row carries `user_id`: the isolation boundary, and the
  seam a future household model would use.
- **Currency** (`EUR`) sits on accounts and `base_currency` on users although the app is
  single-currency: two cheap columns that spare a migration later.

## 2. Entity–relationship diagram

Every table except the join and blob tables also has a `user_id` foreign key to `users`;
those edges are left out to keep the diagram readable.

```mermaid
erDiagram
    ACCOUNTS ||--o{ TRANSACTIONS : contains
    ACCOUNTS ||--o{ ACCOUNT_VALUATIONS : "valued by"
    ACCOUNTS ||--o| LOAN_DETAILS : "loan terms"
    ACCOUNTS ||--o{ RECONCILIATIONS : "closed by"
    ACCOUNTS ||--o{ SCHEDULED_TRANSACTIONS : "target of"
    ACCOUNTS ||--o{ IMPORT_DRAFTS : "import into"

    CATEGORIES ||--o{ CATEGORIES : "parent of"
    CATEGORIES ||--o{ CATEGORY_ALLOCATIONS : "assigned monthly"
    CATEGORIES ||--o| SAVINGS_GOALS : "target for"
    CATEGORIES ||--o{ TRANSACTIONS : categorises
    CATEGORIES ||--o{ TRANSACTION_SPLITS : categorises
    CATEGORIES ||--o{ PAYEES : "default for"
    CATEGORIES ||--o{ SCHEDULED_TRANSACTIONS : categorises

    PAYEES ||--o{ TRANSACTIONS : "paid to/from"
    PAYEES ||--o{ PAYEE_ALIASES : "known as"
    PAYEES ||--o{ SCHEDULED_TRANSACTIONS : payee

    TRANSACTIONS ||--o{ TRANSACTION_SPLITS : "split into"
    TRANSACTIONS ||--o{ TRANSACTION_TAGS : tagged
    TAGS ||--o{ TRANSACTION_TAGS : applied
    TRANSACTIONS ||--o{ ATTACHMENTS : receipts
    ATTACHMENT_BLOBS ||--o{ ATTACHMENTS : "bytes of"

    SCHEDULED_TRANSACTIONS ||--o{ TRANSACTIONS : "posted as"
    SCHEDULED_TRANSACTIONS ||--o{ SCHEDULED_OCCURRENCE_SKIPS : skips
    RECONCILIATIONS ||--o{ TRANSACTIONS : locks
```

User-scoped tables with no other relationship: `rules`, `recurring_suggestion_dismissals`,
`notifications`, `saved_searches`, `backup_runs` (instance-wide, no `user_id`).

*Transfers are not a table: they are two `transactions` rows sharing a
`transfer_group_id` (§4.5). An import batch is not a table either: it is the
`import_batch_id` stamp on each row it created.*

## 3. Entities

### 3.1 Core ledger

**users.** Identity and preferences: `email` (unique), `password_hash`, `display_name`,
`role` (`ADMIN` / `MEMBER`), `is_active` (deactivate without deleting),
`base_currency` / `locale` (`EUR` / `fr-FR`), and `notification_preferences` (jsonb:
disabled kinds, bill-due lead days).

**accounts.** Where money is. `type` (`CASH`, `CHECKING`, `SAVINGS`, `CREDIT_CARD`, `LOAN`,
`INVESTMENT`, `RECEIVABLE` for money someone owes the user, `OTHER`), `opening_balance` +
`opening_date`, `is_liability` (credit cards and loans carry an owed, negative balance),
**`on_budget`** (assignable to envelopes, or net-worth only), `is_active`, `currency`, and
the optional `account_number` and `description`.

**categories.** One entity doing three jobs: analytics bucket, **monthly envelope**, and,
with a `savings_goals` row, a **savings goal**. `parent_id` (two levels: group → category),
`type` (`INCOME` / `EXPENSE`, fixed at creation), `rollover_enabled`,
`exclude_from_budget`, `system_kind` (`ADJUSTMENT` for the one category Solde manages),
`icon`, `color`, `sort_order`, `is_archived`.

**category_allocations.** An envelope's assigned amount for one month: unique
`(category_id, month)`, `assigned_amount` in centimes. **The only stored budget number.**

**savings_goals.** A goal *is* a category with a target: 1:1 with `categories`,
`target_amount`, optional `target_date`, `status` (`ACTIVE` / `COMPLETED` / `ARCHIVED`).
The name is the category's.

**payees.** `name` (unique per user) and a learned `default_category_id`. Created inline
(get-or-create on save) and on import commit, never as a separate step.

**transactions.** One row per account movement.
- Core: `account_id`, `date`, `amount`, `type` (`INCOME` / `EXPENSE` / `TRANSFER`),
  `status` (`PENDING` / `CLEARED` / `RECONCILED`).
- Classification: `category_id` (NULL when split or a transfer) and `is_split`.
- Links: `transfer_group_id` (the two legs of a transfer), `payee_id`, `scheduled_id`
  (the schedule that posted it), `reconciliation_id` (the statement close that locked it),
  `import_batch_id` (the import that created it).
- Text: `description`, `note`, `original_description` (the bank's raw label).
- Dedup: `external_id` (OFX FITID) and `fingerprint` (computed for **every** income and
  expense row, manual ones included).

**transaction_splits.** Present only when `is_split`: `category_id` + `amount` per line;
the lines sum to the parent amount.

**tags, transaction_tags.** Per-user labels and the many-to-many join.

### 3.2 Balance sheet

**reconciliations.** A statement close: `account_id`, `statement_date`,
`statement_balance`. Created only when the ticked rows balance the statement exactly, so
the row is a proof, not a draft. Unique per `(account_id, statement_date)`.

**account_valuations.** A user-recorded fact about an off-budget account (market value, or
outstanding capital as a negative): unique `(account_id, date)`, `value`, `note`.

**loan_details.** 1:1 terms of a `LOAN` account: `lender`, `interest_rate`
(`numeric(6,3)`), `term_months`, `monthly_payment`, `start_date`, and
`original_principal` (NULL means the opening balance). The schedule is derived.

### 3.3 Automation

**scheduled_transactions.** A recurring template: account, amount, type, category, payee,
description, an RFC 5545 `rrule` + `dtstart`, the cached `next_due_date` (NULL means
exhausted), `auto_post`, `is_active`.

**scheduled_occurrence_skips.** One occurrence of a schedule set aside: `(scheduled_id,
date)`.

**rules.** Condition → action auto-categorisation: `priority`, `is_active`, `conditions`
and `actions` (jsonb, shape enforced by the API models).

**payee_aliases.** A normalised bank-string `pattern` (with `match_type` `CONTAINS` /
`EXACT`) mapped to a payee, and its `source` (`MANUAL`, `MERGE`, `IMPORT`).

**recurring_suggestion_dismissals.** The one thing recurring detection cannot derive: which
suggestions the user rejected, keyed on the group's `signature`.

### 3.4 Attention and housekeeping

**notifications.** A persisted, dismissable copy of a signal: `kind`, `subject_key`,
`period`, `payload` (figures only), `read_at`, `dismissed_at`. Unique on
`(user_id, kind, subject_key, period)`.

**attachments, attachment_blobs.** A receipt on a transaction (`filename`, `content_type`,
`size_bytes`) and its bytes, content-addressed by `sha256` so the same file attached twice
is stored once.

**saved_searches.** A named `/transactions` filter set (`filters` jsonb), unique name per
user.

**import_drafts.** The uncommitted preview of an import (classified rows as jsonb), kept
for 45 minutes. Never ledger data; deleted by the commit.

**backup_runs.** One row per completed backup (`filename`, `size_bytes`, `finished_at`),
written by `just backup` and the compose sidecar so the settings page can show the last one.

## 4. Key modelling decisions

### 4.1 Money as centimes, balances derived
Floating-point money drifts (`0.1 + 0.2 ≠ 0.3`), so every amount is an integer of minor
units, and no code path mutates a balance. Balances recompute from the ledger, which is what
makes reconciliation and one-shot import undo exact.

### 4.2 One classification axis: category = envelope (+ tags)
Separate "category" (analytics) and "envelope" (budget) axes would have to be kept in sync
and filled twice. One hierarchical `categories` entity does both; `tags` recover the
occasional orthogonal slice.

### 4.3 A goal is a category with a target
Because a category is an envelope, a savings goal is a category you fund monthly, and its
accumulated available is the progress. There are no virtual accounts, and no drift between
an earmark and reality: in zero-based budgeting you can only assign money you have. The
accepted cost is that a goal isn't pinned to one physical account.

### 4.4 On-budget versus net worth
`accounts.on_budget` separates cash you assign to envelopes (checking, savings, cash,
credit card) from accounts tracked for net worth only (investments, loans, receivables).
Net worth sums every active account; Ready-to-Assign sums only on-budget ones.

### 4.5 Transfers are two linked rows
Two `TRANSFER` rows share a `transfer_group_id`, negative on the source, positive on the
destination, both without a category. Each account's balance stays a plain sum with no
special case, and the pair is created, edited and deleted together.

### 4.6 Splits: a category on the row, or split lines
A plain transaction stores `category_id`; a split one sets `is_split`, nulls
`category_id` and stores lines. Budget and report queries read **effective lines** (the
row's own category and amount, or else its split lines), so both shapes look the same.

### 4.7 Dedup lives on the transaction
`external_id` is the strong key (partial unique index); `fingerprint` handles the rest by
occurrence-count matching, so two genuine same-day, same-amount purchases are not merged.
Import history is derived by grouping `import_batch_id`; columns are auto-detected per
upload, so neither an import-batch nor an import-profile table exists. See
[import.md](import.md).

### 4.8 Payees, frictionless
A payee entity is worth having *because* bank strings don't match themselves
(`CB LECLERC 4412 LYON 12/03` against `…8821…15/04`). The friction of payees comes from
creating them by hand, which is designed out: get-or-create, creation on import, learned
default categories, and aliases learned from merges and import corrections.

### 4.9 A valuation is a fact, not a balance
A valuation records what the bank or broker said on a date. The balance is still derived:
from the latest valuation plus the ledger after it. Valuations are refused on on-budget
accounts, so the budget's inputs stay `opening_balance + Σ amount` ([ledger.md
§5](ledger.md#5-adjustments-and-valuations)).

### 4.10 Adjustments are a category, not a transaction type
A balance correction is an ordinary `INCOME` / `EXPENSE` row on the per-user `ADJUSTMENT`
system category, which is budget-excluded. That avoids a new transaction type touching
every `type` switch, and the budget's conservation proof already covers excluded categories.

## 5. Derived values

| Value | Definition |
|---|---|
| **Account balance** | `start + Σ amount` after the start date, where start is the latest valuation on or before the date, or else `opening_balance`. Cleared balance counts `CLEARED + RECONCILED` rows; reconciled balance counts `RECONCILED` only. |
| **Net worth** | `Σ balance` over **active** accounts (liabilities are negative). **Argent réel** is net worth minus the `RECEIVABLE` accounts. |
| **Envelope activity** (category, month) | Σ effective-line amounts for the category in that month, on on-budget accounts. |
| **Envelope available** (category, month) | `carry_in + assigned + activity`, where `carry_in = rollover_enabled ? max(0, available(previous month)) : 0`. |
| **Ready-to-Assign** | `Σ on-budget balances − Σ available` over expense envelopes: the residual of the conservation identity. |
| **Goal progress** | The goal category's available in the current month. |
| **Loan schedule, payoff date, interest left** | Derived from `loan_details` and the valuation-corrected balance. |

Nothing is cached or materialised: every figure is computed per request.

## 6. Invariants

1. Every amount is integer centimes; no floating-point money anywhere.
2. Balances are never written; they derive as in §5.
3. A split transaction's lines sum to its amount.
4. A transfer is exactly two rows sharing `transfer_group_id`, summing to zero; neither
   leg exists without the other.
5. `type = TRANSFER` ⇒ `category_id IS NULL`.
6. A manually entered expense carries a category unless it is split. Imported expenses may
   land uncategorised ("import now, categorise later"); until filed they sit outside every
   envelope's activity and lower Ready-to-Assign.
7. A category's type matches the transaction's, except on the `ADJUSTMENT` system category.
8. A `RECONCILED` row is immutable except for its status, and a row locked by a statement
   close stays `RECONCILED` until that close is undone.
9. `(account_id, external_id)` is unique where `external_id` is present.
10. A recurring occurrence posts at most once: unique `(scheduled_id, date)`.
11. Valuations exist only on off-budget accounts, and their sign follows `is_liability`.
12. Net worth counts all active accounts; Ready-to-Assign counts on-budget accounts only.
13. Every query is scoped by `user_id`.

## 7. Indexes worth knowing

- `transactions (account_id, date)`: registers and balance ranges.
- `transactions (user_id, date)`: dashboards and the keyset-paginated register.
- Partial unique `transactions (account_id, external_id) WHERE external_id IS NOT NULL`:
  OFX dedup.
- `transactions (fingerprint)`: dedup and manual↔import matching.
- Partial unique `transactions (scheduled_id, date) WHERE scheduled_id IS NOT NULL`:
  post-once.
- `transactions (transfer_group_id)`, `(category_id)`, `(payee_id)`,
  `(reconciliation_id)`: joins and filters.
- Unique `category_allocations (category_id, month)`, `savings_goals (category_id)`,
  `account_valuations (account_id, date)`, `reconciliations (account_id, statement_date)`.
- Unique `(user_id, name)` on `payees`, `tags` and `saved_searches`; partial unique
  `categories (user_id, system_kind)`.
- Unique `notifications (user_id, kind, subject_key, period)`.

## 8. Room to grow

- **Multi-currency:** `accounts.currency` and `users.base_currency` exist; activating it
  means an exchange-rate table and a base-currency amount, with no change to existing rows.
- **Households:** everything is `user_id`-scoped; sharing would resolve ownership through a
  `household_id`, and an audit log should be designed alongside it.
