# The envelope budget

The exact budget maths (assigned, activity, available, rollover, Ready-to-Assign) so every
client and query agrees. Everything derives from one conservation identity; get that right
and the hard cases (overspend, rollover) take care of themselves.

Code: `backend/app/services/budgets.py` and `repositories/budgets.py`. Tests:
`tests/unit/test_budgets_service.py`, `tests/integration/test_budgets.py`,
`tests/integration/test_categories_exclude_from_budget.py`.

## 1. The identity everything rests on

At any time boundary, every euro of on-budget money is either sitting in an envelope or not yet assigned:

```
Ready-to-Assign  +  Σ available(c)  =  Σ balance(a for on_budget accounts)
```

This is the **conservation invariant**. Ready-to-Assign is defined *as the residual of this identity*, so the budget can never create or lose money; it can only move between "assigned" and "unassigned". Every rule below is built so this holds automatically.

```mermaid
flowchart LR
    BAL["Σ on-budget balances<br/>(opening + Σ amount)"] --> RTA["Ready-to-Assign<br/>= balances − Σ available"]
    ALLOC[("category_allocations<br/>assigned")] --> AV
    LEDGER[("transactions + split lines<br/>on on-budget accounts")] --> ACT["activity(c, m)"]
    ACT --> AV["available(c, m)<br/>= carry_in + assigned + activity"]
    PREV["available(c, m−1)"] -->|"rollover on: max(0, ·)<br/>rollover off: 0"| AV
    AV -->|"Σ over expense envelopes"| RTA
    INCOME["income rows"] -.raise balances only.-> BAL
    EXCL["excluded categories,<br/>adjustments"] -.raise or lower balances only.-> BAL
```

## 2. Stored vs derived

- **Stored (the only budget input):** `category_allocations.assigned_amount` — one signed integer (centimes) per **expense** category per month.
- **Everything else is derived:** activity, available, rollover carry, group rollups (§3.5), month totals, Ready-to-Assign. None are stored as source of truth (a cache is fine, but must be rebuildable).

Income categories have **no envelope math** — they're report labels for where money came from. Income raises an account balance, which raises Ready-to-Assign through the identity, with no special handling.

---

## 3. Definitions

Let `c` be an **expense** category and `m` a month (keyed by its first day, e.g. `2026-03`).

### 3.1 Assigned
```
assigned(c, m) = category_allocations.assigned_amount   (or 0 if no row exists)
```
May be negative — that's the user pulling money back out of an envelope.

### 3.2 Activity
The net of what actually happened in that envelope that month:
```
activity(c, m) = Σ amount(L)  over every EFFECTIVE LINE L where
                   L.category_id = c
                   AND L's transaction date is within month m
                   AND L's transaction account is on_budget
```
- **Effective line:** for a non-split transaction, the pair `(category_id, amount)`; for a split, each split row `(category_id, amount)`. This unifies both shapes.
- Amounts are signed, so spending makes activity **negative** and a refund to the category makes it **less negative** (or positive).
- **Transfers are excluded** (no category). **Off-budget accounts are excluded** (outside the envelope system). **Income-category lines are excluded** (they feed Ready-to-Assign, §5). **`exclude_from_budget` categories are excluded**, including the `ADJUSTMENT` system category; see §7.

### 3.3 Available (rollover-aware running balance)
```
available(c, m) = carry_in(c, m) + assigned(c, m) + activity(c, m)

carry_in(c, m) = rollover_enabled(c) ? max(0, available(c, m-1)) : 0
```
Base case: before a category's first budgeted month, `available = 0`.

Two rules are baked into `carry_in`, and they're the whole subtlety of the model:

1. **Positive leftovers carry only if rollover is on.** Rollover-off releases them (they return to the pool via the identity).
2. **Negative available (overspend) never carries** — for *either* setting. `max(0, …)` drops it, so the overspend is absorbed by Ready-to-Assign at month close. (This is the "cash overspending reduces next month's ready-to-assign" behaviour; it's the safe default and keeps conservation trivial.)

> **Variant, if you ever want it:** to make overspends *stick to the category* until repaid, change `carry_in` to raw `available(c, m-1)` for rollover-on categories. Solde uses the `max(0, …)` form.

**How it's evaluated (and why it isn't a per-month loop).** A rollover-off category needs only its own month's two figures. A rollover-on category needs the full recurrence — but a month with *neither* an allocation nor any activity leaves `available` unchanged (the `max(0, …)` clip is idempotent once applied). So `_available` folds forward only the months that actually carry data, plus the requested month itself to apply the final clip. That gives the same answer as walking every calendar month since the beginning, at a cost proportional to real activity rather than to elapsed time. `tests/unit/test_budgets_service.py::test_gap_months_are_skipped_without_changing_the_result` pins that equivalence.

### 3.4 Overspent flag
```
overspent(c, m)  ⇔  available(c, m) < 0
```

### 3.5 Group rollups (derived, display-only)

Categories nest two levels deep (group → leaf), and a group is itself a normal envelope that may hold its own allocation. So `GET /budget/{month}` returns, next to each row's *own* figures, its **subtree** figures:

```
rollup_x(g, m) = x(g, m) + Σ x(c, m)   for every direct child c of g
                 (x ∈ {assigned, activity, available}; for a leaf, rollup_x = x)
```

This is what makes a group's budget follow its children — assign €50 to *Courses* and *Alimentation*'s row moves by €50 in the same response, with nothing written to the group.

**Nothing about a rollup is stored, and no envelope math ever reads one.** Writing the children's sum onto the parent's `assigned_amount` would put the same euros in two envelopes: both rows count in `Σ available`, and §1 would double-count. For the same reason the month totals (`total_assigned`, `total_activity`, `total_available`) sum the **own** figures across every category, and `total_available` is exactly the `Σ available(c)` that Ready-to-Assign is the residual of. Summing the rollups instead would count every child twice.

Implemented in `build_category_rows` (`services/budgets.py`), unit-tested in `tests/unit/test_budgets_service.py::TestGroupRollups` and end-to-end in `tests/integration/test_budgets.py::TestGroupRollupsAndTotals`.

---

## 4. What "available now" means

For the live view, evaluate `available(c, current_month)` — the recurrence already folds in all prior months. For a historical month `m`, evaluate the recurrence up to `m`. Same formula, different endpoint.

**"Current month" is local, not UTC.** `current_month()` reads the clock in `settings.timezone` (`TIMEZONE`, default `Europe/Paris`), because the client picks its month from local time (`lib/date.ts` `currentMonth()`). The only server-side consumer is **goal progress** (`services/goals.py`, evaluated at the current month), and under a UTC reading it desynced from the budget page for the first hours of every month east of Greenwich: at `2026-08-01 00:30 Paris` the budget page assigned into August while the goal still measured July, so funding a goal appeared to do nothing. Pinned by `tests/unit/test_budgets_service.py::TestMonthOf`. Set `TIMEZONE` to the instance's real timezone; leaving it wrong reintroduces the skew.

---

## 5. Ready-to-Assign

By the §1 identity, evaluated at the same time boundary:

```
Ready-to-Assign(m) = Σ balance(a) for on_budget accounts, through end of m
                     − Σ available(c, m) over all expense categories
```

Because income transactions aren't in any `available(c)`, an incoming €1000 raises the on-budget balance by 100000 and therefore raises Ready-to-Assign by 100000 — automatically. A negative Ready-to-Assign is a valid, meaningful state: *you've assigned more than you have.*

---

## 6. Worked example

One on-budget checking account (opening 0). Two categories: **Groceries** (rollover ON), **Dining** (rollover OFF). Amounts in centimes.

### March 2026
| event | effect |
|-------|--------|
| Income +300000 | balance 300000 |
| Assign Groceries 40000, Dining 20000 | assigned recorded |
| Spend Groceries −45000 (overspend), Dining −15000 | balance 240000 |

```
available(Groceries, Mar) = 0 + 40000 + (−45000) = −5000   (overspent, rollover ON)
available(Dining,    Mar) = 0 + 20000 + (−15000) =  5000   (leftover,  rollover OFF)
Σ available = 0
Ready-to-Assign(Mar) = 240000 − 0 = 240000
Check: RTA + Σavail = 240000 + 0 = 240000 = balance ✓
```

### April 2026
```
carry_in(Groceries, Apr) = max(0, −5000) = 0     ← overspend does NOT carry (absorbed by RTA)
carry_in(Dining,    Apr) = 0                       ← rollover off; +5000 leftover released to RTA
```
| event | effect |
|-------|--------|
| Income +300000 | balance 540000 |
| Assign Groceries 40000, Dining 20000 | |
| Spend Groceries −38000, Dining −20000 | balance 482000 |

```
available(Groceries, Apr) = 0 + 40000 + (−38000) = 2000
available(Dining,    Apr) = 0 + 20000 + (−20000) =    0
Σ available = 2000
Ready-to-Assign(Apr) = 482000 − 2000 = 480000
Check: 480000 + 2000 = 482000 = balance ✓
```
Both mechanisms are visible: March's Groceries overspend (rollover-on, negative) was **absorbed into RTA**, and March's Dining leftover (rollover-off, positive) was **released into RTA** — both landing in April's assignable pool, with money conserved at every step.

---

## 7. Edge cases & decisions

- **Months with no allocation row:** `assigned = 0`; activity still counts. A category can go negative purely from spending with nothing assigned.
- **Moving money between envelopes:** implemented as two allocation edits (−x from one, +x to the other) in one atomic call (`POST /budget/{month}/move`). Net effect on Ready-to-Assign is zero. Moving *from* Ready-to-Assign is just raising the target's assigned amount (`PUT …/categories/{id}`). Neither touches an account.
- **Negative assigned:** allowed (pull money back to RTA). `available` handles it with no special case.
- **Changing `rollover_enabled` applies retroactively.** Nothing about the flag is stored per month: `available` is recomputed from scratch on every read using the category's *current* flag, so turning rollover on also changes what past months would have carried. Forward-only semantics would mean versioning the flag per month (or snapshotting `available`), which Solde doesn't do. The visible effect is that the current month's `available` jumps when you flip the switch, which is usually what a user expects. The envelope history (§10) and budget-performance report inherit this.
- **Archiving a category with residual available:** the residual *is* released to Ready-to-Assign, but implicitly rather than by an explicit release step. `GET /budget/{month}` lists only non-archived expense categories, so an archived envelope drops out of `Σ available` while its past spending stays in the account balances — and since RTA is the residual of the identity, the leftover lands back in the assignable pool. A residual **overspend** is released the same way, lowering RTA. The one part not built: nothing **surfaces** this to the user, so archiving a category mid-month with unspent money is silent.
- **Excluded categories:** a category with `exclude_from_budget` is dropped from `GET /budget/{month}` entirely — no assigned, no activity, no available, and `PUT .../categories/{id}` rejects it with `422`. Its spending still moved the on-budget balances, so because RTA is *the residual* of §1's identity, that spending flows straight through Ready-to-Assign — mechanically identical to how an archived category's residual is released, and to how income is handled. This is the point: reimbursements and internal movements stop distorting envelopes without anyone having to net them out by hand. Two guards keep it unambiguous — a group with children can't be excluded (its children would otherwise render parented to a row that isn't there), and neither can a category behind a savings goal (goal progress *is* its accumulated available, which RTA would have already taken back). Clearing the flag restores the envelope, including its past activity, on the next read. The `ADJUSTMENT` system category is excluded permanently, which is why a balance adjustment on an on-budget account lands in Ready-to-Assign with no new case to prove.
- **Off-budget accounts (investments, loans, receivables):** excluded from activity and from the Ready-to-Assign pool entirely; they only affect net worth. Valuations exist only on these accounts, so they never reach the identity.
- **Uncategorised imports:** an imported expense left without a category is in the on-budget balance but in no envelope, so it lowers Ready-to-Assign until it is filed.
- **Credit cards, simplified:** a credit card is just another on-budget account. Spending on it draws the envelope down and makes the card balance more negative; paying it off is a transfer (checking → card), budget-neutral. The YNAB-style "credit-card payment envelope" (auto-reserving cash to pay the card) is **deliberately not built**: French cards are mostly deferred-debit on the checking account. The budget therefore doesn't set money aside for the card by itself.
- **Future-month budgeting:** each month's RTA is computed independently via the identity, so assigning in a future month simply lowers that month's RTA. Deep cross-month "assign ahead" semantics can be refined later.

---

## 8. Performance — no cache, by choice

The planned per-category-month cache was **not built**. `GET /budget/{month}` recomputes everything on each request:

1. `allocations_up_to` — every allocation row for the user's expense categories on or before the month, in one query.
2. `activity_up_to` — non-split transaction lines **and** split lines joined to on-budget accounts, in two queries, bucketed into months in Python (`date.replace(day=1)`) rather than with `date_trunc`, to keep the SQL portable.
3. `_available` folds those forward per category (§3.3), and RTA falls out of the identity using `AccountRepository.transaction_sums` over the on-budget accounts.

That's a constant handful of queries per month view — fine at this app's scale, and it means there is no cache that can go stale. If it ever does get slow, the note above still applies: cache `available(c, m)`, invalidate that category from `m` forward, and everything stays rebuildable from `category_allocations` + the ledger, so a corrupt cache would be a speed problem, never a correctness one.

The one place worth watching: `activity_up_to` scans the user's whole history each time (no lower date bound), which is what makes the rollover fold correct. That's the query to bound first if a large ledger ever drags.

---

## 9. Acceptance tests — all covered

In `tests/integration/test_budgets.py` (plus the pure-math cases in `tests/unit/test_budgets_service.py`, including the §6 worked example):

- [x] **Conservation:** at every month boundary, `RTA + Σ available = Σ on_budget balances`, to the centime.
- [x] Assigning €1000 with nothing spent → that category's `available` rises by 100000 and RTA falls by 100000; total unchanged.
- [x] Receiving €1000 income → RTA rises by 100000; no category `available` changes.
- [x] A rollover-ON category with €50 left over → next month's `available` starts €50 higher.
- [x] A rollover-OFF category with €50 left over → next month starts at 0 and RTA is €50 higher.
- [x] Any category overspending by €50 → next month starts at 0 (not −50) and RTA is €50 lower — regardless of rollover setting.
- [x] Moving €30 between two envelopes leaves RTA unchanged.
- [x] A refund into a spending category reduces that month's negative activity (doesn't appear as income/RTA).
- [x] Off-budget account activity never changes any envelope or RTA.
- [x] An expense in an `exclude_from_budget` category leaves every envelope untouched, lowers RTA by exactly its amount, and **still satisfies the conservation identity** (`tests/integration/test_categories_exclude_from_budget.py`). Also pinned there: assigning to an excluded category is rejected; excluding a group with children or a goal-linked category is rejected; clearing the flag restores the envelope's activity.
- [x] An adjustment on an on-budget account is absorbed by RTA and the identity still holds (`tests/integration/test_adjustments.py`).

Also pinned: a gap month with no allocation and no activity doesn't change the fold; allocating to an **income** category is rejected; a malformed `{month}` is rejected.

---

## 10. Savings goals and envelope history

**A goal is an envelope with a target** (`savings_goals`, 1:1 with a category). There is no
goal money anywhere but the envelope:

- **Progress** is the category's `available` in the current month; `percent = progress /
  target_amount`.
- **Funding a goal is assignment**, never a transaction: moving money from Ready-to-Assign
  or another envelope into the goal's envelope. Account balances don't move.
- **Creating a goal forces `rollover_enabled = true`** on its category: progress only means
  something if unspent money carries forward.
- A goal links an existing expense category or creates a top-level one (exactly one of
  `category_id` / `name`); one goal per category (`409`). Deleting a goal keeps the
  category and its history. A goal-linked category can't be excluded from the budget.
- The goals page derives months left, the monthly amount needed to reach the target by
  `target_date`, and a pacing badge, all client-side from the goal's figures.

**Envelope history** (`GET /budget/{month}/categories/{id}/history?months=6`) returns the
completed months before `{month}` with their assigned, activity and available, the
`average_activity`, and `suggested_assigned = max(0, −average_activity)`: what the
envelope has actually needed per month. The envelope panel offers it as one click.

The **budget-performance report** reuses the same `available` recurrence per past month
([reports.md §6](reports.md#6-trends-and-budget-performance)).
