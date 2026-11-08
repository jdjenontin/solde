from datetime import date

from fastapi import APIRouter, Query

from app.core.deps import CurrentUser, DbSession
from app.schemas.loans import DebtPayoffRead, PayoffStrategy
from app.schemas.reports import (
    BudgetPerformanceRead,
    CashFlowRead,
    ForecastRead,
    InsightsRead,
    NetWorthCompareRead,
    NetWorthRead,
    ReportInterval,
    SubscriptionsRead,
    TrendGroupBy,
    TrendsRead,
)
from app.services import insights as insights_service
from app.services import loans as loans_service
from app.services import notifications as notifications_service
from app.services import reports as reports_service

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/net-worth", response_model=NetWorthRead)
def get_net_worth(
    user: CurrentUser,
    session: DbSession,
    from_: str | None = Query(default=None, alias="from", description="YYYY-MM, inclusive"),
    to: str | None = Query(default=None, description="YYYY-MM, inclusive"),
    interval: ReportInterval = Query(default=ReportInterval.MONTH),
) -> NetWorthRead:
    """DASH-2 — net-worth trend by ledger replay. Defaults to the last 12 months.
    `interval=day` returns one point per day, up to today (at most 60 months)."""
    date_from, date_to = reports_service.resolve_range(from_, to)
    return reports_service.net_worth(
        session, user, date_from=date_from, date_to=date_to, interval=interval
    )


@router.get("/net-worth/compare", response_model=NetWorthCompareRead)
def compare_net_worth(
    user: CurrentUser,
    session: DbSession,
    date_a: date = Query(description="YYYY-MM-DD"),
    date_b: date = Query(description="YYYY-MM-DD"),
) -> NetWorthCompareRead:
    """Net worth at two dates, with each account's balance at both."""
    return reports_service.compare_net_worth(session, user, date_a=date_a, date_b=date_b)


@router.get("/cash-flow", response_model=CashFlowRead)
def get_cash_flow(
    user: CurrentUser,
    session: DbSession,
    from_: str | None = Query(default=None, alias="from", description="YYYY-MM, inclusive"),
    to: str | None = Query(default=None, description="YYYY-MM, inclusive"),
    interval: ReportInterval = Query(default=ReportInterval.MONTH),
) -> CashFlowRead:
    """DASH-3 — income vs expense vs net per month. Defaults to the last 12 months."""
    date_from, date_to = reports_service.resolve_range(from_, to)
    return reports_service.cash_flow(session, user, date_from=date_from, date_to=date_to)


@router.get("/forecast", response_model=ForecastRead)
def get_forecast(
    user: CurrentUser,
    session: DbSession,
    until: date | None = Query(default=None, description="inclusive; defaults to +90 days"),
) -> ForecastRead:
    """DASH-10 / BUD-9 — projected daily balances plus the safe-to-spend figure.

    One call, because the dashboard shows them together and they must be read
    against the same "today" and the same set of accounts.
    """
    return reports_service.forecast(session, user, until=reports_service.resolve_until(until))


@router.get("/subscriptions", response_model=SubscriptionsRead)
def get_subscriptions(
    user: CurrentUser,
    session: DbSession,
) -> SubscriptionsRead:
    """REC-5 — recurring charges, normalised to a monthly cost, with price
    changes flagged from what has actually been charged."""
    return reports_service.subscriptions(session, user)


@router.get("/insights", response_model=InsightsRead)
def get_insights(
    user: CurrentUser,
    session: DbSession,
) -> InsightsRead:
    """DASH-11 — automatic observations: spending against its own trailing
    average, overspent envelopes, a balance heading negative, a subscription
    that got dearer, a recurrence nobody declared.

    Always about *now* — it mixes month-to-date, a forward forecast and
    detection over recent history, so there is no `month=` parameter to ask it
    about the past.
    """
    return insights_service.feed(session, user)


@router.get("/debt-payoff", response_model=DebtPayoffRead)
def get_debt_payoff(
    user: CurrentUser,
    session: DbSession,
    strategy: PayoffStrategy = Query(default=PayoffStrategy.AVALANCHE),
    extra: int = Query(default=0, ge=0, description="centimes a month on top of the échéances"),
) -> DebtPayoffRead:
    """GOAL-8 — snowball vs avalanche over every loan with terms."""
    return loans_service.debt_payoff(session, user, strategy=strategy, extra=extra)


@router.post("/insights/{insight_id}/dismiss", status_code=204)
def dismiss_insight(insight_id: str, user: CurrentUser, session: DbSession) -> None:
    """The card's "Ignorer": the insight (and its notification) stays hidden.
    `insight_id` is the insight's own `id`."""
    notifications_service.dismiss_insight(session, user, insight_id)


@router.get("/trends", response_model=TrendsRead)
def get_trends(
    user: CurrentUser,
    session: DbSession,
    group_by: TrendGroupBy = Query(default=TrendGroupBy.CATEGORY),
    from_: str | None = Query(default=None, alias="from", description="YYYY-MM, inclusive"),
    to: str | None = Query(default=None, description="YYYY-MM, inclusive"),
) -> TrendsRead:
    """DASH-6 — per category or payee per month, with MoM/YoY on the last month."""
    date_from, date_to = reports_service.resolve_range(from_, to)
    return reports_service.trends(
        session, user, group_by=group_by, date_from=date_from, date_to=date_to
    )


@router.get("/budget-performance", response_model=BudgetPerformanceRead)
def get_budget_performance(
    user: CurrentUser,
    session: DbSession,
    months: int = Query(default=12, ge=1, le=60),
) -> BudgetPerformanceRead:
    """DASH-7 — per envelope over the trailing complete months."""
    return reports_service.budget_performance(session, user, months=months)
