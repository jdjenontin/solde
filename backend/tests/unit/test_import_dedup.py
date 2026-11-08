from datetime import date
from uuid import uuid4

from app.models.enums import TransactionStatus, TransactionType
from app.models.transaction import Transaction
from app.services.import_dedup import _classify
from app.services.import_parsing import RawTxn, normalise
from app.services.import_parsing import fingerprint as compute_fingerprint

ACCOUNT_ID = uuid4()
USER_ID = uuid4()


def _stored(
    *,
    txn_date: date,
    amount: int,
    description: str,
    external_id: str | None = None,
    fingerprint: str | None = "AUTO",
) -> Transaction:
    """A stored transaction (manual or previously imported — every
    transaction now carries a `fingerprint`, doc §5). By default it's
    derived the same way the real create/commit paths do (`normalise` +
    `fingerprint` of its own date/amount/description) so tests exercise
    realistic tier-1/tier-2 interplay; pass an explicit value (including
    `None`) to override."""
    if fingerprint == "AUTO":
        normalised_desc, _ = normalise(description)
        fingerprint = compute_fingerprint(ACCOUNT_ID, txn_date.isoformat(), amount, normalised_desc)
    return Transaction(
        user_id=USER_ID,
        account_id=ACCOUNT_ID,
        date=txn_date,
        amount=amount,
        type=TransactionType.EXPENSE if amount < 0 else TransactionType.INCOME,
        status=TransactionStatus.CLEARED,
        original_description=description,
        external_id=external_id,
        fingerprint=fingerprint,
    )


def _row(*, row_id: str, txn_date: date, amount: int, desc: str, external_id: str | None = None) -> RawTxn:
    return RawTxn(date=txn_date, amount=amount, raw_description=desc, external_id=external_id, row_id=row_id)


class TestExternalIdTier:
    def test_reused_fitid_is_duplicate(self) -> None:
        stored = _stored(
            txn_date=date(2026, 3, 12), amount=-1234, description="CB LECLERC", external_id="FIT1"
        )
        row = _row(row_id="r0", txn_date=date(2026, 3, 12), amount=-1234, desc="CB LECLERC", external_id="FIT1")
        [result] = _classify(ACCOUNT_ID, [row], [stored])
        assert result.classification == "DUPLICATE"
        assert result.matched_transaction_id == stored.id

    def test_fitid_reused_for_unrelated_transaction_is_not_silently_merged(self) -> None:
        # Same FITID as a stored transaction, but a completely different
        # date/amount/description — some banks reissue FITIDs (doc §4.1).
        # The pipeline must not trust the FITID blindly; it falls through to
        # the fingerprint/fuzzy tiers, which correctly see no relationship
        # (different amount, outside the fuzzy window) and call it NEW.
        stored = _stored(
            txn_date=date(2026, 3, 1), amount=-500, description="CAFE", external_id="FIT1"
        )
        row = _row(
            row_id="r0", txn_date=date(2026, 3, 12), amount=-9999, desc="AUTRE COMMERCE", external_id="FIT1"
        )
        [result] = _classify(ACCOUNT_ID, [row], [stored])
        assert result.classification == "NEW"

    def test_fitid_reused_close_in_time_with_same_amount_is_needs_review(self) -> None:
        # A reused FITID whose amount happens to agree and falls inside the
        # fuzzy window must still go to review, not be auto-merged just
        # because the (untrustworthy) FITID matched.
        stored = _stored(
            txn_date=date(2026, 3, 1), amount=-1500, description="NETFLIX PARIS", external_id="FIT1"
        )
        row = _row(
            row_id="r0", txn_date=date(2026, 3, 3), amount=-1500, desc="NETFLIX PARIS", external_id="FIT1"
        )
        [result] = _classify(ACCOUNT_ID, [row], [stored])
        assert result.classification == "NEEDS_REVIEW"


class TestMultisetFingerprintTier:
    def test_one_stored_one_in_file_same_day_same_amount_is_duplicate(self) -> None:
        stored = _stored(txn_date=date(2026, 3, 12), amount=-300, description="CAFE DUPONT")
        row = _row(row_id="r0", txn_date=date(2026, 3, 12), amount=-300, desc="CAFE DUPONT")
        [result] = _classify(ACCOUNT_ID, [row], [stored])
        assert result.classification == "DUPLICATE"
        assert result.matched_transaction_id == stored.id

    def test_two_in_file_one_stored_first_is_duplicate_second_is_new(self) -> None:
        stored = _stored(txn_date=date(2026, 3, 12), amount=-300, description="CAFE DUPONT")
        rows = [
            _row(row_id="r0", txn_date=date(2026, 3, 12), amount=-300, desc="CAFE DUPONT"),
            _row(row_id="r1", txn_date=date(2026, 3, 12), amount=-300, desc="CAFE DUPONT"),
        ]
        results = _classify(ACCOUNT_ID, rows, [stored])
        by_row = {r.row_id: r for r in results}
        assert by_row["r0"].classification == "DUPLICATE"
        assert by_row["r1"].classification == "NEW"

    def test_two_identical_rows_none_stored_both_new_then_both_duplicate_on_reimport(self) -> None:
        rows = [
            _row(row_id="r0", txn_date=date(2026, 3, 12), amount=-300, desc="CAFE DUPONT"),
            _row(row_id="r1", txn_date=date(2026, 3, 12), amount=-300, desc="CAFE DUPONT"),
        ]
        first_pass = _classify(ACCOUNT_ID, rows, [])
        assert all(r.classification == "NEW" for r in first_pass)

        # Simulate having committed both, then re-importing the same file.
        stored = [
            _stored(
                txn_date=r.date, amount=r.amount, description=r.raw_description, fingerprint=r.fingerprint
            )
            for r in first_pass
        ]
        second_pass = _classify(ACCOUNT_ID, rows, stored)
        assert all(r.classification == "DUPLICATE" for r in second_pass)


class TestFuzzyTier:
    def test_surplus_row_near_match_is_needs_review_not_auto_duplicate(self) -> None:
        stored = _stored(txn_date=date(2026, 3, 10), amount=-1500, description="ABONNEMENT NETFLIX PARIS")
        # Different day (within window) and slightly different description
        # (volatile suffix would differ run-to-run) -> no exact fingerprint
        # match, but same amount + token overlap should flag for review.
        row = _row(
            row_id="r0", txn_date=date(2026, 3, 12), amount=-1500, desc="ABONNEMENT NETFLIX LYON"
        )
        [result] = _classify(ACCOUNT_ID, [row], [stored])
        assert result.classification == "NEEDS_REVIEW"
        assert result.matched_transaction_id == stored.id

    def test_no_candidate_within_window_is_new(self) -> None:
        stored = _stored(txn_date=date(2026, 1, 1), amount=-1500, description="ABONNEMENT NETFLIX PARIS")
        row = _row(row_id="r0", txn_date=date(2026, 3, 12), amount=-1500, desc="ABONNEMENT NETFLIX PARIS")
        [result] = _classify(ACCOUNT_ID, [row], [stored])
        assert result.classification == "NEW"

    def test_manual_entry_with_unrelated_description_still_flags_review(self) -> None:
        # The doc §6.4 motivating case: a hand-entered "Dinner with Marie"
        # shares zero tokens with the bank's "CB LE BISTROT 4412" — the
        # match must still surface as NEEDS_REVIEW (same amount, near date)
        # since description similarity is only a tie-breaker, never a gate,
        # or reconcile-on-import could never fire for its primary use case.
        stored = _stored(txn_date=date(2026, 3, 10), amount=-2000, description="Diner avec Marie")
        row = _row(row_id="r0", txn_date=date(2026, 3, 12), amount=-2000, desc="CB LE BISTROT 4412")
        [result] = _classify(ACCOUNT_ID, [row], [stored])
        assert result.classification == "NEEDS_REVIEW"
        assert result.matched_transaction_id == stored.id

    def test_never_auto_classifies_fuzzy_as_duplicate(self) -> None:
        stored = _stored(txn_date=date(2026, 3, 10), amount=-1500, description="ABONNEMENT NETFLIX PARIS")
        row = _row(row_id="r0", txn_date=date(2026, 3, 11), amount=-1500, desc="ABONNEMENT NETFLIX PARIS SUD")
        [result] = _classify(ACCOUNT_ID, [row], [stored])
        assert result.classification != "DUPLICATE"


class TestOrderPreservation:
    def test_output_preserves_input_row_order(self) -> None:
        rows = [
            _row(row_id="r0", txn_date=date(2026, 3, 12), amount=-300, desc="B"),
            _row(row_id="r1", txn_date=date(2026, 3, 1), amount=-100, desc="A"),
        ]
        results = _classify(ACCOUNT_ID, rows, [])
        assert [r.row_id for r in results] == ["r0", "r1"]
