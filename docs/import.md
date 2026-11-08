# Import and deduplication

How a CSV or OFX file becomes transactions: parsing, deduplication, payee resolution,
rules, the preview, commit and undo. This is the one pipeline that can silently corrupt the
ledger, so it is correct first and convenient second.

Code: `backend/app/services/import_parsing.py` (detect, parse, normalise, fingerprint),
`import_dedup.py` (classification), `imports.py` (drafts, preview, commit, undo). Tests:
`tests/unit/test_import_parsing.py`, `tests/unit/test_import_dedup.py`,
`tests/integration/test_imports.py`. Endpoints: [api.md](api.md#7-import).

**The regression bar is real French bank exports**, BoursoBank's above all: their CSV
dialect and their spec-violating OFX must keep parsing. The fixtures in
`test_import_parsing.py` reproduce those quirks with fake data.

## 1. The guarantees this pipeline must uphold

1. **Idempotent.** Importing the same file twice adds **zero** new transactions the second time.
2. **Never a silent duplicate.** A row is only auto-classified as duplicate on *strong* evidence (stable ID or exact fingerprint match). Anything weaker goes to the user, never auto-dropped.
3. **Never destructive.** Nothing is written until the user confirms the preview. The raw bank string is always preserved. Any committed import is undoable in one action.
4. **Correct money, correct month.** Amounts parse to integer centimes with the right sign; the accounting date decides the budget month.

Everything below serves these four.

---

## 2. Pipeline overview

```mermaid
flowchart TD
    A["Choose account + file"] --> INS["POST /imports/inspect<br/>format, delimiter, headers,<br/>sample rows, suggested mapping"]
    INS --> B{Format}
    B -->|OFX/QFX| C1["ofxtools (strict)<br/>→ regex scan (lenient)"]
    B -->|CSV| C2["CSV with the mapping,<br/>French-first parsing"]
    C1 --> D["Normalise → RawTxn<br/>fingerprint"]
    C2 --> D
    D --> F["Classify: NEW / DUPLICATE / NEEDS_REVIEW<br/>(external id → multiset fingerprint → fuzzy)"]
    F --> G["Payee: alias → exact name → candidate name"]
    G --> H["Category: payee default (NEW rows),<br/>then the first matching rule"]
    H --> DR[("import_drafts<br/>45-minute TTL")]
    DR --> I[["PREVIEW — user reviews & overrides"]]
    I --> J["Commit: insert with import_batch_id,<br/>reconcile matches, create payees,<br/>learn defaults + aliases, delete draft"]
    J --> K[("Ledger — balances re-derive")]
    I -.abandon or expire.-> X["Nothing written"]
    K -.DELETE /imports/{batch}.-> U["Undo: delete every stamped row"]
```

The intermediate representation everything flows through is a **`RawTxn`**:

```
RawTxn {
  date               // calendar date
  amount             // signed integer centimes (inflow +)
  raw_description     // exact original string, stored on the txn
  normalised_desc     // cleaned, for fingerprint + payee matching
  external_id         // OFX FITID, or null
  status              // CLEARED, or PENDING if the source says so
  // filled in later stages:
  fingerprint, classification, matched_txn_id, payee_id, category_id
}
```

---

## 3. Stage 1 — Upload & format detection

The user uploads a file and picks the target **account** — always explicitly; the OFX file's own account identifiers are ignored. Detect format by **content sniff**, not extension:

- Starts with an `OFXHEADER`/`<OFX>` marker in the first 4 KB → **OFX** (covers `.ofx`/`.qfx`).
- Otherwise delimited text → **CSV**.

If neither parses, stop and tell the user the file wasn't recognised — never guess.

**Inspect first (`POST /imports/inspect`).** Before any parse, the client can send the file for a read-only look: the server returns the detected format and, for CSV, the sniffed delimiter, the header row, up to five sample rows, and a **suggested column mapping** (§4.2). Nothing is parsed into transactions and nothing is stored. The import screen shows that mapping and lets the user correct it before committing to a parse, which is what made saved per-bank import profiles unnecessary.

---

## 4. Stage 2 — Parse

### 4.1 OFX
Walk each `<STMTTRN>` block and map:

| OFX tag | RawTxn field |
|---------|--------------|
| `<DTPOSTED>` | date |
| `<TRNAMT>` | amount (already signed) |
| `<FITID>` | external_id |
| `<NAME>` + `<MEMO>` | raw_description (joined; `(sans libellé)` when both are empty) |
| `<TRNTYPE>` | *ignored* — imported rows are always `CLEARED` |

FITID is the gift OFX gives you — but treat it as *usually* reliable, not guaranteed (some banks reissue them). So still compute a fingerprint as backup. Zero-amount rows are dropped.

**Two parse paths, strict then lenient.** `ofxtools` validates the *whole* document, and real French bank exports routinely violate the spec in ways that have nothing to do with the fields we need — BoursoBank alone ships a 32-character `BANKID` (max is 9), `CHECKINGS` instead of `CHECKING`, and `AVAILBAL` children out of order. Any one of those aborts the parse of an otherwise perfectly readable statement. So:

1. **Strict:** `ofxtools` `OFXTree` — handles SGML v1, encodings and typing properly whenever the file is well-formed.
2. **Lenient fallback:** on *any* exception, regex-scan the `<STMTTRN>` blocks for the five fields the pipeline consumes (`DTPOSTED`, `TRNAMT`, `FITID`, `NAME`, `MEMO`), tolerating both XML (`<T>v</T>`) and SGML (`<T>v` to end of line) forms and OFX's `YYYYMMDDHHMMSS[-5:EST]` date shapes. Only if *that* yields nothing does the import fail with "could not parse".

Sanitising each bank quirk individually was rejected as an unwinnable game against every bank.

### 4.2 CSV (the locale-sensitive path)

The mapping comes from the request, or is auto-detected from the header row when the client sends none. Parsing is deliberately French/EU-first:

- **Column auto-detection:** headers are normalised (accents stripped, non-alphanumerics removed, lowercased) and matched against alias lists — `dateOp`/`date operation`/`date comptable`… for the date, `label`/`libellé`/`nature de l'opération`… for the description, `amount`/`montant`… for a signed column, and separate `débit`/`crédit` lists. A **debit/credit pair wins over a lone signed column, and the two are never mixed** (that would double-count a row). The delimiter is sniffed from `; , \t`, and the date format is inferred by testing candidates against the first 20 values.
- **`%m/%d` is deliberately absent from the candidate formats:** this is a French-first app, so an ambiguous `03/04/2026` must read as 3 April, not 4 March.
- **Amount:** both a single signed column *and* separate debit/credit columns (debit → negative, credit → positive). `1 234,56` → strip the thousands separator (space, non-breaking space, or `.`), treat `,` as the decimal point → `123456` centimes, via `core/money.parse_centimes`, which **raises on a float**.
- **Rows skipped, not failed:** an empty date or a zero amount drops the row. A *malformed* date or amount fails the whole import with the offending line number — silent partial imports are worse than a loud stop.
- **A mapping that doesn't match the file fails loudly**, listing the missing columns and the available headers, rather than yielding zero rows and a baffling "no transactions found".
- **Encoding:** French exports are often Latin-1/ISO-8859-1, not UTF-8. `charset-normalizer` detects and decodes (and the BOM is stripped), or accents corrupt every description — and therefore every fingerprint.

---

## 5. Stage 3 — Normalise

Produce two cleaned strings from `raw_description`:

- **`normalised_desc`** (for the fingerprint): uppercase, strip accents, collapse whitespace, and **remove volatile tokens** — standalone digit runs (terminal IDs, card fragments, reference numbers) and embedded dates. These change between exports for the *same* merchant and would otherwise break matching. Stable prefixes (`CB`, `PRLV`, `VIR`) can stay.
- **`payee_candidate`** (for Stage 5): as above but *also* strip the leading nature prefix, leaving the merchant core (`CB LECLERC 4412 LYON 12/03` → `LECLERC LYON`).

Then compute the fingerprint:

```
fingerprint = sha256( account_id | iso_date | amount_centimes | normalised_desc )
```

Because the date is inside the fingerprint, the same merchant + amount on **different days** yields **different** fingerprints (correct — they're different purchases). Same merchant + amount on the **same day, twice** collides — handled next.

> **Fingerprint every transaction, not just imported ones.** The same `fingerprint` is computed and stored on **manual** creation too (from the account, date, amount, and normalised typed description). This is what lets an import notice a transaction the user already entered by hand (§6.4). It's cheap and makes manual rows first-class dedup/match candidates.

---

## 6. Stage 4 — Deduplicate (the core)

Two evidence tiers, checked against **already-stored** transactions **and** other rows **within the same file**.

### 6.1 Tier 1 — stable id (OFX)
If `external_id` is present and a stored transaction in this account already has that `(account_id, external_id)` → **DUPLICATE**. This is the strongest signal; the partial-unique index also stops it at the DB as a backstop.

**With one guard, as built:** the stored row's `fingerprint` must agree too. A bank that reissues a FITID for a genuinely different transaction (different date/amount/description) would otherwise be silently merged; instead the match is discarded and the row falls through to the fingerprint and fuzzy tiers, which judge it on its actual content rather than a stale id.

### 6.2 Tier 2 — fingerprint, as multiset matching (not naive equality)
The trap: two genuine €3,00 coffees at the same shop on the same day share a fingerprint. Naive "fingerprint exists → duplicate" would wrongly drop the second. So match **occurrence counts**, not mere existence:

```
# For the target account, within a date window around the file's range:
stored_count[fp]  = number of stored txns with fingerprint fp
seen_in_file[fp]  = 0

for row in rows sorted by date:
    if row.external_id and stored_has(account, row.external_id):
        row.classification = DUPLICATE (reason: external_id); continue

    fp = row.fingerprint
    if seen_in_file[fp] < stored_count[fp]:
        # there is still an un-matched stored occurrence to pair with
        row.classification = DUPLICATE (reason: fingerprint)
    else:
        # no stored occurrence left -> this is a surplus occurrence
        cand = fuzzy_candidate(row)         # see 6.3
        row.classification = NEEDS_REVIEW(cand) if cand else NEW
    seen_in_file[fp] += 1
```

So if the bank shows one coffee and the file has one → duplicate; if the file has two and only one is stored → first is duplicate, second is NEW. Correct on both counts.

### 6.3 Tier 3 — fuzzy near-match → review, never auto-drop
For a surplus row with no exact match, look across **all** stored transactions in the same account — **manual entries included, not just import-originated ones** — for one with **same amount** and **date within ±3 days** (`FUZZY_DATE_WINDOW_DAYS`). If found → **NEEDS_REVIEW**, showing the candidate so the user decides. Fuzzy evidence is never strong enough to drop automatically.

**Description similarity is a tie-breaker, not a gate** — this matters and is easy to get backwards. A hand-entered "Dinner with Marie" shares no tokens with its bank equivalent "CB LE BISTROT 4412", so requiring description overlap would miss exactly the case §6.4 exists for. Amount + near date alone flags the row; token overlap (Jaccard over the normalised descriptions) only picks the *best* candidate when several qualify.

A stored transaction is claimed by at most one incoming row (matched ids are tracked across all three tiers), so two same-amount rows can't both point at the same existing transaction.

Everything unmatched → **NEW**. Rows are classified in date order for stable multiset pairing, then restored to the file's original order for display.

Each row also carries a **`reason`** the preview shows next to it: `EXTERNAL_ID` or `FINGERPRINT` (a stored twin), `FUZZY` (a near match to review), or `REPEATED_IN_FILE` (a NEW row whose identical twin appears earlier in the same file: two real same-day purchases).

### 6.4 Matching hand-entered transactions (reconcile-on-import)
A common case: the user logs a purchase by hand (a cash restaurant bill, "Dinner with Marie"), then next week imports the bank file where it appears as `CB LE BISTROT 4412`. The **descriptions won't match**, so the fingerprint won't match exactly — but amount + close date will. This is inherently a **fuzzy** case (§6.3), and it must be **user-confirmed, never auto-merged** — two €20 withdrawals in a week are plausibly distinct.

When the user confirms an incoming row *is* an existing manual entry, the right action is **reconcile, not skip**: keep the richer manual row (its category, splits, note, envelope assignment are already correct) and **enrich it with the bank's identity** —
- copy the incoming `external_id` (FITID) and `original_description` onto the existing manual row,
- recompute/keep its `fingerprint`,
- set its `status = RECONCILED`,
- and **discard** the incoming duplicate row.

Now the manual transaction carries the bank's stable ID, so a *future* re-import matches it on `external_id` (Tier 1) and never flags it again. This also slots naturally into the status ladder: a manual entry is effectively "pending confirmation from the bank," and matching it on import **is** that confirmation (`PENDING/CLEARED → RECONCILED`). Reconcile direction is deliberate — keep the manual row and add the bank identity to it, rather than keeping the import row and trying to copy the user's metadata across.

---

## 7. Stage 5 — Payee resolution

For each row, in order:

1. **Payee aliases first** ([automation.md §4](automation.md#4-payee-aliases)): the row's normalised description is matched against the user's aliases, longest pattern wins. An alias is an explicit "this bank string is that payee", so it outranks a guess.
2. **Then the exact name:** `payee_candidate` matched case-insensitively against existing payee names.
3. On a match, attach `suggested_payee` (id + name); with no match, attach the cleaned candidate name alone as a suggestion.
4. At **commit**, resolve each imported row's payee: the user's chosen `payee_id` / `payee_name`, else the matched payee, else **get-or-create** from the candidate name. Payees accrue as a side effect of import, never as a manual step.
5. **Learn from corrections:** when the user picks a payee whose name isn't simply the bank's own wording, the commit records the candidate as an alias of it (`source = IMPORT`), so the next import resolves it on its own.

Creation is deliberately deferred to commit: the preview writes nothing, not even a payee.

The raw string stays on `original_description`, so a wrong auto-match is always recoverable.

---

## 8. Stage 6 — Categorise

1. **Payee default:** if the matched payee has a `default_category_id`, pre-fill the row's category (`category_source = PAYEE`). Only rows classified **NEW** get this; duplicates keep whatever they already have.
2. **Rules last** ([automation.md §3](automation.md#3-rules)): the first active rule whose conditions all match may set the category (`category_source = RULE`), payee and tags, or mark the row **excluded**. A rule outranks the payee default: the default is a guess from history, the rule is what the user said. Rules run before the preview, so the user reviews their result.
3. **`exclude` is a default, not a veto.** An excluded row still appears in the preview, pre-set to *skip*, and the user can import it anyway. A rule that silently swallows a real transaction is how people stop trusting an importer.

The learning half runs after the commit inserts: for each payee in the batch, if **every** row filed under it used the *same* category, that category becomes the payee's `default_category_id` (when it isn't already). Mixed categories teach nothing and are left alone. That feedback loop is what makes upkeep cheap.

A suggested or chosen category is still validated against the transaction's type at commit — an expense can't land in an income envelope just because a payee default said so.

---

## 9. Stage 7 — Preview (nothing is written yet)

Show every row with its classification, editable payee + category, and the running counts (new / duplicate / needs-review). The user can **override any classification** — flip a "duplicate" to import, or a "new" to skip. For a NEEDS_REVIEW row with a candidate, a **"Rapprocher avec l'existant"** action lets the user confirm the incoming row is an already-stored transaction (typically a manual entry, §6.4) — which reconciles rather than imports. This screen is the safety valve that lets the algorithm be conservative without being annoying.

**The draft is transient.** It is a row in `import_drafts` with a **45-minute TTL** (`expires_at` is in the preview): never ledger data, swept on the next preview, and deleted by the commit in the same unit of work. It lives in Postgres rather than process memory so the preview and the commit can be served by different instances; losing one to the timeout just means re-uploading the file. The client remembers an open draft so the user can resume it (`GET /imports/{batch_id}`).

---

## 10. Stage 8 — Commit

1. Generate **one `import_batch_id`** (UUID) for the run.
2. Insert NEW and user-confirmed rows, each carrying: `import_batch_id`, `external_id`, `fingerprint`, `original_description`, resolved `payee_id`, chosen `category_id`, `status`.
3. Skip rows marked duplicate/skip.
4. **Reconcile "match to existing" rows** (§6.4): instead of inserting, copy the incoming `external_id` + `original_description` onto the matched stored row, set it `RECONCILED`, and drop the incoming row. (These reconciled rows are *not* stamped with this `import_batch_id`, since the original manual row predates the import — see the undo note.)
5. Persist any auto-created payees, update learned default categories, and record aliases learned from payee corrections (§7).
6. Delete the draft. The commit row-locks it first, so a concurrent or replayed commit gets `404` instead of importing twice.

Balances aren't written — they re-derive from the new rows automatically (that's the whole point of the derived-balance design).

---

## 11. Stage 9 — Undo

Delete every transaction stamped with a given `import_batch_id` (cascading to their splits/tag links). Because balances are derived, the moment those rows vanish the balances are correct again — no recomputation of a stored balance to get wrong. Auto-created payees can be left (harmless) or garbage-collected if now unreferenced.

**Reconciliations (§6.4) are not reverted by undo**: an enriched manual row keeps the bank `external_id` and the `RECONCILED` status it gained (it was never a batch-stamped row, and deleting the user's manual entry would be wrong). The only consequence is that a re-import matches it on `external_id`, which is correct, since it *is* that transaction. Recording the pre-reconcile state for full reversibility is not built.

---

## 12. Decisions & edge cases

- **Imported status:** always **CLEARED** (the bank already posted them). As built, an OFX PENDING marker is *not* honoured — `TRNTYPE` is ignored entirely.
- **Row defaults at commit:** a row the client says nothing about follows its classification — `NEW` and `NEEDS_REVIEW` import, `DUPLICATE` skips. Silence never destroys data.
- **Type from sign:** `amount > 0` → `INCOME`, otherwise `EXPENSE`. Imported expenses may land **uncategorised** (the `category_id`-required rule applies to manual entry, not import), which is what makes a fast "import now, categorise later" pass possible.
- **Transfers on import are not auto-detected.** A transfer shows up as an outflow in one account's file and an inflow in another's; auto-pairing them across imports is genuinely hard and error-prone. They import as income and expense; the user creates the transfer by hand.
- **Date window for dedup:** the stored-transaction scan is bounded to the file's date range ± `FUZZY_DATE_WINDOW_DAYS`, so imports stay fast on large ledgers.
- **Dedup sensitivity** (±3 days) is a constant; expose it as a setting only if users ask.
- **Splits & imports:** imported rows land single-category; splitting is a post-import manual action.
- **Schedules & imports:** when the import brings in a bill a schedule was going to post, skip that occurrence ([automation.md §2.2](automation.md#22-skipping-an-occurrence)) so it isn't counted twice.

---

## 13. Acceptance tests — all covered

These live in `tests/unit/test_import_dedup.py`, `tests/unit/test_import_parsing.py` and `tests/integration/test_imports.py`:

- [x] Importing file X, then importing X again → second run reports **0 new**, all duplicate.
- [x] A file with two identical same-day same-amount rows, none stored → **both NEW**; re-importing that file → **both duplicate**.
- [x] An OFX bank that reuses a FITID for a different transaction → not silently merged (the Tier-1 fingerprint guard, §6.1).
- [x] A French CSV with `31/12/2026` and `1 234,56` parses to the right date and `123456` centimes.
- [x] A Latin-1 encoded file keeps its accents intact through to `original_description`.
- [x] Undoing an import returns every affected account balance to its exact pre-import value.
- [x] A partial overlap file (some rows already stored, some new) → only the genuinely new rows import.
- [x] A **hand-entered** transaction, then an import containing the same amount on a near date with a *different* (bank) description → the import row is flagged **NEEDS_REVIEW** against the manual one (not NEW, not silently merged).
- [x] Confirming that match **reconciles**: the manual row gains the bank `external_id` + `original_description`, becomes `RECONCILED`, no duplicate is inserted, and the account balance is unchanged.
- [x] **Re-importing** that same file afterwards → the reconciled row matches on `external_id` (Tier 1) and is a clean duplicate, not flagged again.

Additionally covered by the parser tests: spec-violating OFX falls back to the lenient scan; column auto-detection across bank header dialects; a mapping that doesn't match the file fails loudly.
