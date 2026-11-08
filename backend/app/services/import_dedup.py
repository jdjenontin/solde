"""Stage 4 of the import pipeline (`docs/import.md` §6): classify
each parsed row as NEW / DUPLICATE / NEEDS_REVIEW against already-stored
transactions, using the doc's two evidence tiers plus a fuzzy fallback.
Never a silent duplicate — anything short of strong evidence goes to review.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date as date_type
from datetime import timedelta
from typing import Literal
from uuid import UUID

from sqlmodel import Session

from app.models.transaction import Transaction
from app.models.user import User
from app.repositories.transactions import TransactionRepository
from app.services.import_parsing import RawTxn, fingerprint, normalise

FUZZY_DATE_WINDOW_DAYS = 3

Classification = Literal["NEW", "DUPLICATE", "NEEDS_REVIEW"]
#: Why a row was classified as it was — what the preview shows next to it.
#: EXTERNAL_ID / FINGERPRINT: matches a stored transaction (by FITID, by
#: content); FUZZY: a near match to review; REPEATED_IN_FILE: a NEW row whose
#: twin appears earlier in this very file (two real same-day purchases).
Reason = Literal["EXTERNAL_ID", "FINGERPRINT", "FUZZY", "REPEATED_IN_FILE"]


@dataclass
class ClassifiedRow:
    row_id: str
    date: date_type
    amount: int
    raw_description: str
    external_id: str | None
    normalised_desc: str
    payee_candidate: str
    fingerprint: str
    classification: Classification
    matched_transaction_id: UUID | None
    reason: Reason | None = None
    # filled in afterwards by `imports.py` (payee/category suggestion)
    suggested_payee_id: UUID | None = None
    suggested_payee_name: str | None = None
    suggested_category_id: UUID | None = None
    # RULE-1/2: what the first matching rule wants done with this row. Applied
    # before the preview so the user reviews the *result* of their rules.
    suggested_tag_ids: list[UUID] = field(default_factory=list)
    excluded_by_rule: bool = False
    matched_rule_id: UUID | None = None
    #: Where `suggested_category_id` came from: RULE, or PAYEE (its learned default).
    category_source: Literal["RULE", "PAYEE"] | None = None


def _token_overlap(a: str, b: str) -> float:
    tokens_a, tokens_b = set(a.split()), set(b.split())
    if not tokens_a or not tokens_b:
        return 0.0
    return len(tokens_a & tokens_b) / len(tokens_a | tokens_b)


def _fuzzy_candidate(
    *,
    row_date: date_type,
    amount: int,
    normalised_desc: str,
    stored: list[Transaction],
    already_matched: set[UUID],
) -> Transaction | None:
    """Same amount + date within the fuzzy window is enough to flag
    NEEDS_REVIEW on its own (doc §6.3/§6.4) — a hand-entered row's free-text
    description ("Dinner with Marie") won't share tokens with its bank
    equivalent ("CB LE BISTROT 4412"), so description similarity can only be
    a *tie-breaker* among several same-amount/date candidates, never a
    required gate. Fuzzy evidence is never strong enough to auto-merge
    (that's the caller's job to enforce) — only to surface for review."""
    best: Transaction | None = None
    best_score = -1.0
    for txn in stored:
        if txn.id in already_matched or txn.amount != amount:
            continue
        if abs((txn.date - row_date).days) > FUZZY_DATE_WINDOW_DAYS:
            continue
        stored_norm, _ = normalise(txn.original_description or txn.description or "")
        score = _token_overlap(normalised_desc, stored_norm)
        if score > best_score:
            best, best_score = txn, score
    return best


def classify_rows(
    session: Session, user: User, account_id: UUID, rows: list[RawTxn]
) -> list[ClassifiedRow]:
    """Fetches the bounded window of stored transactions (doc §12) and
    delegates to `_classify`, the pure/DB-free algorithm (doc §6)."""
    if not rows:
        return []

    margin = timedelta(days=FUZZY_DATE_WINDOW_DAYS)
    date_from = min(r.date for r in rows) - margin
    date_to = max(r.date for r in rows) + margin
    stored = TransactionRepository(session).list_for_dedup(user.id, account_id, date_from, date_to)
    return _classify(account_id, rows, stored)


def _classify(
    account_id: UUID, rows: list[RawTxn], stored: list[Transaction]
) -> list[ClassifiedRow]:
    stored_by_external_id = {t.external_id: t for t in stored if t.external_id}
    stored_by_fingerprint: dict[str, list[Transaction]] = defaultdict(list)
    for t in stored:
        if t.fingerprint:
            stored_by_fingerprint[t.fingerprint].append(t)

    seen_in_file: dict[str, int] = defaultdict(int)
    matched_ids: set[UUID] = set()
    classified: list[ClassifiedRow] = []

    for row in sorted(rows, key=lambda r: r.date):
        normalised_desc, payee_candidate = normalise(row.raw_description)
        fp = fingerprint(account_id, row.date.isoformat(), row.amount, normalised_desc)

        # Tier 1 — stable external id (OFX FITID). "Usually reliable, not
        # guaranteed" (doc §4.1): a bank that reissues a FITID for a
        # genuinely different transaction (different date/amount/desc) must
        # not be silently merged, so the fingerprint is required to agree
        # too — otherwise fall through to the fingerprint/fuzzy tiers, which
        # judge the row on its actual content instead of a stale FITID.
        stored_match = stored_by_external_id.get(row.external_id) if row.external_id else None
        if stored_match is not None and stored_match.fingerprint != fp:
            stored_match = None
        if stored_match is not None:
            matched_ids.add(stored_match.id)
            classified.append(
                ClassifiedRow(
                    row_id=row.row_id,
                    date=row.date,
                    amount=row.amount,
                    raw_description=row.raw_description,
                    external_id=row.external_id,
                    normalised_desc=normalised_desc,
                    payee_candidate=payee_candidate,
                    fingerprint=fp,
                    classification="DUPLICATE",
                    matched_transaction_id=stored_match.id,
                    reason="EXTERNAL_ID",
                )
            )
            continue

        # Tier 2 — fingerprint, multiset matching (occurrence counts, not
        # mere existence): pair this occurrence with a still-unmatched
        # stored occurrence of the same fingerprint, if one remains.
        occurrences = stored_by_fingerprint.get(fp, [])
        if seen_in_file[fp] < len(occurrences):
            matched = occurrences[seen_in_file[fp]]
            matched_ids.add(matched.id)
            seen_in_file[fp] += 1
            classified.append(
                ClassifiedRow(
                    row_id=row.row_id,
                    date=row.date,
                    amount=row.amount,
                    raw_description=row.raw_description,
                    external_id=row.external_id,
                    normalised_desc=normalised_desc,
                    payee_candidate=payee_candidate,
                    fingerprint=fp,
                    classification="DUPLICATE",
                    matched_transaction_id=matched.id,
                    reason="FINGERPRINT",
                )
            )
            continue
        seen_in_file[fp] += 1

        # Tier 3 — fuzzy near-match -> review, never auto-drop.
        candidate = _fuzzy_candidate(
            row_date=row.date,
            amount=row.amount,
            normalised_desc=normalised_desc,
            stored=stored,
            already_matched=matched_ids,
        )
        if candidate is not None:
            matched_ids.add(candidate.id)
            classified.append(
                ClassifiedRow(
                    row_id=row.row_id,
                    date=row.date,
                    amount=row.amount,
                    raw_description=row.raw_description,
                    external_id=row.external_id,
                    normalised_desc=normalised_desc,
                    payee_candidate=payee_candidate,
                    fingerprint=fp,
                    classification="NEEDS_REVIEW",
                    matched_transaction_id=candidate.id,
                    reason="FUZZY",
                )
            )
        else:
            classified.append(
                ClassifiedRow(
                    row_id=row.row_id,
                    date=row.date,
                    amount=row.amount,
                    raw_description=row.raw_description,
                    external_id=row.external_id,
                    normalised_desc=normalised_desc,
                    payee_candidate=payee_candidate,
                    fingerprint=fp,
                    classification="NEW",
                    matched_transaction_id=None,
                    reason="REPEATED_IN_FILE" if seen_in_file[fp] > 1 else None,
                )
            )

    # Restore original file order (we sorted by date for tier-2 pairing).
    order = {row.row_id: i for i, row in enumerate(rows)}
    classified.sort(key=lambda c: order[c.row_id])
    return classified
