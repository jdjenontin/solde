# The ledger

Transactions, transfers, splits, statuses and statement reconciliation, plus the two ways to
correct a balance (adjustments and valuations) and loans. Endpoint shapes are in
[api.md](api.md); this document holds the rules.

## 1. Transactions

An income or expense row on one account (`POST /transactions`). The server enforces:

- **Sign matches type.** `INCOME` is positive, `EXPENSE` negative, zero is refused.
- **Category type matches** the transaction's type (an expense can't sit in an income
  envelope), split lines included. The `ADJUSTMENT` system category is the one exemption.
- **A manual expense needs a category** unless it is split.
- **`type = TRANSFER` is refused here**: transfers go through `/transfers`, and a transfer
  leg can't be edited or deleted through `/transactions/{id}`.
- **Payees are inline.** `payee_name` resolves by get-or-create; `payee_id` is used as-is.
- **Rules fill blanks** on create: a matching rule supplies a category, payee or tags only
  where the user left the field empty, and never touches a split
  ([automation.md §3](automation.md#3-rules)).
- **Every income and expense row gets a `fingerprint`** on create, and again whenever its
  account, date, amount or description changes. That is what lets a later bank import
  recognise a hand-entered row ([import.md §6.4](import.md#64-matching-hand-entered-transactions-reconcile-on-import)).
- **`PATCH` is a partial update** (`exclude_unset`). `splits` and `tag_ids`, when present,
  replace the whole set; changing the amount of a split row requires sending `splits` in
  the same call.

Bulk operations are **all or nothing**, each row checked under the same rules as its own
`PATCH`: `PATCH /transactions` (status, category, add/remove tags) and
`POST /transactions/bulk-delete` (refuses transfer legs and reconciled rows).

**Filtering a category** (`GET /transactions?category_id=`) matches a row's own category
**or any of its split lines**, so the register agrees with the envelope's activity. The
row's `amount` stays the whole transaction; the client shows that category's share from
`splits` ("-80,00 € sur -132,00 €") and sums the shares in its totals.

**Running balance.** Listing with `account_id` adds `running_balance` to each row: the
account's balance just after that row, under the valuation rule (§5).

## 2. Status ladder

```mermaid
stateDiagram-v2
    [*] --> PENDING: manual entry (optional)
    [*] --> CLEARED: default, every import
    PENDING --> CLEARED
    CLEARED --> PENDING
    PENDING --> RECONCILED
    CLEARED --> RECONCILED: by hand, import match, or statement close
    RECONCILED --> CLEARED: by hand (if not locked) or undo of the close
    note right of RECONCILED
        Immutable except for status.
        Locked by a close (reconciliation_id set):
        status changes refused until the close is undone.
    end note
```

- **Cleared balance** counts `CLEARED + RECONCILED`; **reconciled balance** counts
  `RECONCILED` only.
- A `RECONCILED` row refuses `PATCH` and `DELETE` (`422`). A status-only `PATCH` is the one
  edit it accepts, and the check runs against the stored row, so `{"status": "CLEARED",
  "amount": …}` on a reconciled row is refused whole.
- A row locked by a statement close (`reconciliation_id` set) can't leave `RECONCILED`,
  individually or in bulk, until that close is undone. Rows reconciled by hand stay free.

## 3. Transfers and splits

**A transfer is two rows** sharing `transfer_group_id`: `-amount` on the source and
`+amount` on the destination, both `TRANSFER`, neither with a category. The API takes one
call and hides the pairing:

- `POST /transfers` takes a positive `amount`; source and destination must differ (`422`).
- `PATCH /transfers/{group}` rewrites **both legs in one commit**: amount, date, note and
  either account (still different, still the user's). The pair keeps its group id, leg
  ids, statuses, tags and attachments; recreating it would lose them.
- `DELETE /transfers/{group}` removes both legs together.
- Both the edit and the delete are refused while either leg is `RECONCILED`
  (`TransferRead.locked`). A leg's status still changes through `/transactions/{id}`.
- Transfers are neither income nor expense: they move no envelope and are excluded from
  cash flow. Imports don't detect them; convert a matching pair by hand.

**A split** sets `is_split`, nulls `category_id`, and stores lines whose amounts **sum to
the parent** (`422 SPLIT_SUM_MISMATCH` otherwise). Budget and report queries read effective
lines, so a split row and a plain row look the same to them.

## 4. Statement reconciliation

The monthly close: make an account's reconciled balance match a bank statement and lock
the rows that make it so.

```mermaid
flowchart TD
    A["Statement date D + ending balance B"] --> P["GET /accounts/{id}/reconcile<br/>reconciled_balance = start + Σ RECONCILED rows dated ≤ D<br/>candidates = non-reconciled rows dated ≤ D<br/>(cleared ones pre-ticked)"]
    P --> T["User ticks rows<br/>difference = B − reconciled_balance − Σ ticked"]
    T --> Z{difference = 0?}
    Z -- no --> ADJ["Create an adjustment for the difference<br/>(POST /accounts/{id}/adjustments, dated D)"]
    ADJ --> T
    Z -- yes --> C["POST /accounts/{id}/reconciliations<br/>server re-checks the arithmetic"]
    C --> L["reconciliations row + every ticked row →<br/>RECONCILED with reconciliation_id"]
    L --> U["Undo (latest close only):<br/>rows → CLEARED, row deleted"]
```

Rules worth knowing:

- **The difference comes from reconciled rows, not from "everything before the date".**
  A late-arriving bank row dated inside an already-closed period (BoursoBank does this)
  shows up as a candidate at the *next* close instead of silently breaking a past one.
- **The row is a proof.** A close is refused (`422 RECONCILIATION_MISMATCH`, with the
  difference) unless the ticked rows balance the statement exactly. There is no draft:
  the client holds the ticks and the server re-verifies on submit.
- **Reconciliation never moves money.** Only statuses change; the balance before and
  after is identical. If it won't balance, the fix is a visible adjustment.
- `statement_date` must be later than the account's latest close. Ticked ids must belong
  to the account, be unreconciled, and be dated on or before the statement.
- **Undo is latest-only** (`409` otherwise): reopening an older close while a newer one
  exists would make the newer one's arithmetic wrong.
- Rows reconciled by hand or at import have `reconciliation_id = NULL`; they count in
  `reconciled_balance` but aren't part of any close.

## 5. Adjustments and valuations

Two different tools, one rule: **the ledger should have seen it → adjustment; the ledger
can't see it → valuation.**

**Adjustments** (`POST /accounts/{id}/adjustments` with `date`, `amount`, `note`). One
ordinary transaction, `INCOME` if positive, `EXPENSE` if negative, `CLEARED`, described
"Ajustement de solde", on the per-user **`ADJUSTMENT` system category**:

- created lazily on first use, partial-unique per user;
- `exclude_from_budget = true`, permanently, so an adjustment on an on-budget account moves
  Ready-to-Assign, not an envelope, and the conservation identity holds unchanged;
- exempt from the category-type check (it carries both signs);
- can't be archived, re-parented, merged or un-excluded (rename, icon and colour are fine).

**Valuations** (`/accounts/{id}/valuations`). A user-recorded fact about an **off-budget**
account: a portfolio's market value, or a loan's outstanding capital stored as a negative.

- Refused on `on_budget` accounts (`422`), so every balance the budget sums stays
  `opening_balance + Σ amount`.
- The sign must follow `is_liability` (`422` otherwise). One per account per date (upsert).
- Never dated after today (`422`): a valuation is a fact. A future-dated row already stored
  is still listed, so it can be deleted, but no balance starts from it before its date.
- **The balance rule**, applied everywhere a balance is read (account cards, the register's
  running balance, reconciliation, loans, the net-worth replay):

  ```
  balance(t) = V.value + Σ amount where V.date < date ≤ t    if a valuation V with V.date ≤ min(t, today) exists (latest)
             = opening_balance + Σ amount where date ≤ t      otherwise
  ```

  Cleared and reconciled balances follow the same rule over their subsets. Deleting a
  valuation falls back to the previous one, or to the opening balance. The rule lives in
  one place, `services/accounts._balances`.

**Account flows** (`GET /accounts/{id}/flows?from=&to=`) split an account's change over a
period into income, expense, transfers in and out, `net_contributions`, and `gain`: the
balance change no flow explains, which on a valued investment account is its performance.

## 6. Loans

`loan_details` holds the terms of a `LOAN` account (`PUT /accounts/{id}/loan`; `422` on any
other type): rate, monthly payment, start date, optional term, lender and
`original_principal` (NULL means the opening balance). **Everything else is derived**:

- **Amortisation** (`core/loans.py`, pure, no database): monthly rate `r = rate / 12 /
  100` as `Decimal`, `interest = round(balance × r)` to the centime,
  `principal = payment − interest`, until the balance reaches zero (the last payment is
  truncated). Every returned figure is `int` centimes.
- **The schedule starts from the valuation-corrected balance** at the next payment date on
  or after today, so recording the bank's outstanding capital is how interest drift gets
  absorbed.
- `PUT` validates the projection before saving: terms whose payment never covers the first
  month's interest are refused with nothing written.
- **Payments stay transfers** (checking → loan, the full échéance). Until the next
  valuation, the loan balance overstates principal repaid by the interest portion. That is
  accepted; auto-splitting every payment into principal and interest is not built.
- **Debt payoff** (`GET /reports/debt-payoff`) compares snowball and avalanche across every
  loan with terms ([reports.md §7](reports.md#7-debt-payoff)).

## 7. Attachments

Receipts on a transaction (`/transactions/{id}/attachments`): JPEG, PNG, WebP or PDF,
**sniffed from the bytes** (the client's content type is ignored), at most 10 MiB, else
`422`. The bytes live in Postgres in `attachment_blobs`, content-addressed by SHA-256, so
the same file attached twice is stored once and `pg_dump` backs it up. Deleting a
transaction cascades its attachments; a blob no row references any more is deleted in the
same unit of work. Downloads are served inline with the original filename.

## 8. Payees and tags

- **Payees** are unique by name per user, created inline or on import. There is no
  delete: payees are referenced by history. **Merge** (`POST /payees/{id}/merge`) is the
  one removal path: one `UPDATE` repoints every transaction onto the survivor, the sources
  are deleted, each merged-away name becomes an alias of the survivor, and their aliases are
  repointed, all in one transaction. The survivor keeps its own default category.
- **A payee's default category is learned** at import commit: when a batch files every row
  of a payee under one category, that category becomes its default
  ([import.md §8](import.md#8-stage-6--categorise)).
- **Tags** are unique by name per user; deleting one cascades its links.
- **Categories** can be merged too (`POST /categories/{id}/merge`): transactions, split
  lines, schedules, payee defaults, rule actions and allocations (summed per month) move to
  the target. Refused across types or budget exclusion, for system categories, and for
  sources with children or a goal.
