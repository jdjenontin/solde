# Features and scope

What Solde does, requirement by requirement, with its status. Requirement IDs (`ACC-1`,
`IMP-10`…) are referenced from code comments, tests and the other documents.

**Legend:** ✅ built · ⚠️ built differently, or in part · ❌ not built.

## 1. Product

A self-hosted personal-finance manager for a small trusted group: each user's accounts,
budgets and goals are private to them; an admin invites users. Single currency (EUR),
French-first, zero-based envelope budgeting, and file import with deduplication you can
trust.

**Non-goals:** a public multi-tenant SaaS; direct bank connections (open banking,
aggregators); accounting, invoicing or tax filing; investment trading or holdings-level
portfolio tracking; native mobile apps (the SPA is responsive); bill-splitting with people
outside the system.

**Scope decisions**

| Decision | Choice | Consequence |
|---|---|---|
| Deployment | Self-hosted, small private group | Admin owns backups; auth kept simple. |
| Multi-user | Personal spaces only | Households and sharing deferred; `user_id` everywhere leaves the seam. |
| Currency | EUR only | No FX layer; `currency` columns exist for later. |
| Budgeting | Envelope / zero-based, monthly | Rollover and Ready-to-Assign are core. |
| Import | CSV + OFX/QFX | Other formats deferred; dedup and review are full-strength. |
| Language | French UI | EUR, decimal comma and `DD/MM/YYYY` from day one; English needs string extraction. |
| Goals | A goal is an envelope with a target | Funded by assignment, not by transfers into an account. |
| Adjustments | A system category, not a transaction type | No new `type`; the budget proof covers it. |
| Notifications | In-app only | No SMTP, so no email digests. |

## 2. Users and security

| ID | Requirement | Status |
|---|---|---|
| USR-1 | Email + password login | ✅ Argon2, signed httpOnly cookie |
| USR-2 | Per-user data isolation | ✅ every repository read is `user_id`-scoped |
| USR-3 | Admin invites, creates and deactivates users | ✅ including role changes and a last-admin guard |
| USR-4 | Households: shared spaces | ❌ deferred |
| USR-5 | Per-resource permissions in a household | ❌ deferred |
| USR-6 | Two-factor authentication (TOTP) | ❌ |
| USR-7 | Per-user locale, currency, date format, theme | ⚠️ theme only (light / dark / system); locale and currency are fixed |
| SEC-1 | CSRF protection | ✅ double-submit cookie + header |
| SEC-2 | Login rate limiting and lockout | ✅ per IP and per account, in memory |

## 3. Accounts

| ID | Requirement | Status |
|---|---|---|
| ACC-1 | Create with name, type, currency, opening balance and date | ✅ |
| ACC-2 | Types: cash, checking, savings, credit card, loan, investment, other | ✅ plus `RECEIVABLE` (money owed to the user); no separate e-wallet type |
| ACC-3 | Current, cleared and reconciled balances | ✅ all derived |
| ACC-4 | Edit and archive (history kept, excluded from totals) | ✅ |
| ACC-5 | Custom account grouping | ⚠️ fixed groups (budgeted, off-budget, archived), not user-defined |
| ACC-6 | Balance adjustment as an explicit transaction | ✅ the `ADJUSTMENT` system category |
| ACC-7 | Valuations: value snapshots for off-budget accounts | ✅ investments and loans; honest net worth between transactions |
| ACC-8 | Loan terms and amortisation | ✅ schedule, payoff date, interest left, all derived |
| ACC-9 | Credit card statement date, due date, limit, utilisation | ❌ |

*The original specification numbered credit-card details ACC-7 and investment snapshots
ACC-8; the v3 work reassigned ACC-7 and ACC-8 as above, and the code follows that.*

## 4. Transactions

| ID | Requirement | Status |
|---|---|---|
| TXN-1 | Income and expense with date, amount, account, category, payee, note | ✅ |
| TXN-2 | Transfers as one linked operation | ✅ created, edited and deleted as a pair |
| TXN-3 | Split transactions summing to the total | ✅ |
| TXN-4 | Status ladder Pending → Cleared → Reconciled; reconciled rows protected | ✅ |
| TXN-4b | Guided statement reconciliation | ✅ preview, tick, close at zero difference, latest-only undo |
| TXN-5 | Edit and delete with confirmation | ✅ |
| TXN-6 | Tags on transactions | ✅ |
| TXN-7 | Filter by date, account, category, tag, payee, amount, text, status | ✅ plus split-ness; category filter includes split lines |
| TXN-8 | Bulk actions: recategorise, tag, delete, change status | ✅ all or nothing |
| TXN-9 | Attachments (images, PDF) | ✅ bytes in Postgres, content-addressed |
| TXN-10 | Duplicate a transaction; "repeat last" | ⚠️ *Dupliquer* exists; no "repeat last" |
| TXN-11 | Receipt OCR | ❌ |
| TXN-12 | Spending map / geolocation | ❌ |

## 5. Recurring transactions

| ID | Requirement | Status |
|---|---|---|
| REC-1 | Recurring transactions with a schedule | ✅ RFC 5545 RRULE |
| REC-2 | Post on the due date, or prompt to confirm | ✅ prompt by default; `auto_post` opt-in; each occurrence at most once |
| REC-3 | Upcoming bills and their projected impact | ✅ |
| REC-4 | Detect recurring items from history | ✅ proposals only, dismissals remembered |
| REC-5 | Subscription tracker with price-rise flags | ✅ declared schedules; "unused" not inferable |
| REC-6 | Skip one occurrence | ✅ |

## 6. Categories and tags

| ID | Requirement | Status |
|---|---|---|
| CAT-1 | Hierarchical categories | ✅ two levels |
| CAT-2 | Typed income, expense, transfer/exclude | ⚠️ income and expense; transfers carry no category instead |
| CAT-3 | Name, icon and colour | ✅ |
| CAT-4 | Default category set on first run | ✅ a French tree, seeded with the user |
| CAT-5 | Merge and reorder categories | ✅ |
| CAT-6 | Tags: create, rename, delete | ✅ |
| CAT-7 | Exclude from budget | ✅ on categories (not tags); conservation still holds |

## 7. Budget

| ID | Requirement | Status |
|---|---|---|
| BUD-1 | Budgets per category per period | ⚠️ monthly only |
| BUD-2 | Assigned, actual, remaining, with totals | ✅ plus Ready-to-Assign |
| BUD-3 | Visual progress and overspend | ✅ envelope bars, state pills, pace warnings |
| BUD-4 | Per-category rollover | ✅ positive leftovers carry; overspend never does |
| BUD-5 | Zero-based assignment | ✅ Ready-to-Assign as the identity's residual |
| BUD-6 | Budget templates, copy last month forward | ❌ |
| BUD-7 | Alerts at thresholds | ⚠️ overspent and pace signals; no configurable percentage thresholds |
| BUD-8 | Suggested budgets from spending history | ✅ per-envelope suggestion from the last months |
| BUD-9 | Safe to spend | ✅ |

## 8. Savings goals

| ID | Requirement | Status |
|---|---|---|
| GOAL-1 | Goal with name, target, optional date | ⚠️ linked to a category, not an account |
| GOAL-2 | Progress, remaining, percent | ✅ |
| GOAL-3 | Contributions | ⚠️ budget assignments, not transfers |
| GOAL-4 | Monthly amount needed; on-track indicator | ✅ |
| GOAL-5 | Several goals funded from one account | ⚠️ moot: goals aren't tied to accounts |
| GOAL-6 | Priority order and allocation waterfall | ❌ |
| GOAL-7 | Milestones and completion feedback | ⚠️ a goal-reached notification |
| GOAL-8 | Debt payoff: snowball vs avalanche | ✅ with an extra-per-month what-if |

## 9. Import and deduplication

| ID | Requirement | Status |
|---|---|---|
| IMP-1 | CSV with column mapping | ✅ auto-detected per upload, correctable |
| IMP-2 | OFX / QFX | ✅ strict parse with a lenient fallback for non-conformant files |
| IMP-3 | QIF | ❌ |
| IMP-4 | XLS / XLSX | ❌ |
| IMP-5 | CAMT.053 | ❌ |
| IMP-6 | Upload and pick the target account | ⚠️ always picked explicitly; OFX self-identification is ignored |
| IMP-7 | Format auto-detection | ✅ by content |
| IMP-8 | French/EU parsing (decimal comma, thousands, `DD/MM/YYYY`, debit/credit or signed) | ✅ |
| IMP-9 | Saved import profiles | ⚠️ replaced by per-upload auto-detection |
| IMP-10 | Preview classifying New / Duplicate / Needs review, overridable | ✅ with the reason for each match |
| IMP-11 | Rules during import | ✅ |
| IMP-12 | Record each import batch | ⚠️ a stamp on each row, history derived |
| IMP-13 | Undo an import | ✅ one-shot, exact |
| IMP-14 | Imports reconcile against hand-entered rows | ✅ fuzzy match → review → reconcile |
| DEDUP-1 | Stable id (FITID) as the primary key | ✅ with a fingerprint cross-check |
| DEDUP-2 | Fingerprint dedup | ✅ occurrence-count (multiset) matching, for every transaction |
| DEDUP-3 | Fuzzy near-match goes to review | ✅ never dropped automatically |
| DEDUP-4 | Check against stored rows and within the file | ✅ |
| DEDUP-5 | Keep the raw source row | ⚠️ the raw label is kept, not the whole row |
| DEDUP-6 | Adjustable sensitivity | ❌ |
| DEDUP-7 | Learn from overrides | ❌ |

## 10. Rules

| ID | Requirement | Status |
|---|---|---|
| RULE-1 | If payee / description / amount matches, set category, tags, payee, or exclude | ✅ |
| RULE-2 | On import, on entry, and retroactively | ✅ retroactive with a dry run |
| RULE-3 | Payee normalisation from bank strings | ✅ aliases, learned from merges and import corrections |
| RULE-4 | Learn categories from behaviour | ⚠️ a payee's default category is learned |
| RULE-5 | Rule priority | ✅ first match by priority wins |

## 11. Dashboards and reports

| ID | Requirement | Status |
|---|---|---|
| DASH-1 | Overview dashboard | ✅ the home page |
| DASH-2 | Net worth over time | ✅ monthly or daily, valuation-aware, with date comparison |
| DASH-3 | Monthly cash flow | ✅ |
| DASH-4 | Spending by category with drill-down | ✅ |
| DASH-5 | Date-range presets | ✅ |
| DASH-6 | Trends by category or payee, MoM and YoY | ✅ |
| DASH-7 | Budget performance history | ✅ |
| DASH-8 | Goals overview | ✅ the goals page summary |
| DASH-9 | Export reports to PDF / CSV | ❌ (full data export exists, see DATA-1) |
| DASH-10 | Cash-flow forecast with low-balance warnings | ✅ |
| DASH-11 | Insights feed | ✅ |
| DASH-12 | Customisable widgets | ❌ |
| DASH-13 | Household settle-up | ❌ deferred with households |

## 12. Other areas

| ID | Requirement | Status |
|---|---|---|
| CUR-1…4 | Multi-currency, exchange rates, historical FX | ❌ deferred |
| NOTIF-1 | In-app alerts | ✅ bills due, overspend, low projected balance, spending changes, price rises, detected recurrences, goals reached; no "large or unusual transaction" |
| NOTIF-2 | Email digests | ❌ no SMTP |
| NOTIF-3 | Anomaly detection | ❌ |
| SEARCH-1 | Global search | ✅ register text search and the ⌘K palette |
| SEARCH-2 | Saved searches | ✅ |
| DATA-1 | Export everything to CSV / JSON | ✅ |
| DATA-2 | Backup and restore | ✅ `just backup` / `restore` / `backup-check` |
| DATA-3 | Audit log | ❌ deferred until households |
| DATA-4 | Scheduled backups | ✅ the compose `backup` profile |

## 13. Non-functional requirements

| ID | Requirement | Status |
|---|---|---|
| NFR-1 | Integrity: balances derivable, transfers and splits atomic | ✅ pinned by the test suite |
| NFR-2 | Privacy between users | ✅ |
| NFR-3 | Security: hashing, sessions, web protections, encryption at rest | ⚠️ no application-level encryption at rest (use disk encryption) |
| NFR-4 | Auditability and reversibility | ⚠️ import and reconciliation undo; no audit log |
| NFR-5 | French-first localisation | ⚠️ French only; strings not yet extracted for other locales |
| NFR-6 | Smooth with tens of thousands of transactions | ⚠️ fine at personal scale; not load-tested |
| NFR-7 | Keyboard-friendly, mobile-friendly | ✅ shortcuts, ⌘K, responsive layouts |
| NFR-8 | Data portability | ✅ |

## 14. What's next

None of these is blocked by the current design; each is an addition on the same foundation.

- **Households** (USR-4/5, DASH-13), with an **audit log** (DATA-3) designed alongside so
  actor and scope columns are right the first time.
- **Multi-currency** (CUR-*), if a foreign account appears.
- **English locale:** extract the hardcoded French into Paraglide messages.
- **Email digests** (NOTIF-2), once there is SMTP; anomaly detection (NOTIF-3).
- **More import formats** (QIF, XLSX, CAMT) and automatic transfer matching across imports.
- **Loans:** auto-splitting each payment into principal and interest.
- **Small UI gaps:** removing loan terms (`DELETE /accounts/{id}/loan` has no button) and
  renaming a saved search in place.
