from datetime import date
from uuid import UUID, uuid4

import pytest

from app.core.errors import UnprocessableError
from app.models.enums import TransactionType
from app.models.transaction import Transaction
from app.schemas.transactions import TransactionSplitIn
from app.services.transactions import (
    SplitSumMismatchError,
    _decode_cursor,
    _encode_cursor,
    _validate_splits,
    validate_amount_sign,
)


class TestValidateSplits:
    def test_accepts_splits_summing_to_amount(self) -> None:
        category_id = uuid4()
        splits = [
            TransactionSplitIn(category_id=category_id, amount=-4000),
            TransactionSplitIn(category_id=category_id, amount=-1678),
        ]
        _validate_splits(-5678, splits)  # does not raise

    def test_rejects_splits_not_summing_to_amount(self) -> None:
        category_id = uuid4()
        splits = [TransactionSplitIn(category_id=category_id, amount=-4000)]
        with pytest.raises(SplitSumMismatchError) as excinfo:
            _validate_splits(-5678, splits)
        assert excinfo.value.code == "SPLIT_SUM_MISMATCH"
        assert excinfo.value.details == {"splits_total": -4000, "amount": -5678}

    def test_rejects_empty_splits(self) -> None:
        with pytest.raises(UnprocessableError):
            _validate_splits(-5000, [])


class TestValidateAmountSign:
    def test_income_must_be_positive(self) -> None:
        validate_amount_sign(TransactionType.INCOME, 1000)
        with pytest.raises(UnprocessableError):
            validate_amount_sign(TransactionType.INCOME, -1000)

    def test_expense_must_be_negative(self) -> None:
        validate_amount_sign(TransactionType.EXPENSE, -1000)
        with pytest.raises(UnprocessableError):
            validate_amount_sign(TransactionType.EXPENSE, 1000)

    def test_rejects_zero_amount(self) -> None:
        with pytest.raises(UnprocessableError):
            validate_amount_sign(TransactionType.EXPENSE, 0)


class TestCursor:
    def test_round_trips(self) -> None:
        txn = Transaction(
            id=UUID("12345678-1234-5678-1234-567812345678"),
            user_id=uuid4(),
            account_id=uuid4(),
            date=date(2026, 3, 12),
            amount=-1000,
            type=TransactionType.EXPENSE,
        )
        cursor = _encode_cursor(txn)
        assert _decode_cursor(cursor) == (txn.date, txn.id)
