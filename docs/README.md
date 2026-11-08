# Solde documentation

Solde is a self-hosted personal-finance manager built around **zero-based envelope
budgeting**: every euro on a budgeted account is either in an envelope or waiting to be
assigned. It is single-currency (EUR), French-first, and designed for a small trusted
group whose data stays private to each user.

These documents describe the app **as built**. When code and a document disagree, the
code wins and the document is the bug: fix it in the same change.

## Where to look

| You want to… | Read |
|---|---|
| Understand how the system is put together | [architecture.md](architecture.md) |
| Know why a dependency is there | [tech-stack.md](tech-stack.md) |
| Understand the tables and their invariants | [data-model.md](data-model.md), schema in [schema.dbml](schema.dbml) |
| Work on transactions, transfers, splits, reconciliation, valuations or loans | [ledger.md](ledger.md) |
| Touch any budget or envelope math | [budget.md](budget.md) |
| Touch the CSV/OFX import or deduplication | [import.md](import.md) |
| Work on schedules, rules, payee aliases or recurring detection | [automation.md](automation.md) |
| Work on reports, the forecast, insights or notifications | [reports.md](reports.md) |
| Add or change an endpoint | [api.md](api.md) |
| Build UI | [design-system.md](design-system.md), [ui-pages.md](ui-pages.md) |
| Check what is built, deferred or out of scope | [features.md](features.md) |
| Know how the app got here and why | [history.md](history.md) |

```mermaid
flowchart TD
    README["README (this page)"] --> ARCH[architecture.md]
    ARCH --> STACK[tech-stack.md]
    ARCH --> DM[data-model.md] --> DBML[(schema.dbml)]
    DM --> LEDGER[ledger.md]
    DM --> BUDGET[budget.md]
    LEDGER --> IMPORT[import.md]
    LEDGER --> AUTO[automation.md]
    BUDGET --> REPORTS[reports.md]
    AUTO --> REPORTS
    API[api.md] -.-> LEDGER & BUDGET & IMPORT & AUTO & REPORTS
    UI[ui-pages.md] --> DS[design-system.md]
    FEAT[features.md] -.status of.-> API
    HIST[history.md]
```

## Principles

Three ideas decide most design questions:

1. **Trust the numbers.** Balances always reconcile and an import never silently corrupts
   or duplicates data. Correctness beats cleverness.
2. **Low-friction upkeep.** Finance tools fail when people stop maintaining them. Fast
   entry, rules, learned payees and a forgiving importer keep the data current.
3. **Insight, not just recording.** Forecasts, safe-to-spend, insights and trends turn the
   ledger into decisions.

They rest on one correctness spine: **integer-centime money, balances derived from the
ledger, and the budget conservation identity** (`Ready-to-Assign + Σ available = Σ
on-budget balances`). See [data-model.md §6](data-model.md#6-invariants) and
[budget.md §1](budget.md#1-the-identity-everything-rests-on).

## Glossary

| Term (French UI) | Meaning |
|---|---|
| Account (*compte*) | Where money lives or is owed: cash, checking, savings, credit card, loan, investment, receivable, other. |
| On-budget (*budgété*) | An account whose money is assignable to envelopes. Off-budget accounts only count toward net worth. |
| Transaction | A dated movement on one account. Income and expense carry a category; a transfer is two linked rows. |
| Split (*ventilée*) | One transaction divided across several categories; the lines sum to the total. |
| Category = envelope (*enveloppe*) | The one classification axis, also the monthly budget envelope. Two levels: group → category. |
| Tag (*étiquette*) | A free, orthogonal label. |
| Payee (*bénéficiaire*) | Who the money went to or came from. Created on the fly; learns a default category. |
| Ready-to-Assign (*À affecter*) | On-budget money not yet in any envelope: the residual of the conservation identity. |
| Assigned / Activity / Available (*Affecté / Dépensé / Reste*) | An envelope's monthly allocation, its net spending, and what is left with rollover. |
| Savings goal (*objectif*) | A category with a target amount; progress is its accumulated available. |
| Status (*En attente / Pointé / Rapproché*) | Pending → Cleared → Reconciled. Reconciled rows are locked. |
| Reconciliation (*rapprochement*) | Closing an account against a bank statement so the reconciled balance matches it. |
| Adjustment (*ajustement de solde*) | An explicit transaction that fixes a discrepancy, on a budget-excluded system category. |
| Valuation (*valorisation*) | A recorded fact about an off-budget account's value (market value, outstanding capital). |
| Schedule (*échéance*) | A recurring transaction template (RFC 5545 RRULE). Occurrences post into the ledger. |
| Rule (*règle*) | Condition → action auto-categorisation, applied on import and entry. |
| Safe to spend (*Reste à dépenser*) | Budgeted money minus the bills still due this month. |
