"""REC — RRULE expansion. Pure date logic, no database."""

from datetime import date

import pytest

from app.core.errors import UnprocessableError
from app.services.recurrence import (
    describe,
    next_occurrence_after,
    occurrences_between,
)

MONTHLY_1ST = "RRULE:FREQ=MONTHLY;BYMONTHDAY=1"


class TestOccurrencesBetween:
    def test_monthly_series(self) -> None:
        assert occurrences_between(
            MONTHLY_1ST, date(2026, 1, 1), start=date(2026, 1, 1), end=date(2026, 4, 30)
        ) == [date(2026, 1, 1), date(2026, 2, 1), date(2026, 3, 1), date(2026, 4, 1)]

    def test_window_is_inclusive_at_both_ends(self) -> None:
        assert occurrences_between(
            MONTHLY_1ST, date(2026, 1, 1), start=date(2026, 2, 1), end=date(2026, 3, 1)
        ) == [date(2026, 2, 1), date(2026, 3, 1)]

    def test_nothing_before_dtstart(self) -> None:
        assert (
            occurrences_between(
                MONTHLY_1ST, date(2026, 6, 1), start=date(2026, 1, 1), end=date(2026, 5, 31)
            )
            == []
        )

    def test_inverted_window_is_empty(self) -> None:
        assert (
            occurrences_between(
                MONTHLY_1ST, date(2026, 1, 1), start=date(2026, 5, 1), end=date(2026, 1, 1)
            )
            == []
        )

    def test_the_31st_skips_short_months(self) -> None:
        """RFC 5545 behaviour, and the classic recurring-rent surprise: a rule
        pinned to the 31st simply has no occurrence in a 30-day month."""
        got = occurrences_between(
            "RRULE:FREQ=MONTHLY;BYMONTHDAY=31",
            date(2026, 1, 31),
            start=date(2026, 1, 1),
            end=date(2026, 6, 30),
        )
        assert got == [date(2026, 1, 31), date(2026, 3, 31), date(2026, 5, 31)]

    def test_last_day_of_month_never_skips(self) -> None:
        """`BYMONTHDAY=-1` is what a user who says "the end of the month"
        actually means — every month, however long."""
        got = occurrences_between(
            "RRULE:FREQ=MONTHLY;BYMONTHDAY=-1",
            date(2026, 1, 31),
            start=date(2026, 1, 1),
            end=date(2026, 4, 30),
        )
        assert got == [date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31), date(2026, 4, 30)]

    def test_leap_day(self) -> None:
        got = occurrences_between(
            "RRULE:FREQ=MONTHLY;BYMONTHDAY=-1",
            date(2028, 1, 31),
            start=date(2028, 2, 1),
            end=date(2028, 2, 29),
        )
        assert got == [date(2028, 2, 29)]

    def test_count_bounded_rule_stops(self) -> None:
        got = occurrences_between(
            "RRULE:FREQ=WEEKLY;COUNT=3",
            date(2026, 3, 2),
            start=date(2026, 1, 1),
            end=date(2026, 12, 31),
        )
        assert got == [date(2026, 3, 2), date(2026, 3, 9), date(2026, 3, 16)]

    def test_until_bounded_rule_stops(self) -> None:
        got = occurrences_between(
            "RRULE:FREQ=MONTHLY;BYMONTHDAY=1;UNTIL=20260401T000000Z",
            date(2026, 1, 1),
            start=date(2026, 1, 1),
            end=date(2026, 12, 31),
        )
        assert got == [date(2026, 1, 1), date(2026, 2, 1), date(2026, 3, 1), date(2026, 4, 1)]

    def test_open_ended_daily_rule_is_capped(self) -> None:
        """An unbounded rule must not expand unbounded work."""
        got = occurrences_between(
            "RRULE:FREQ=DAILY",
            date(2026, 1, 1),
            start=date(2026, 1, 1),
            end=date(2036, 1, 1),
            limit=10,
        )
        assert len(got) == 10

    def test_expansion_is_timezone_independent(self) -> None:
        """A date-only recurrence must not shift across a day boundary because
        of where the server happens to be."""
        rule = "RRULE:FREQ=MONTHLY;BYMONTHDAY=1"
        assert occurrences_between(
            rule, date(2026, 3, 1), start=date(2026, 3, 1), end=date(2026, 3, 1)
        ) == [date(2026, 3, 1)]


class TestNextOccurrenceAfter:
    def test_first_occurrence_is_dtstart_itself(self) -> None:
        assert next_occurrence_after(MONTHLY_1ST, date(2026, 1, 1), None) == date(2026, 1, 1)

    def test_strictly_after(self) -> None:
        assert next_occurrence_after(MONTHLY_1ST, date(2026, 1, 1), date(2026, 1, 1)) == date(
            2026, 2, 1
        )

    def test_exhausted_recurrence_returns_none(self) -> None:
        rule = "RRULE:FREQ=MONTHLY;BYMONTHDAY=1;COUNT=2"
        assert next_occurrence_after(rule, date(2026, 1, 1), date(2026, 2, 1)) is None


class TestValidation:
    def test_empty_rule_is_rejected(self) -> None:
        with pytest.raises(UnprocessableError):
            next_occurrence_after("   ", date(2026, 1, 1), None)

    def test_garbage_rule_is_rejected(self) -> None:
        with pytest.raises(UnprocessableError):
            next_occurrence_after("FREQ=NEVER", date(2026, 1, 1), None)

    def test_embedded_dtstart_is_rejected(self) -> None:
        """Two sources of truth for the start date is one too many."""
        with pytest.raises(UnprocessableError):
            next_occurrence_after(
                "DTSTART:20260101T000000Z\nRRULE:FREQ=MONTHLY", date(2026, 6, 1), None
            )


class TestDescribe:
    @pytest.mark.parametrize(
        ("rule", "expected"),
        [
            ("RRULE:FREQ=MONTHLY;BYMONTHDAY=1", "Tous les mois"),
            ("RRULE:FREQ=WEEKLY", "Toutes les semaines"),
            ("RRULE:FREQ=WEEKLY;INTERVAL=2", "Toutes les 2 semaines"),
            ("RRULE:FREQ=DAILY", "Tous les jours"),
            ("RRULE:FREQ=YEARLY", "Tous les ans"),
        ],
    )
    def test_common_shapes(self, rule: str, expected: str) -> None:
        assert describe(rule) == expected

    def test_unknown_shape_falls_back_to_the_rule(self) -> None:
        assert describe("RRULE:FREQ=HOURLY") == "RRULE:FREQ=HOURLY"
