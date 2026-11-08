"""GOAL-8 — debt payoff strategies, pure arithmetic."""

from datetime import date
from decimal import Decimal

import pytest

from app.core.loans import Debt, LoanNeverAmortisesError, amortisation, payoff_plan

CAR = Debt("car", outstanding=300_000, annual_rate_percent=Decimal("6.0"), monthly_payment=15_000)
CARD = Debt("card", outstanding=80_000, annual_rate_percent=Decimal("19.9"), monthly_payment=4_000)
STUDY = Debt("study", outstanding=50_000, annual_rate_percent=Decimal("1.0"), monthly_payment=2_000)
DEBTS = [CAR, CARD, STUDY]


def test_snowball_attacks_the_smallest_balance_avalanche_the_highest_rate() -> None:
    snowball = {o.key: o.order for o in payoff_plan(DEBTS, strategy="snowball").debts}
    avalanche = {o.key: o.order for o in payoff_plan(DEBTS, strategy="avalanche").debts}
    assert snowball == {"study": 1, "card": 2, "car": 3}
    assert avalanche == {"card": 1, "car": 2, "study": 3}


def test_without_extra_each_loan_runs_its_own_schedule_until_the_first_clears() -> None:
    """No pool and no roll-over yet: the first loan to finish does so exactly
    on its contractual schedule, as `amortisation()` computes it alone."""
    alone = {
        d.key: amortisation(
            outstanding=d.outstanding,
            annual_rate_percent=d.annual_rate_percent,
            monthly_payment=d.monthly_payment,
            first_payment_date=date(2026, 1, 1),
        )
        for d in DEBTS
    }
    first_key = min(alone, key=lambda k: alone[k].payments_remaining)
    plan = {o.key: o for o in payoff_plan(DEBTS, strategy="avalanche").debts}
    assert plan[first_key].payments == alone[first_key].payments_remaining
    assert plan[first_key].interest_total == alone[first_key].remaining_interest
    # The others finish sooner than alone: the cleared échéance rolls over.
    for key, projection in alone.items():
        assert plan[key].payments <= projection.payments_remaining


def test_extra_rolls_over_to_the_next_loan_and_shortens_the_plan() -> None:
    base = payoff_plan(DEBTS, strategy="avalanche")
    boosted = payoff_plan(DEBTS, strategy="avalanche", extra=10_000)
    assert boosted.payments < base.payments
    assert boosted.interest_total < base.interest_total
    by_key = {o.key: o.payments for o in boosted.debts}
    # The focus loan clears first, then the pool moves on to the next one.
    assert by_key["card"] < by_key["car"]


def test_avalanche_never_costs_more_interest_than_snowball() -> None:
    for extra in (0, 5_000, 20_000):
        avalanche = payoff_plan(DEBTS, strategy="avalanche", extra=extra)
        snowball = payoff_plan(DEBTS, strategy="snowball", extra=extra)
        assert avalanche.interest_total <= snowball.interest_total


def test_both_strategies_repay_the_same_principal() -> None:
    a = payoff_plan(DEBTS, strategy="avalanche", extra=7_500)
    s = payoff_plan(DEBTS, strategy="snowball", extra=7_500)
    assert a.principal_total == s.principal_total == sum(d.outstanding for d in DEBTS)


def test_a_payment_below_the_interest_never_ends() -> None:
    stuck = Debt(
        "stuck", outstanding=1_000_000, annual_rate_percent=Decimal(12), monthly_payment=5_000
    )
    with pytest.raises(LoanNeverAmortisesError):
        payoff_plan([stuck], strategy="snowball")
    # …unless the extra makes up the difference.
    assert payoff_plan([stuck], strategy="snowball", extra=20_000).payments > 0


def test_no_debt_no_plan() -> None:
    plan = payoff_plan([], strategy="snowball", extra=1_000)
    assert (plan.payments, plan.interest_total, plan.debts) == (0, 0, [])
