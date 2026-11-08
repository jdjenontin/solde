"""ACC-8 — amortisation arithmetic, no DB."""

from datetime import date
from decimal import Decimal

import pytest

from app.core.loans import (
    LoanNeverAmortisesError,
    add_months,
    amortisation,
    monthly_interest,
    next_payment_date,
)


class TestKnownAnswer:
    """150 000 € at 4,5 % over 240 months → 948,99 €/month (the textbook
    French example)."""

    def test_schedule_matches_the_tableau(self) -> None:
        projection = amortisation(
            outstanding=15_000_000,
            annual_rate_percent=Decimal("4.500"),
            monthly_payment=94_899,
            first_payment_date=date(2026, 10, 5),
        )

        first = projection.schedule[0]
        assert first.interest == 56_250  # 15 000 000 × 0,00375
        assert first.principal == 94_899 - 56_250
        assert first.balance_after == 15_000_000 - 38_649
        assert projection.payments_remaining in (240, 241)  # rounding decides the tail
        assert sum(p.principal for p in projection.schedule) == 15_000_000
        assert 7_770_000 <= projection.remaining_interest <= 7_780_000
        assert projection.payoff_date == projection.schedule[-1].date
        assert projection.schedule[-1].balance_after == 0

    def test_last_payment_is_truncated(self) -> None:
        projection = amortisation(
            outstanding=100_000,
            annual_rate_percent=Decimal(12),  # 1 % a month, round figures
            monthly_payment=30_000,
            first_payment_date=date(2026, 1, 31),
        )
        # 1000 → 71 000 → 41 710 → 12 127 → 0: the 4th payment is 12 127 + 121.
        assert [p.balance_after for p in projection.schedule] == [71_000, 41_710, 12_127, 0]
        last = projection.schedule[-1]
        assert last.interest == 121
        assert last.principal == 12_127
        assert last.payment == 12_248  # truncated below the 30 000 échéance
        # Month-end dates clamp instead of spilling into the next month.
        assert [p.date for p in projection.schedule] == [
            date(2026, 1, 31),
            date(2026, 2, 28),
            date(2026, 3, 31),
            date(2026, 4, 30),
        ]

    def test_zero_rate_loan(self) -> None:
        projection = amortisation(
            outstanding=100_000,
            annual_rate_percent=Decimal(0),
            monthly_payment=30_000,
            first_payment_date=date(2026, 1, 1),
        )
        assert projection.remaining_interest == 0
        assert projection.payments_remaining == 4
        assert projection.schedule[-1].payment == 10_000

    def test_valuation_shortens_the_remaining_schedule(self) -> None:
        """The projection starts from the current balance; a lower balance
        (a valuation after an early repayment) means fewer payments."""
        full = amortisation(
            outstanding=15_000_000,
            annual_rate_percent=Decimal("4.5"),
            monthly_payment=94_899,
            first_payment_date=date(2026, 10, 5),
        )
        after_repayment = amortisation(
            outstanding=10_000_000,
            annual_rate_percent=Decimal("4.5"),
            monthly_payment=94_899,
            first_payment_date=date(2026, 10, 5),
        )
        assert after_repayment.payments_remaining < full.payments_remaining
        assert after_repayment.remaining_interest < full.remaining_interest
        assert after_repayment.payoff_date < full.payoff_date

    def test_nothing_outstanding(self) -> None:
        projection = amortisation(
            outstanding=0,
            annual_rate_percent=Decimal("4.5"),
            monthly_payment=1,
            first_payment_date=date(2026, 1, 1),
        )
        assert projection.payments_remaining == 0
        assert projection.payoff_date is None

    def test_payment_below_interest_is_refused(self) -> None:
        with pytest.raises(LoanNeverAmortisesError):
            amortisation(
                outstanding=15_000_000,
                annual_rate_percent=Decimal("4.5"),
                monthly_payment=56_250,
                first_payment_date=date(2026, 1, 1),
            )


class TestHelpers:
    def test_interest_rounds_half_up_to_the_centime(self) -> None:
        assert monthly_interest(100_001, Decimal("0.00375")) == 375  # 375.00375 → 375
        assert monthly_interest(133_334, Decimal("0.00375")) == 500  # 500.0025 → 500
        assert monthly_interest(133_400, Decimal("0.00375")) == 500  # 500.25 → 500
        assert monthly_interest(133_467, Decimal("0.00375")) == 501  # 500.50125 → 501

    def test_add_months_clamps(self) -> None:
        assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
        assert add_months(date(2028, 1, 31), 1) == date(2028, 2, 29)
        assert add_months(date(2026, 12, 15), 1) == date(2027, 1, 15)
        assert add_months(date(2026, 3, 31), 11) == date(2027, 2, 28)

    def test_next_payment_date_walks_from_the_start(self) -> None:
        assert next_payment_date(date(2020, 3, 5), date(2026, 9, 13)) == date(2026, 10, 5)
        assert next_payment_date(date(2020, 3, 20), date(2026, 9, 13)) == date(2026, 9, 20)
        assert next_payment_date(date(2020, 3, 13), date(2026, 9, 13)) == date(2026, 9, 13)
        assert next_payment_date(date(2027, 1, 1), date(2026, 9, 13)) == date(2027, 1, 1)
