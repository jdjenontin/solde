# Automation

What keeps upkeep low: recurring schedules, recurring detection, rules and payee aliases.
Endpoint shapes are in [api.md](api.md); this document holds the rules.

Code: `services/recurrence.py` (RRULE expansion), `schedules.py`, `detection.py`,
`rules.py`; the sweep is `app/jobs.py`.

## 1. Principles

- **Rules fill blanks, never overwrite.** Nothing automatic replaces what the user typed.
- **Proposals, not writes.** Detection suggests schedules; an `exclude` rule pre-sets an
  import row to *skip*. The user always has the last word.
- **No phantom rows.** Upcoming occurrences are computed, never stored, until posted.
- **Once means once.** The database, not a check two code paths could race past,
  guarantees an occurrence posts at most once.

## 2. Schedules

A schedule (`scheduled_transactions`) is **a template plus an RFC 5545 recurrence, not a
queue of rows**: account, amount, type, category, payee, description, an `rrule` and a
`dtstart`.

- `rrule` must not contain `DTSTART` (the start lives in `dtstart`, so the two can't
  disagree). `rrule_label` is a short French rendering for the UI.
- `next_due_date` caches where the series stands; **`NULL` means the recurrence is
  exhausted**, not paused. Pausing is `is_active = false`.
- Type is fixed at creation; `TRANSFER` schedules are refused (a schedule targets one
  account), and schedules are single-category (no splits).
- `auto_post = false` (the default) means **prompt to confirm**: the occurrence shows as due
  and waits. `auto_post = true` posts it on its date.

```mermaid
stateDiagram-v2
    [*] --> Computed: rule produces a date
    Computed --> Due: date ≤ today
    Computed --> Skipped: POST …/skips
    Due --> Posted: POST …/post or auto_post sweep
    Due --> Skipped: POST …/skips
    Skipped --> Computed: DELETE …/skips/{date}
    Posted --> [*]: an ordinary transaction from here on
    note right of Due
        Overdue if the date has passed
        and it is still unconfirmed.
    end note
```

**Expansion.** An occurrence is an accounting *date*, so expansion runs on naive midnight
datetimes and takes `.date()`: there is no DST to get wrong. The traps are elsewhere:

- `BYMONTHDAY=31` *skips* 30-day months (RFC 5545), which is never what rent means. The form
  offers "le dernier jour du mois" (`BYMONTHDAY=-1`) and warns for a day above 28.
- dateutil requires `UNTIL` and `DTSTART` to agree about time zones; a trailing `Z` on
  `UNTIL` is normalised away.

**Upcoming** (`GET /schedules/upcoming?until=`, at most 730 days ahead) computes
occurrences across active schedules with their projected balance impact. Each carries
`is_overdue` and `is_posted` (already in the ledger, so the client shows it settled
rather than offering a confirm that would `409`).

### 2.1 Posting an occurrence

`POST /schedules/{id}/post` (with a `date`, or none for the currently due one) creates an
ordinary transaction stamped with `scheduled_id` and the occurrence date.

- A repeat returns `409`; a date the rule never produces returns `422`.
- **Belt and braces:** the service checks for an existing occurrence first (a failed flush
  would poison the unit of work, and "already posted" is a normal user action), while the
  **partial unique index on `(scheduled_id, date)`** is the real guarantee in a race.
- The **auto-post sweep** (`app/jobs.py`) calls the same function for every due
  `auto_post` occurrence, on startup and every `AUTO_POST_INTERVAL_MINUTES` (default 60;
  `0` disables it). It is catch-up safe: a schedule that hasn't run for weeks posts each
  missed occurrence exactly once. A try-lock keeps two instances from sweeping at once.
- A posted occurrence is **an ordinary transaction**: it has a fingerprint (so a later bank
  import can match it), hits its envelope as normal activity, and can be edited or deleted.
  Deleting the *schedule* keeps its transactions and clears their `scheduled_id`: real money
  really moved.

### 2.2 Skipping an occurrence

For an occurrence that won't happen, or that the bank import already brought in
(`POST /schedules/{id}/skips` with a `date`; idempotent):

- **Refused** (`422`): a date the rule never produces, an occurrence already posted (delete
  that transaction instead), and one behind `next_due_date`.
- **Excluded everywhere pending:** projected impact and totals, the forecast, bill-due
  notifications, and the auto-post sweep. `POST …/post` refuses it until it is restored.
- **The cursor:** skipping the occurrence at `next_due_date` moves the cursor past it, as
  posting would.
- **Undo:** `/upcoming` keeps a current-month skip listed with `is_skipped: true`.
  `DELETE …/skips/{date}` restores it, and an occurrence the cursor had passed becomes due
  again, unless a later one has been posted since.

## 3. Rules

A rule (`rules`) is **conditions → actions**, evaluated in order.

**The DSL.** `conditions` is a non-empty array, **ANDed**:

| `field` | Operators | Value |
|---|---|---|
| `PAYEE`, `DESCRIPTION` | `CONTAINS`, `EQUALS`, `REGEX` | `value` (text; regex at most 200 characters, compiled at save time so a broken pattern is a `400` now, not a failure mid-import) |
| `AMOUNT` | `EQUALS` (exact signed centimes), `RANGE` | `value`, or `amount_min` / `amount_max` (inclusive, either optional) |

`actions` is `{set_category_id?, add_tag_ids?, set_payee_id?, exclude?}` and must do at least
one thing. Both columns are jsonb, but the API models are the real schema: a rule that
can't be expressed there can't be stored, so the matcher never meets a malformed condition.

**Text matching is normalised**, not literal: comparison runs on the uppercase,
accent-stripped, digit-run-stripped form that dedup and payee candidates use, so `leclerc`
matches `CB LECLERC 4412 LYON`. `REGEX` sees that same text.

**Order is the contract.** Rules evaluate by `priority` ascending, then `created_at`; the
**first** rule whose conditions all match wins, and no later rule runs. Ties break on age,
so an import is reproducible.

**Where they run:**

| Where | Behaviour |
|---|---|
| **Import** (before the preview) | A rule's category outranks the payee's learned default; `exclude` pre-sets the row to *skip*, overridable ([import.md §8](import.md#8-stage-6--categorise)). |
| **Manual entry** | Fills only fields the user left blank; never touches a split; `exclude` does nothing. |
| **Retroactive** (`POST /rules/apply`) | Explicit only. Filtered by `account_id`, `date_from`, `date_to`; `only_uncategorised` defaults to `true`; `dry_run` reports `{examined, matched, changed, changes[]}` without writing. Never deletes. |

Transfers and splits are always skipped, and a category whose type doesn't match the
transaction is dropped rather than applied: **a rule can never produce an invalid row.**

`POST /rules/preview` returns how many existing transactions a set of conditions matches,
with the five newest, before the rule is saved; `GET /rules` carries each rule's
`match_count`.

## 4. Payee aliases

An alias (`payee_aliases`) maps a messy bank string to a clean payee:
`CB LECLERC 4412 LYON 12/03` → *E.Leclerc*.

- `pattern` is normalised server-side before storage; `match_type` is `CONTAINS` or
  `EXACT`.
- A pattern maps to one payee only (`422` when it is already mapped): one string can't mean two payees.
- **The longest matching pattern wins**, so a specific alias is never shadowed by a general
  one.
- On import an alias **outranks** the exact-name match.
- **Aliases learn with use** (`source`): added by hand (`MANUAL`); seeded from each
  merged-away name when payees are merged (`MERGE`, the merged payee's own aliases are
  repointed to the survivor); and recorded when an import commit's chosen payee isn't the
  bank's own wording (`IMPORT`).

## 5. Recurring detection

`GET /schedules/suggestions?lookback_months=` mines the ledger for recurrences nobody
declared. **It proposes; it never writes.**

- **Input:** expenses and income, excluding transfers, splits, occurrences that already
  came from a schedule, and archived accounts. Grouped by payee, or by the normalised
  description when there is none.
- **Regularity is the signal, not frequency.** Weekly shopping at one supermarket is
  frequent but erratic; a subscription is dull. A group qualifies on regular gaps, a stable
  amount, a cadence the spacing actually matches, a live series (a cancelled one is
  history, not a plan), and **at least three occurrences**, so a yearly charge needs three
  years of history. That is the deliberate price of not guessing from two points.
- A group already covered by a schedule (matched the same way, paused ones included) is
  never suggested.

Each suggestion is **a pre-filled `POST /schedules` body**, so accepting one goes through the
ordinary create path and its validation:

- **`dtstart` is the next expected occurrence**, not the first observed one. A series seeded
  in the past would make `auto_post` backfill months the bank already recorded, the one
  way this feature could lose money.
- **`amount` is the most recent charge**, not an average (what will be charged next);
  `amount_varies` says whether the history was steady.
- **A monthly suggestion always carries `BYMONTHDAY`**, and anything from the 29th becomes
  `BYMONTHDAY=-1`.
- **`confidence`** (0–1) weighs occurrence count, gap regularity and amount stability. It is
  a heuristic, so the UI shows three bands rather than a number.

**Dismissals are stored** (`recurring_suggestion_dismissals`), the only state detection
keeps. A dismissal is keyed on the group's `signature` (a hash of the group key), not on the
evidence, so next month's charge doesn't resurrect a rejected suggestion. `DELETE` on the
same route undoes it.
