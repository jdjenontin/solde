"""The pure parts of the foresight reads (DASH-10 / BUD-9 / REC-5).

No DB: rounding money and attributing a charge to a subscription are decisions,
not queries, and they should be pinned where they can be read.
"""

from datetime import date
from types import SimpleNamespace
from uuid import uuid4

from app.core.money import divide_centimes
from app.services.reports import _price_history


class TestDivideRound:
    def test_rounds_to_the_nearest_centime(self) -> None:
        assert divide_centimes(1000, 3) == 333
        assert divide_centimes(2000, 3) == 667

    def test_rounds_negatives_away_from_zero_like_positives(self) -> None:
        # `//` would give -334 here: spending is all negative, so a floor would
        # bias every average against the user.
        assert divide_centimes(-1000, 3) == -333
        assert divide_centimes(-2000, 3) == -667

    def test_a_half_goes_away_from_zero(self) -> None:
        assert divide_centimes(150, 100) == 2
        assert divide_centimes(-150, 100) == -2

    def test_no_parts_is_zero_rather_than_an_error(self) -> None:
        # A lookback window with no days is a real case (a brand-new instance);
        # it means "no rate", not a crash.
        assert divide_centimes(-5000, 0) == 0


def _schedule(schedule_id, payee_id=None):
    return SimpleNamespace(id=schedule_id, payee_id=payee_id)


class TestPriceHistory:
    def test_a_posted_occurrence_is_attributed_to_its_schedule(self) -> None:
        sid = uuid4()
        history = _price_history(
            [_schedule(sid)], [(sid, None, date(2026, 1, 1), -999)]
        )
        assert history[sid] == [(date(2026, 1, 1), -999)]

    def test_an_imported_charge_is_matched_by_payee(self) -> None:
        """The common real case: the bank's own copy of the debit arrives
        through the importer with a payee and no schedule link."""
        sid, payee = uuid4(), uuid4()
        history = _price_history(
            [_schedule(sid, payee)], [(None, payee, date(2026, 2, 1), -1099)]
        )
        assert history[sid] == [(date(2026, 2, 1), -1099)]

    def test_a_payee_shared_by_two_schedules_attributes_to_neither(self) -> None:
        """Ambiguous provenance is left out rather than charged to whichever
        schedule happened to be first."""
        first, second, payee = uuid4(), uuid4(), uuid4()
        history = _price_history(
            [_schedule(first, payee), _schedule(second, payee)],
            [(None, payee, date(2026, 2, 1), -1099)],
        )
        assert history == {}

    def test_another_schedules_occurrence_is_not_stolen_by_payee(self) -> None:
        mine, theirs, payee = uuid4(), uuid4(), uuid4()
        history = _price_history(
            [_schedule(mine, payee)], [(theirs, payee, date(2026, 2, 1), -1099)]
        )
        assert history == {}
