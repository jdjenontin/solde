"""REC-4 — recurrence detection. Pure pattern matching, no database.

The interesting tests here are the *rejections*: a detector that says yes too
easily turns the suggestions list into noise the user learns to ignore.
"""

from datetime import date, timedelta

from app.services.detection import MIN_OCCURRENCES, analyse

TODAY = date(2026, 8, 26)


def monthly_charges(
    count: int, *, day: int = 12, amount: int = -1349, first_month: int = 3, drift: int = 0
) -> list[tuple[date, int]]:
    """`count` monthly charges ending near today, optionally drifting a day
    later each time (weekends push a real debit around)."""
    return [
        (date(2026, first_month + index, day) + timedelta(days=index * drift), amount)
        for index in range(count)
    ]


class TestCadence:
    def test_monthly_series_is_detected(self) -> None:
        series = analyse(monthly_charges(6), today=TODAY)
        assert series is not None
        assert series.rrule == "RRULE:FREQ=MONTHLY;BYMONTHDAY=12"
        assert series.occurrences == 6
        assert series.cadence.occurrences_per_year == 12

    def test_next_expected_date_is_in_the_future(self) -> None:
        """The whole point of rule 2: a schedule created from a suggestion must
        not backfill occurrences the bank already recorded."""
        series = analyse(monthly_charges(6), today=TODAY)
        assert series is not None
        assert series.next_expected_date > TODAY
        assert series.next_expected_date == date(2026, 9, 12)

    def test_weekly_series(self) -> None:
        charges = [(date(2026, 7, 6) + timedelta(days=7 * i), -1200) for i in range(8)]
        series = analyse(charges, today=TODAY)
        assert series is not None
        assert series.rrule == "RRULE:FREQ=WEEKLY"
        assert series.cadence.occurrences_per_year == 52

    def test_fortnightly_series(self) -> None:
        charges = [(date(2026, 6, 1) + timedelta(days=14 * i), 210000) for i in range(7)]
        series = analyse(charges, today=TODAY)
        assert series is not None
        assert series.rrule == "RRULE:FREQ=WEEKLY;INTERVAL=2"

    def test_quarterly_series(self) -> None:
        charges = [(date(2025, 11, 15), -8900), (date(2026, 2, 15), -8900), (date(2026, 5, 16), -8900)]
        series = analyse(charges, today=TODAY)
        assert series is not None
        assert series.rrule == "RRULE:FREQ=MONTHLY;INTERVAL=3;BYMONTHDAY=15"

    def test_a_few_days_of_drift_is_still_monthly(self) -> None:
        series = analyse(monthly_charges(6, drift=1), today=TODAY)
        assert series is not None
        assert series.cadence.days == 30


class TestMonthEnd:
    def test_month_end_series_uses_bymonthday_minus_one(self) -> None:
        """`BYMONTHDAY=31` skips 30-day months outright (RFC 5545), so a bill
        debited at the end of the month has to be expressed as "the last day"."""
        charges = [
            (date(2026, 3, 31), -5000),
            (date(2026, 4, 30), -5000),
            (date(2026, 5, 31), -5000),
            (date(2026, 6, 30), -5000),
            (date(2026, 7, 31), -5000),
        ]
        series = analyse(charges, today=TODAY)
        assert series is not None
        assert series.rrule == "RRULE:FREQ=MONTHLY;BYMONTHDAY=-1"
        assert series.next_expected_date == date(2026, 8, 31)

    def test_a_day_past_the_28th_never_becomes_a_fixed_day(self) -> None:
        charges = monthly_charges(5, day=30, first_month=4)
        series = analyse(charges, today=TODAY)
        assert series is not None
        assert series.rrule.endswith("BYMONTHDAY=-1")


class TestAmount:
    def test_amount_is_the_latest_charge_not_an_average(self) -> None:
        """A subscription that raised its price will charge the new price next
        month — the mean of the two is a figure nobody was ever billed."""
        charges = monthly_charges(5)
        charges[-1] = (charges[-1][0], -1549)
        series = analyse(charges, today=TODAY)
        assert series is not None
        assert series.amount == -1549
        assert series.amount_varies is True

    def test_a_wandering_amount_is_not_a_subscription(self) -> None:
        """Weekly shopping at the same supermarket: regular in time, erratic in
        money. Suggesting it as a recurring charge would be wrong."""
        amounts = [-4210, -8790, -3105, -11250, -6640, -9320]
        charges = [
            (date(2026, 7, 6) + timedelta(days=7 * i), amount)
            for i, amount in enumerate(amounts)
        ]
        assert analyse(charges, today=TODAY) is None


class TestRejections:
    def test_two_occurrences_are_a_coincidence(self) -> None:
        assert analyse(monthly_charges(MIN_OCCURRENCES - 1), today=TODAY) is None

    def test_irregular_spacing_is_rejected(self) -> None:
        charges = [
            (date(2026, 3, 2), -2000),
            (date(2026, 3, 19), -2000),
            (date(2026, 5, 28), -2000),
            (date(2026, 6, 4), -2000),
            (date(2026, 8, 20), -2000),
        ]
        assert analyse(charges, today=TODAY) is None

    def test_a_gap_between_two_cadences_matches_neither(self) -> None:
        """~45 days: "roughly every six weeks" is not something to put in a
        calendar, and guessing monthly would post bills that never arrive."""
        charges = [(date(2026, 3, 1) + timedelta(days=45 * i), -3000) for i in range(5)]
        assert analyse(charges, today=TODAY) is None

    def test_a_cancelled_subscription_is_not_suggested(self) -> None:
        charges = monthly_charges(5, first_month=1)  # last charge in May
        assert analyse(charges, today=TODAY) is None

    def test_same_day_repeats_are_not_a_series(self) -> None:
        charges = [(date(2026, 8, 20), -1000)] * 4
        assert analyse(charges, today=TODAY) is None


class TestConfidence:
    def test_more_evidence_scores_higher(self) -> None:
        short = analyse(monthly_charges(3, first_month=6), today=TODAY)
        long = analyse(monthly_charges(6), today=TODAY)
        assert short is not None and long is not None
        assert long.confidence > short.confidence
        assert 0 <= short.confidence <= 1

    def test_a_perfectly_regular_identical_series_scores_top_marks(self) -> None:
        series = analyse(monthly_charges(8, first_month=1), today=TODAY)
        assert series is not None
        assert series.confidence == 1.0
