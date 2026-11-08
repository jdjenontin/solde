# Reports, foresight and attention

The derived reads (net worth, cash flow, the forecast and safe-to-spend, subscriptions,
insights, trends, budget performance, debt payoff) and the notifications built on them.
Endpoint shapes are in [api.md](api.md#9-reports); this document holds the rules.

Code: `services/reports.py`, `insights.py`, `notifications.py`, `loans.py`,
`core/loans.py`; `repositories/reports.py`.

## 1. Principles

- **Compose, don't re-derive.** A report reads other reads (the budget month, the forecast,
  subscriptions, detection) instead of recomputing them, so no card can contradict the
  screen it links to.
- **Count every euro once.** Every figure says where it comes from, and no amount lands in
  two terms.
- **Never project money that hasn't arrived.** Unscheduled income is never modelled.
- **Figures, not sentences.** The server returns numbers and ids; the client writes the
  French. Every server message is English.
- **Silence is a valid answer.** An empty insights feed means nothing worth saying.

Most of the dashboard still composes itself from resource endpoints: the home page reads
the forecast, the budget month, upcoming occurrences, net worth, insights and recent
transactions. Aggregate endpoints exist only where the work (a ledger replay, a recurrence
expanded into the future) is real and no client should reimplement it.

```mermaid
flowchart LR
    LEDGER[(ledger)] --> NW[net worth replay]
    LEDGER --> CF[cash flow]
    LEDGER --> TR[trends]
    BUDGET["GET /budget/{month}"] --> FC
    SCHED[schedules + RRULE] --> FC["forecast + safe-to-spend"]
    LEDGER --> FC
    SCHED --> SUB[subscriptions]
    LEDGER --> DET[detection]
    BUDGET --> PERF[budget performance]
    BUDGET --> INS[insights]
    FC --> INS
    SUB --> INS
    DET --> INS
    LEDGER --> INS
    INS --> NOTIF[notifications]
    SCHED --> NOTIF
    GOALS[goal progress] --> NOTIF
    LOANS[loan_details] --> DEBT[debt payoff]
```

## 2. Net worth and cash flow

**`GET /reports/net-worth?from=&to=&interval=month|day`** replays the ledger.

- Bounds are `YYYY-MM`, inclusive, default the trailing 12 months, at most 120 months
  (60 for `day`). Every period is emitted, empty ones as zeros, so a chart's axis has no
  holes. `day` gives one point per day from the first of `from` up to today, never past it.
- Sums every **active** account (archived ones don't count, as on the account cards).
  `liabilities` is signed, so `net_worth = assets + liabilities`; `receivables` (Σ
  `RECEIVABLE` balances, already inside `assets`) gives *Argent réel* = net worth −
  receivables. An account contributes nothing before its `opening_date`.
- **Valuations are respected:** each account's running balance starts from its latest
  valuation on or before each point ([ledger.md §5](ledger.md#5-adjustments-and-valuations)).
  The replay is a prefix sum over daily totals, one query for any number of accounts.

**`GET /reports/net-worth/compare?date_a=&date_b=`** runs the same replay at two dates (any
order) and returns each active account's balance at both with `delta = b − a`, plus totals.
A compare total always equals the daily chart's point for that day.

**`GET /reports/cash-flow?from=&to=&interval=month`**: income, expense and net per month,
same bounds as net worth. Split by transaction `type`: transfers, being your own money
moving between your own accounts, are neither income nor expense.

## 3. The forecast and safe-to-spend

**`GET /reports/forecast?until=`** (inclusive, default +90 days, at most 365; a past date is
`422`). One **daily** point from today to `until`. Point zero is today's real balance with
zero deltas: an anchor, not a projection. Each later point carries three deltas separately,
so the UI can say *why* a day moves and no euro is counted twice:

| Delta | What it is |
|---|---|
| `scheduled_delta` | Occurrences the rules say are coming and **not yet posted** (skips excluded). A posted one is already in the balance. An **overdue** unposted one lands on the first projected day: a bill you haven't paid still has to be paid. |
| `ledger_delta` | Transactions already entered with a **future date**, on their own date. |
| `average_delta` | A flat daily rate for everyday spending: Σ **non-scheduled expenses** over the last 3 complete months ÷ days, falling back to the month in progress on a fresh instance. Scheduled items are excluded (they're already projected); income is never modelled. `average_daily_rate: 0` with `average_lookback_months: 0` means "no history, bills only". |

`low_point` and `first_negative_date` are the warning the report exists for.

**The projected pool is exactly the budget's on-budget account set**, credit cards
included (a card's negative balance is money owed, so it genuinely isn't spendable).

**`safe_to_spend`** rides in the same response, so the two share one "today", and is always
about the **current** month:

```
safe_to_spend = ready_to_assign + Σ available − bills still due this month
```

The first two terms are read straight off `GET /budget/{month}`, so the headline can never
contradict the budget screen; by the conservation identity they *are* the on-budget
balance. `upcoming_income` is reported for context and deliberately **not** added.
`per_day` spreads the remainder over `days_remaining`, and is 0 when nothing is safe to
spend.

## 4. Subscriptions

**`GET /reports/subscriptions`**: every **expense** schedule (income schedules aren't
subscriptions), normalised to a comparable `monthly_cost` by expanding its occurrences over
the next 365 days (inclusive at both ends, so the window is 364 days wide and an anniversary
charge today isn't counted twice). A rule about to hit its `UNTIL` honestly costs less.
Paused schedules are listed at zero cost and excluded from the totals.

- **Price history** comes from two provenances, because both happen: occurrences this app
  posted (`scheduled_id`), and the bank's own copy of the debit arriving through the
  importer (matched by payee). A payee claimed by two schedules attributes to neither.
- `previous_amount` is the most recent charge that **differed** from the latest, so a steady
  year reports no change. "Unused" subscriptions can't be inferred from ledger data;
  `last_charged_date` is shown instead.
- Undeclared subscriptions are found by detection
  ([automation.md §5](automation.md#5-recurring-detection)), not here.

## 5. Insights

**`GET /reports/insights`**: a short ranked list of observations, at most 8, always about
now (no `month` parameter).

| Kind | Fires when |
|---|---|
| `SPENDING_UP` / `SPENDING_DOWN` | A category's month-to-date spending against its trailing 6-month average **pro-rated to the same slice of the month**; only after a quarter of the month has passed, and only past 25 % **and** 20 €. |
| `OVERSPENT` | An envelope is in the red. |
| `LOW_BALANCE_AHEAD` | The forecast goes negative. |
| `PRICE_INCREASE` | A subscription got dearer. |
| `NEW_RECURRING` | Detection found a strong recurrence. |

`severity` (`WARNING`, `INFO`) drives the order, then the size of the amount. Each insight
carries `amount`, `baseline`, `delta_pct` and the ids to link with. Without pro-rating,
every category would "drop" on the 3rd; the floors keep small habits out.
`POST /reports/insights/{id}/dismiss` hides one and dismisses its notification.

## 6. Trends and budget performance

**`GET /reports/trends?group_by=category|payee&from=&to=`**: spending per group per month,
with `mom_pct` and `yoy_pct` on the last month. It reads 12 months before the window so
`yoy_pct` has a baseline; groups with nothing in the window are omitted; percentages are
integer magnitude changes. Category trends use effective lines (split lines included) across
every account; budget-excluded groups are included and flagged.

**`GET /reports/budget-performance?months=12`**: per envelope, `months_over`,
`months_under`, `avg_overspend`, `avg_left`, `assigned_total`, `activity_total`. It reuses
the budget engine's own `available` recurrence per month, excludes the current month (not
over yet), and counts only months with an allocation or activity.

## 7. Debt payoff

**`GET /reports/debt-payoff?strategy=snowball|avalanche&extra=`** simulates every `LOAN`
with terms (`core/loans.payoff_plan`, pure):

- **Snowball** focuses the smallest balance first, **avalanche** the highest rate. `extra`
  (centimes a month) goes to the current focus loan; when a loan is cleared, its échéance
  rolls into the pool for the next.
- Returns, per loan, the focus `order`, `payoff_date` and `interest_total`, plus a
  `comparison` of the no-extra baseline and both strategies with the extra. Both strategies
  repay the same total principal; they differ in interest and dates.

## 8. Notifications

A notification is **an insight the user should see once**: a persisted, dismissable copy of
a computed signal.

```mermaid
sequenceDiagram
    participant Sweep as Background sweep
    participant API as GET /notifications
    participant N as services/notifications.refresh
    participant R as insights · upcoming · goals
    participant DB as notifications table
    Sweep->>N: every interval, each user
    API->>N: before every read
    N->>R: compose current signals
    R-->>N: insights, bills due within bill_due_days, goals reached
    N->>DB: INSERT … ON CONFLICT (user, kind, subject_key, period) DO NOTHING
    API->>DB: read unread_count + newest first (never dismissed)
```

- **Kinds** are the insight kinds plus `BILL_DUE` (a prompt-to-confirm occurrence due
  within `bill_due_days`, default 3; auto-posted ones need no attention) and
  `GOAL_REACHED`. An insight and its notification share `kind` and `subject_key` (the
  insight id), which is what lets the insight card's *Ignorer* and the bell agree.
- **Dedup on `(kind, subject_key, period)`**: a refresh on the 5th and on the 6th makes one
  card for the month. `NEW_RECURRING` and `GOAL_REACHED` are once-ever (period
  `2000-01-01`).
- **A dismissal is permanent** for its key; the same signal is never regenerated.
- **Preferences** (`GET/PUT /notifications/preferences`, stored on `users`):
  `disabled_kinds` and `bill_due_days` (0–30).
- In-app only. There is no email digest (no SMTP).
