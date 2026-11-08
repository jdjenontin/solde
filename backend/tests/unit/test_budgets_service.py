from datetime import UTC, date, datetime
from uuid import uuid4

import pytest

from app.core.errors import UnprocessableError
from app.models.category import Category
from app.models.enums import CategoryType
from app.services.budgets import _available, build_category_rows, month_of, parse_month

USER_ID = uuid4()


def _category(*, rollover_enabled: bool) -> Category:
    return Category(
        id=uuid4(),
        user_id=USER_ID,
        name="Groceries",
        type=CategoryType.EXPENSE,
        rollover_enabled=rollover_enabled,
    )


class TestAvailableNoRollover:
    def test_before_first_budgeted_month_is_zero(self) -> None:
        category = _category(rollover_enabled=False)
        assert _available(category, date(2026, 1, 1), {}, {}) == 0

    def test_uses_only_this_months_figures(self) -> None:
        category = _category(rollover_enabled=False)
        allocations = {(category.id, date(2026, 3, 1)): 40000, (category.id, date(2026, 2, 1)): 99999}
        activity = {(category.id, date(2026, 3, 1)): -15000}
        assert _available(category, date(2026, 3, 1), allocations, activity) == 25000

    def test_leftover_does_not_carry(self) -> None:
        # Doc §9: rollover-OFF leftover -> next month starts at 0.
        category = _category(rollover_enabled=False)
        allocations = {(category.id, date(2026, 3, 1)): 20000}
        activity = {(category.id, date(2026, 3, 1)): -15000}
        assert _available(category, date(2026, 4, 1), allocations, activity) == 0


class TestAvailableRollover:
    def test_worked_example_march_and_april(self) -> None:
        # docs/budget.md §6, Groceries (rollover ON).
        category = _category(rollover_enabled=True)
        march, april = date(2026, 3, 1), date(2026, 4, 1)
        allocations = {(category.id, march): 40000, (category.id, april): 40000}
        activity = {(category.id, march): -45000, (category.id, april): -38000}

        assert _available(category, march, allocations, activity) == -5000
        # March's overspend does NOT carry — April starts from a clean 0.
        assert _available(category, april, allocations, activity) == 2000

    def test_positive_leftover_carries_forward(self) -> None:
        category = _category(rollover_enabled=True)
        march, april = date(2026, 3, 1), date(2026, 4, 1)
        allocations = {(category.id, march): 20000}
        activity = {(category.id, march): -15000}
        # 5000 leftover in March; April has no allocation/activity of its own.
        assert _available(category, april, allocations, activity) == 5000

    def test_gap_months_are_skipped_without_changing_the_result(self) -> None:
        category = _category(rollover_enabled=True)
        jan = date(2026, 1, 1)
        allocations = {(category.id, jan): 20000}
        activity = {(category.id, jan): -15000}
        # No data at all for Feb/Mar/Apr — May should still see the 5000 carry.
        assert _available(category, date(2026, 5, 1), allocations, activity) == 5000

    def test_overspend_never_carries_even_with_rollover_on(self) -> None:
        category = _category(rollover_enabled=True)
        jan = date(2026, 1, 1)
        allocations = {(category.id, jan): 10000}
        activity = {(category.id, jan): -16000}
        assert _available(category, jan, allocations, activity) == -6000
        assert _available(category, date(2026, 2, 1), allocations, activity) == 0


class TestGroupRollups:
    """`build_category_rows` — doc §3.5: a group row reports its subtree
    (own + children) without any of it being stored."""

    def _tree(self) -> tuple[Category, Category, Category]:
        group = Category(id=uuid4(), user_id=USER_ID, name="Alimentation", type=CategoryType.EXPENSE)
        courses = Category(
            id=uuid4(), user_id=USER_ID, parent_id=group.id, name="Courses", type=CategoryType.EXPENSE
        )
        restaurants = Category(
            id=uuid4(), user_id=USER_ID, parent_id=group.id, name="Restaurants", type=CategoryType.EXPENSE
        )
        return group, courses, restaurants

    def test_group_row_sums_its_children(self) -> None:
        group, courses, restaurants = self._tree()
        rows = build_category_rows(
            [
                (group, 0, 0, 0),
                (courses, 40000, -35000, 5000),
                (restaurants, 20000, -25000, -5000),
            ]
        )
        by_id = {row.category_id: row for row in rows}

        assert by_id[group.id].rollup_assigned == 60000
        assert by_id[group.id].rollup_activity == -60000
        assert by_id[group.id].rollup_available == 0
        # The group's own figures stay untouched — nothing is written upward.
        assert by_id[group.id].assigned == 0

    def test_group_rollup_includes_its_own_allocation(self) -> None:
        group, courses, _ = self._tree()
        rows = build_category_rows([(group, 10000, -2000, 8000), (courses, 40000, -35000, 5000)])
        by_id = {row.category_id: row for row in rows}
        assert by_id[group.id].rollup_assigned == 50000
        assert by_id[group.id].rollup_activity == -37000
        assert by_id[group.id].rollup_available == 13000

    def test_leaf_rollup_equals_its_own_figures(self) -> None:
        _, courses, _ = self._tree()
        (row,) = build_category_rows([(courses, 40000, -35000, 5000)])
        assert (row.rollup_assigned, row.rollup_activity, row.rollup_available) == (40000, -35000, 5000)

    def test_standalone_category_rollup_equals_its_own_figures(self) -> None:
        standalone = Category(id=uuid4(), user_id=USER_ID, name="Divers", type=CategoryType.EXPENSE)
        (row,) = build_category_rows([(standalone, 1500, -500, 1000)])
        assert row.rollup_assigned == 1500
        assert row.rollup_available == 1000


class TestMonthOf:
    """The server's "current month" must agree with the browser's month
    stepper, which reads local time — otherwise, in the hours between local
    and UTC midnight on the 1st, the budget page assigns into a month that
    goal progress (evaluated at `current_month()`) doesn't look at yet."""

    def test_reads_the_month_in_the_configured_timezone(self) -> None:
        # 2026-07-31 22:07 UTC is already 2026-08-01 in Paris.
        moment = datetime(2026, 7, 31, 22, 7, tzinfo=UTC)
        assert month_of(moment, "Europe/Paris") == date(2026, 8, 1)
        assert month_of(moment, "UTC") == date(2026, 7, 1)

    def test_handles_timezones_behind_utc(self) -> None:
        # 2026-08-01 03:00 UTC is still 2026-07-31 in New York.
        moment = datetime(2026, 8, 1, 3, 0, tzinfo=UTC)
        assert month_of(moment, "America/New_York") == date(2026, 7, 1)
        assert month_of(moment, "UTC") == date(2026, 8, 1)

    def test_mid_month_is_unaffected(self) -> None:
        moment = datetime(2026, 8, 15, 12, 0, tzinfo=UTC)
        assert month_of(moment, "Europe/Paris") == month_of(moment, "UTC") == date(2026, 8, 1)


class TestParseMonth:
    def test_parses_valid_month(self) -> None:
        assert parse_month("2026-03") == date(2026, 3, 1)

    @pytest.mark.parametrize("value", ["2026-3", "2026/03", "not-a-month", "2026-13", "2026-00", ""])
    def test_rejects_invalid_month(self, value: str) -> None:
        with pytest.raises(UnprocessableError):
            parse_month(value)
