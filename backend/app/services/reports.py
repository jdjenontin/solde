"""DASH-2 / DASH-3 — the two aggregate reads v2.0 adds.

v1 deliberately composed the dashboard client-side from resource reads; these
two are server-side because a ledger replay across a date range is real work
that shouldn't be reimplemented per client (`docs/reports.md` §1).
"""

from bisect import bisect_right
from collections import defaultdict
from datetime import date, timedelta
from uuid import UUID

from sqlmodel import Session

from app.core.errors import UnprocessableError
from app.core.money import divide_centimes
from app.models.account import Account
from app.models.enums import AccountType, CategoryType, TransactionType
from app.models.scheduled import ScheduledTransaction
from app.models.user import User
from app.repositories.accounts import AccountRepository
from app.repositories.budgets import BudgetRepository
from app.repositories.categories import CategoryRepository
from app.repositories.payees import PayeeRepository
from app.repositories.reports import ReportRepository
from app.repositories.schedules import ScheduleRepository
from app.repositories.valuations import ValuationRepository
from app.schemas.reports import (
    BudgetPerformanceRead,
    BudgetPerformanceRow,
    CashFlowPeriod,
    CashFlowRead,
    ForecastPoint,
    ForecastRead,
    NetWorthCompareRead,
    NetWorthCompareRow,
    NetWorthPoint,
    NetWorthRead,
    ReportInterval,
    SafeToSpendRead,
    SubscriptionRead,
    SubscriptionsRead,
    TrendGroup,
    TrendGroupBy,
    TrendsRead,
)
from app.services import accounts as accounts_service
from app.services import budgets as budgets_service
from app.services import recurrence
from app.services import schedules as schedules_service
from app.services.budgets import current_month, month_end, parse_month

# A guard, not a product limit: 10 years of monthly points is already more than
# any chart renders usefully, and it bounds the response size.
_MAX_PERIODS = 120
_DEFAULT_PERIODS = 12
# Daily net-worth points: five years is ~1 800 points, plenty for a chart.
_MAX_DAY_PERIODS = 60


def _shift_months(month: date, offset: int) -> date:
    index = month.year * 12 + (month.month - 1) + offset
    return date(index // 12, index % 12 + 1, 1)


def _months(date_from: date, date_to: date) -> list[date]:
    count = (date_to.year - date_from.year) * 12 + (date_to.month - date_from.month)
    return [_shift_months(date_from, offset) for offset in range(count + 1)]


def resolve_range(from_: str | None, to: str | None) -> tuple[date, date]:
    """`YYYY-MM` bounds, defaulting to the trailing 12 months ending this month."""
    end = parse_month(to) if to else current_month()
    start = parse_month(from_) if from_ else _shift_months(end, -(_DEFAULT_PERIODS - 1))

    if start > end:
        raise UnprocessableError("`from` must not be after `to`.")
    if len(_months(start, end)) > _MAX_PERIODS:
        raise UnprocessableError(f"Range too wide: at most {_MAX_PERIODS} months.")
    return start, end


def _label(month: date) -> str:
    return month.strftime("%Y-%m")


def cash_flow(
    session: Session, user: User, *, date_from: date, date_to: date
) -> CashFlowRead:
    totals = ReportRepository(session).monthly_totals_by_type(
        user.id, date_from=date_from, date_to=month_end(date_to)
    )

    periods = []
    for month in _months(date_from, date_to):
        # Split by `type`, not by sign: the service layer already guarantees
        # INCOME is positive and EXPENSE negative, and TRANSFER — your own money
        # moving between your own accounts — is neither, so it is simply not read.
        income = totals.get((month, TransactionType.INCOME), 0)
        expense = totals.get((month, TransactionType.EXPENSE), 0)
        periods.append(
            CashFlowPeriod(
                period=_label(month), income=income, expense=expense, net=income + expense
            )
        )

    return CashFlowRead(
        from_period=_label(date_from),
        to_period=_label(date_to),
        interval=ReportInterval.MONTH,
        periods=periods,
        total_income=sum(p.income for p in periods),
        total_expense=sum(p.expense for p in periods),
        total_net=sum(p.net for p in periods),
    )


class _AccountReplay:
    """The replay of one account. Balance at a cutoff t = opening_balance +
    Σ amount where date ≤ t; with valuations (ACC-7), V.value + Σ amount where
    V.date < date ≤ t, V being the latest valuation dated ≤ t. A prefix sum
    over the account's daily totals makes each point O(log n), so a daily
    series costs no more queries than a monthly one."""

    def __init__(self, account: Account, daily: list[tuple[date, int]], valuations: list) -> None:
        self._dates = [d for d, _ in daily]
        self._prefix: list[int] = []
        running = 0
        for _, amount in daily:
            running += amount
            self._prefix.append(running)
        self._opening = account.opening_balance
        self._opening_date = account.opening_date
        self._valuation_dates = [v.date for v in valuations]
        self._valuation_values = [v.value for v in valuations]

    def _ledger_through(self, day: date) -> int:
        index = bisect_right(self._dates, day)
        return self._prefix[index - 1] if index else 0

    def balance_at(self, cutoff: date) -> int:
        # An account contributes nothing before it existed, so a chart
        # starting earlier than the account doesn't show phantom money.
        if self._opening_date > cutoff:
            return 0
        index = bisect_right(self._valuation_dates, cutoff)
        if index == 0:
            return self._opening + self._ledger_through(cutoff)
        start = self._valuation_dates[index - 1]
        return self._valuation_values[index - 1] + (
            self._ledger_through(cutoff) - self._ledger_through(start)
        )


def _replays(session: Session, user: User, *, until: date) -> list[tuple[Account, _AccountReplay]]:
    """Every *active* account with its replay — archived accounts don't count
    toward net worth, the same rule the account cards apply. Three reads
    however many accounts or points."""
    accounts = AccountRepository(session).list(user.id, active=True)
    ids = [a.id for a in accounts]
    valuations = ValuationRepository(session).list_for_accounts(user.id, ids, until=until)
    daily = ReportRepository(session).daily_totals_for_accounts(user.id, ids, until=until)
    return [
        (a, _AccountReplay(a, daily.get(a.id, []), valuations.get(a.id, []))) for a in accounts
    ]


def _days(date_from: date, date_to: date) -> list[date]:
    return [date_from + timedelta(days=n) for n in range((date_to - date_from).days + 1)]


def net_worth(
    session: Session,
    user: User,
    *,
    date_from: date,
    date_to: date,
    interval: ReportInterval = ReportInterval.MONTH,
) -> NetWorthRead:
    if interval == ReportInterval.DAY:
        if len(_months(date_from, date_to)) > _MAX_DAY_PERIODS:
            raise UnprocessableError(
                f"Range too wide for daily points: at most {_MAX_DAY_PERIODS} months."
            )
        # A day that hasn't happened yet has nothing to say: stop at today.
        last = max(date_from, min(month_end(date_to), schedules_service.today()))
        cutoffs = [(day.isoformat(), day) for day in _days(date_from, last)]
    else:
        cutoffs = [(_label(month), month_end(month)) for month in _months(date_from, date_to)]

    replays = _replays(session, user, until=cutoffs[-1][1])

    points = []
    for period, cutoff in cutoffs:
        assets = 0
        liabilities = 0
        receivables = 0
        for account, replay in replays:
            balance = replay.balance_at(cutoff)
            if account.is_liability:
                liabilities += balance
            else:
                assets += balance
            if account.type == AccountType.RECEIVABLE:
                receivables += balance

        points.append(
            NetWorthPoint(
                period=period,
                as_of=cutoff,
                assets=assets,
                liabilities=liabilities,
                net_worth=assets + liabilities,
                receivables=receivables,
            )
        )

    return NetWorthRead(
        from_period=_label(date_from),
        to_period=_label(date_to),
        interval=interval,
        points=points,
    )


def compare_net_worth(
    session: Session, user: User, *, date_a: date, date_b: date
) -> NetWorthCompareRead:
    rows = []
    for account, replay in _replays(session, user, until=max(date_a, date_b)):
        balance_a = replay.balance_at(date_a)
        balance_b = replay.balance_at(date_b)
        rows.append(
            NetWorthCompareRow(
                account_id=account.id,
                name=account.name,
                type=account.type,
                balance_a=balance_a,
                balance_b=balance_b,
                delta=balance_b - balance_a,
            )
        )

    receivable_rows = [r for r in rows if r.type == AccountType.RECEIVABLE]
    return NetWorthCompareRead(
        date_a=date_a,
        date_b=date_b,
        net_worth_a=sum(r.balance_a for r in rows),
        net_worth_b=sum(r.balance_b for r in rows),
        receivables_a=sum(r.balance_a for r in receivable_rows),
        receivables_b=sum(r.balance_b for r in receivable_rows),
        rows=rows,
    )


# --- v2.1 foresight (DASH-10 / BUD-9 / REC-5) --------------------------------

# A projection is a planning horizon, not a prophecy: a year out, the modelled
# spending dominates and the number stops meaning anything.
FORECAST_DEFAULT_DAYS = 90
FORECAST_MAX_DAYS = 365

#: Complete months of history behind the everyday-spending rate. Three is long
#: enough to absorb one unusual month and short enough to follow a real change
#: in habits.
AVERAGE_LOOKBACK_MONTHS = 3

#: The window a subscription's annual cost is measured over.
YEAR_DAYS = 365


def resolve_until(until: date | None) -> date:
    """The projection horizon, defaulting to 90 days out."""
    start = schedules_service.today()
    horizon = until or start + timedelta(days=FORECAST_DEFAULT_DAYS)
    if horizon < start:
        raise UnprocessableError("`until` must not be in the past.")
    if (horizon - start).days > FORECAST_MAX_DAYS:
        raise UnprocessableError(
            f"`until` is too far out: at most {FORECAST_MAX_DAYS} days ahead."
        )
    return horizon


def _forecast_accounts(session: Session, user: User) -> list[Account]:
    """The pool the forecast and safe-to-spend both project.

    Exactly the set the budget engine calls on-budget — including a credit card,
    whose negative balance is money owed and therefore genuinely not spendable.
    Using the same set is what keeps safe-to-spend consistent with the
    conservation identity instead of being a second, disagreeing definition.
    """
    return AccountRepository(session).list(user.id, on_budget=True)


def _daily_spending_rate(
    session: Session, user: User, account_ids: list[UUID], *, as_of: date
) -> tuple[int, int]:
    """Everyday spending per day, as `(rate, months_of_history_used)`.

    Scheduled items are excluded (the projection already expands those from
    their recurrence), and so is income: projecting money that hasn't arrived
    is exactly how a forecast talks someone into an overdraft.

    Complete months only, so a half-finished current month doesn't halve the
    rate — with a fallback to the month in progress, because otherwise a fresh
    instance would forecast bills and nothing else for its first month.
    """
    repo = ReportRepository(session)
    this_month = date(as_of.year, as_of.month, 1)
    window_start = _shift_months(this_month, -AVERAGE_LOOKBACK_MONTHS)
    window_end = this_month - timedelta(days=1)

    total = repo.unscheduled_expense_total(
        user.id, account_ids, date_from=window_start, date_to=window_end
    )
    if total != 0:
        return divide_centimes(total, (window_end - window_start).days + 1), AVERAGE_LOOKBACK_MONTHS

    total = repo.unscheduled_expense_total(
        user.id, account_ids, date_from=this_month, date_to=as_of
    )
    if total == 0:
        return 0, 0
    return divide_centimes(total, (as_of - this_month).days + 1), 1


def safe_to_spend(session: Session, user: User, *, as_of: date | None = None) -> SafeToSpendRead:
    """BUD-9 — what is left for the rest of the budget month.

    Built on the budget's own figures rather than a parallel computation, so
    the headline number can never contradict the budget screen it sits next to.
    """
    now = as_of or schedules_service.today()
    month = date(now.year, now.month, 1)
    budget = budgets_service.get_month(session, user, month)
    period_end = month_end(month)

    on_budget_ids = {a.id for a in _forecast_accounts(session, user)}
    pending = [
        o
        for o in schedules_service.pending_occurrences(session, user, until=period_end)
        if o.account_id in on_budget_ids
    ]
    bills = sum(o.amount for o in pending if o.type == TransactionType.EXPENSE)
    income = sum(o.amount for o in pending if o.type == TransactionType.INCOME)

    # The identity, read straight off the budget: RTA + Σ available *is* the
    # on-budget balance (`docs/budget.md` §1).
    on_budget_balance = budget.ready_to_assign + budget.total_available
    safe = on_budget_balance + bills
    days_remaining = (period_end - now).days + 1

    return SafeToSpendRead(
        month=_label(month),
        as_of=now,
        days_remaining=days_remaining,
        on_budget_balance=on_budget_balance,
        ready_to_assign=budget.ready_to_assign,
        total_available=budget.total_available,
        upcoming_bills=bills,
        upcoming_income=income,
        safe_to_spend=safe,
        per_day=safe // days_remaining if safe > 0 else 0,
    )


def forecast(session: Session, user: User, *, until: date) -> ForecastRead:
    """DASH-10 — projected daily balances to `until`, plus safe-to-spend."""
    start = schedules_service.today()
    accounts = _forecast_accounts(session, user)
    account_ids = [a.id for a in accounts]

    figures = accounts_service.balances(session, user, accounts, as_of=start)
    starting_balance = sum(f["balance"] for f in figures.values())

    first_projected = start + timedelta(days=1)
    ledger = ReportRepository(session).daily_totals(
        user.id, account_ids, date_from=first_projected, date_to=until
    )

    scheduled: dict[date, int] = defaultdict(int)
    account_id_set = set(account_ids)
    for occurrence in schedules_service.pending_occurrences(session, user, until=until):
        if occurrence.account_id not in account_id_set:
            continue
        # An overdue bill hasn't been paid yet, so it still has to come out of
        # the balance: it lands on the first projected day rather than being
        # dropped for having a date in the past.
        scheduled[max(occurrence.date, first_projected)] += occurrence.amount

    rate, months_used = _daily_spending_rate(session, user, account_ids, as_of=start)

    # Day zero anchors the chart at today's real balance and carries no deltas —
    # today's actual spending is already in it.
    points = [
        ForecastPoint(
            date=start,
            scheduled_delta=0,
            ledger_delta=0,
            average_delta=0,
            balance=starting_balance,
        )
    ]
    balance = starting_balance
    for offset in range((until - start).days):
        day = first_projected + timedelta(days=offset)
        scheduled_delta = scheduled.get(day, 0)
        ledger_delta = ledger.get(day, 0)
        balance += scheduled_delta + ledger_delta + rate
        points.append(
            ForecastPoint(
                date=day,
                scheduled_delta=scheduled_delta,
                ledger_delta=ledger_delta,
                average_delta=rate,
                balance=balance,
            )
        )

    low_point = min(points, key=lambda p: p.balance)
    first_negative = next((p.date for p in points if p.balance < 0), None)

    return ForecastRead(
        as_of=start,
        until=until,
        starting_balance=starting_balance,
        ending_balance=points[-1].balance,
        points=points,
        scheduled_total=sum(p.scheduled_delta for p in points),
        ledger_total=sum(p.ledger_delta for p in points),
        average_total=sum(p.average_delta for p in points),
        average_daily_rate=rate,
        average_lookback_months=months_used,
        low_point=low_point,
        first_negative_date=first_negative,
        account_ids=account_ids,
        safe_to_spend=safe_to_spend(session, user, as_of=start),
    )


def _price_history(
    schedules: list[ScheduledTransaction],
    charges: list[tuple[UUID | None, UUID | None, date, int]],
) -> dict[UUID, list[tuple[date, int]]]:
    """Attribute each past charge to at most one subscription.

    A row posted from a schedule belongs to that schedule. A row that only
    carries a payee belongs to the schedule with that payee — unless two
    schedules share it, in which case there is no honest way to tell them apart
    and the row is left out rather than counted against the wrong one.
    """
    schedule_ids = {s.id for s in schedules}
    owners: dict[UUID, UUID | None] = {}
    for schedule in schedules:
        if schedule.payee_id is None:
            continue
        # None marks "claimed by more than one schedule".
        owners[schedule.payee_id] = None if schedule.payee_id in owners else schedule.id

    history: dict[UUID, list[tuple[date, int]]] = defaultdict(list)
    for scheduled_id, payee_id, charge_date, amount in charges:
        if scheduled_id is not None:
            if scheduled_id in schedule_ids:
                history[scheduled_id].append((charge_date, amount))
            continue
        owner = owners.get(payee_id) if payee_id is not None else None
        if owner is not None:
            history[owner].append((charge_date, amount))
    return history


def subscriptions(session: Session, user: User) -> SubscriptionsRead:
    """REC-5 — every declared recurring charge, normalised to a monthly cost."""
    now = schedules_service.today()
    schedules = [
        s
        for s in ScheduleRepository(session).list(user.id)
        if s.type == TransactionType.EXPENSE
    ]
    history = _price_history(
        schedules,
        ReportRepository(session).recurring_charges(
            user.id,
            schedule_ids=[s.id for s in schedules],
            payee_ids=[s.payee_id for s in schedules if s.payee_id is not None],
        ),
    )

    rows: list[SubscriptionRead] = []
    for schedule in schedules:
        # What it will actually cost over the coming year, so a yearly plan and
        # a monthly one are comparable — and a rule about to hit its UNTIL
        # honestly costs less than twelve more months.
        #
        # 364, not 365: the window is inclusive at both ends, and a full 366
        # days would catch a yearly charge on today's date twice.
        per_year = (
            len(
                recurrence.occurrences_between(
                    schedule.rrule,
                    schedule.dtstart,
                    start=now,
                    end=now + timedelta(days=YEAR_DAYS - 1),
                )
            )
            if schedule.is_active
            else 0
        )
        annual = schedule.amount * per_year

        charges = history.get(schedule.id, [])
        last_date, last_amount = charges[-1] if charges else (None, None)
        previous = next(
            (amount for _, amount in reversed(charges[:-1]) if amount != last_amount), None
        )
        change = (
            abs(last_amount) - abs(previous)
            if previous is not None and last_amount is not None
            else None
        )

        rows.append(
            SubscriptionRead(
                schedule_id=schedule.id,
                description=schedule.description,
                account_id=schedule.account_id,
                category_id=schedule.category_id,
                payee_id=schedule.payee_id,
                amount=schedule.amount,
                rrule_label=recurrence.describe(schedule.rrule),
                is_active=schedule.is_active,
                next_due_date=schedule.next_due_date,
                occurrences_per_year=per_year,
                annual_cost=annual,
                monthly_cost=divide_centimes(annual, 12),
                charge_count=len(charges),
                last_charged_date=last_date,
                last_charged_amount=last_amount,
                previous_amount=previous,
                price_change=change,
                price_increased=change is not None and change > 0,
            )
        )

    # Costliest first: amounts are negative, so that is ascending.
    rows.sort(key=lambda r: (r.monthly_cost, r.description or ""))
    return SubscriptionsRead(
        as_of=now,
        subscriptions=rows,
        total_monthly=sum(r.monthly_cost for r in rows),
        total_annual=sum(r.annual_cost for r in rows),
    )


# --- v3.1 balance-sheet reports (DASH-6 trends / DASH-7 budget performance) ---


def _magnitude_pct(amount: int, baseline: int) -> int | None:
    """Percentage change in magnitude, like an insight's `delta_pct`."""
    if baseline == 0:
        return None
    return round((abs(amount) - abs(baseline)) * 100 / abs(baseline))


def trends(
    session: Session, user: User, *, group_by: TrendGroupBy, date_from: date, date_to: date
) -> TrendsRead:
    """DASH-6 — per category or payee per month. The read reaches 12 months
    before the window so `yoy_pct` on the last month has its baseline even
    when the window is short; missing months are simply zero."""
    months = _months(date_from, date_to)
    year_ago = _shift_months(date_to, -12)
    read_from = min(date_from, year_ago)
    repo = ReportRepository(session)

    if group_by == TrendGroupBy.CATEGORY:
        totals = repo.monthly_totals_by_category(
            user.id, date_from=read_from, date_to=month_end(date_to)
        )
        categories = CategoryRepository(session).list(user.id, include_archived=True)
        subjects = [(c.id, c.name, c.parent_id, c.exclude_from_budget) for c in categories]
    else:
        totals = repo.monthly_totals_by_payee(
            user.id, date_from=read_from, date_to=month_end(date_to)
        )
        payees = PayeeRepository(session).list(user.id)
        subjects = [(p.id, p.name, None, False) for p in payees]

    groups: list[TrendGroup] = []
    for subject_id, name, parent_id, excluded in subjects:
        series = [totals.get((subject_id, m), 0) for m in months]
        if not any(series):
            continue  # nothing in the window: not a trend
        last = series[-1]
        previous = totals.get((subject_id, _shift_months(date_to, -1)), 0)
        groups.append(
            TrendGroup(
                id=subject_id,
                name=name,
                parent_id=parent_id,
                exclude_from_budget=excluded,
                series=series,
                total=sum(series),
                last=last,
                mom_pct=_magnitude_pct(last, previous),
                yoy_pct=_magnitude_pct(last, totals.get((subject_id, year_ago), 0)),
            )
        )
    groups.sort(key=lambda g: abs(g.total), reverse=True)

    return TrendsRead(
        group_by=group_by,
        from_period=_label(date_from),
        to_period=_label(date_to),
        periods=[_label(m) for m in months],
        groups=groups,
    )


def budget_performance(session: Session, user: User, *, months: int) -> BudgetPerformanceRead:
    """DASH-7 — how each envelope fared over the trailing `months` (the
    current month excluded: it isn't over yet). Uses the budget engine's own
    `available` recurrence, so an over/under verdict here is the same one the
    budget screen showed at the time."""
    end = _shift_months(current_month(), -1)
    start = _shift_months(end, -(months - 1))
    window = _months(start, end)

    categories = CategoryRepository(session).list(
        user.id, category_type=CategoryType.EXPENSE, budgeted_only=True
    )
    leaves = [c for c in categories if c.parent_id is not None] or categories
    ids = [c.id for c in leaves]
    budget_repo = BudgetRepository(session)
    allocations = budget_repo.allocations_up_to(user.id, ids, end)
    activity = budget_repo.activity_up_to(user.id, ids, month_end(end))

    rows: list[BudgetPerformanceRow] = []
    for category in leaves:
        over: list[int] = []
        under: list[int] = []
        assigned_total = 0
        activity_total = 0
        for month in window:
            assigned = allocations.get((category.id, month), 0)
            spent = activity.get((category.id, month), 0)
            assigned_total += assigned
            activity_total += spent
            if assigned == 0 and spent == 0:
                continue  # an untouched month says nothing
            available = budgets_service.available_for_month(category, month, allocations, activity)
            (over if available < 0 else under).append(available)
        if not over and not under:
            continue
        rows.append(
            BudgetPerformanceRow(
                category_id=category.id,
                name=category.name,
                parent_id=category.parent_id,
                months_over=len(over),
                months_under=len(under),
                avg_overspend=divide_centimes(sum(over), len(over)) if over else 0,
                avg_left=divide_centimes(sum(under), len(under)) if under else 0,
                assigned_total=assigned_total,
                activity_total=activity_total,
            )
        )
    rows.sort(key=lambda r: (-r.months_over, r.avg_overspend, r.name))

    return BudgetPerformanceRead(
        from_period=_label(start), to_period=_label(end), months=months, rows=rows
    )
