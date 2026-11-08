"""DASH-11 — the insights feed.

Not an analytics engine: a handful of deterministic observations, each of which
a person could have worked out for themselves given the time. That is the bar
an insight has to clear — if the user couldn't verify it from their own screens,
it doesn't belong here.

Two rules shape everything below.

**Say nothing rather than something thin.** Every producer has floors (enough
history, a big enough difference, enough of the month elapsed). An empty feed is
a fine outcome; a feed of noise trains people to stop reading it — which costs
the one real observation later.

**Compare like with like.** Month-to-date spending is compared against the
trailing average *pro-rated to the same slice of the month*. Holding a partial
month up against whole ones would report a "drop" in every category on the 3rd.

It composes the existing reads (budget month, forecast, subscriptions,
detection) rather than re-deriving their figures, so a card in the feed can
never contradict the screen it points at. That means several aggregate passes in
one request — cheap at this app's 5–10 users, and the honest trade for numbers
that agree.
"""

from datetime import date

from sqlmodel import Session

from app.core.money import divide_centimes
from app.models.enums import CategoryType
from app.models.user import User
from app.repositories.budgets import BudgetRepository
from app.repositories.categories import CategoryRepository
from app.repositories.notifications import NotificationRepository
from app.schemas.reports import (
    InsightKind,
    InsightRead,
    InsightSeverity,
    InsightsRead,
)
from app.services import budgets as budgets_service
from app.services import reports as reports_service
from app.services import schedules as schedules_service
from app.services.budgets import month_end

#: Complete months of history a spending comparison looks back over.
TREND_LOOKBACK_MONTHS = 6
#: …and the fewest it will settle for. Two months is an anecdote.
MIN_TREND_MONTHS = 3
#: Below this share of the month elapsed, month-to-date figures are too noisy
#: to compare — one big shop on the 2nd is not a trend.
MIN_MONTH_ELAPSED = 0.25
#: Both floors must clear: 25 % of a €4 habit is not news, and €20 on a €500
#: category is not a change.
MIN_DELTA_PCT = 25
MIN_DELTA_CENTIMES = 2_000

#: A price rise smaller than this is rounding, an indexation, a leap-day
#: proration — not a decision anyone made.
MIN_PRICE_INCREASE = 100

#: Detected recurrences are suggestions first; the feed only carries the
#: strongest couple, as a nudge towards the suggestions list.
MIN_DETECTION_CONFIDENCE = 0.6
MAX_DETECTION_INSIGHTS = 2

MAX_OVERSPENT_INSIGHTS = 3
#: A feed is read in one glance or not at all.
MAX_INSIGHTS = 8

_SEVERITY_ORDER = {InsightSeverity.WARNING: 0, InsightSeverity.INFO: 1}


def _shift_months(month: date, offset: int) -> date:
    index = month.year * 12 + (month.month - 1) + offset
    return date(index // 12, index % 12 + 1, 1)


def _delta_pct(amount: int, baseline: int) -> int | None:
    """Percentage change in *magnitude*, so a bigger expense reads as positive
    even though both figures are negative."""
    if baseline == 0:
        return None
    return round((abs(amount) - abs(baseline)) * 100 / abs(baseline))


def _spending_trends(
    session: Session, user: User, *, as_of: date, month: date
) -> list[InsightRead]:
    """"Restaurants +40 % vs your 6-month average" — the insight the feature
    was asked for.

    Month-to-date against a pro-rated trailing average. Categories excluded
    from the budget are skipped: they are outside the envelope system by the
    user's own decision (CAT-7), and reporting on them would contradict that.
    """
    days_in_month = (month_end(month) - month).days + 1
    elapsed = (as_of - month).days + 1
    if elapsed / days_in_month < MIN_MONTH_ELAPSED:
        return []

    categories = CategoryRepository(session).list(
        user.id, category_type=CategoryType.EXPENSE, budgeted_only=True
    )
    if not categories:
        return []

    activity = BudgetRepository(session).activity_up_to(
        user.id, [c.id for c in categories], month_end(month)
    )
    prior_months = [_shift_months(month, -offset) for offset in range(TREND_LOOKBACK_MONTHS, 0, -1)]

    insights: list[InsightRead] = []
    for category in categories:
        history = [activity.get((category.id, m), 0) for m in prior_months]
        # Drop the leading run of empty months: a category created in June
        # should be compared against June onwards, not against three months in
        # which it could not possibly have had activity. An empty month *after*
        # that is real information and stays in.
        while history and history[0] == 0:
            history.pop(0)
        if len(history) < MIN_TREND_MONTHS:
            continue

        average = divide_centimes(sum(history), len(history))
        baseline = divide_centimes(average * elapsed, days_in_month)
        amount = activity.get((category.id, month), 0)
        delta = abs(amount) - abs(baseline)
        pct = _delta_pct(amount, baseline)
        if pct is None or abs(delta) < MIN_DELTA_CENTIMES or abs(pct) < MIN_DELTA_PCT:
            continue

        up = delta > 0
        insights.append(
            InsightRead(
                id=f"trend:{category.id}:{month:%Y-%m}",
                kind=InsightKind.SPENDING_UP if up else InsightKind.SPENDING_DOWN,
                # Spending less is good news, and the design system's calm rule
                # applies to the feed too: only the overspend direction warns.
                severity=InsightSeverity.WARNING if up else InsightSeverity.INFO,
                subject=category.name,
                amount=amount,
                baseline=baseline,
                delta_pct=pct,
                period=f"{month:%Y-%m}",
                category_id=category.id,
            )
        )
    return insights


def _overspent(session: Session, user: User, *, month: date) -> list[InsightRead]:
    """Envelopes in the red this month. `available` is the figure the budget
    screen shows, read straight off it rather than recomputed."""
    budget = budgets_service.get_month(session, user, month)
    overspent = sorted(
        (row for row in budget.categories if row.available < 0), key=lambda r: r.available
    )
    return [
        InsightRead(
            id=f"overspent:{row.category_id}:{budget.month}",
            kind=InsightKind.OVERSPENT,
            severity=InsightSeverity.WARNING,
            subject=row.name,
            amount=row.available,
            period=budget.month,
            category_id=row.category_id,
        )
        for row in overspent[:MAX_OVERSPENT_INSIGHTS]
    ]


def _low_balance(session: Session, user: User) -> list[InsightRead]:
    """The one forward-looking card: the day the projection goes negative."""
    forecast = reports_service.forecast(
        session, user, until=reports_service.resolve_until(None)
    )
    if forecast.first_negative_date is None or forecast.low_point is None:
        return []
    return [
        InsightRead(
            id=f"low-balance:{forecast.first_negative_date:%Y-%m-%d}",
            kind=InsightKind.LOW_BALANCE_AHEAD,
            severity=InsightSeverity.WARNING,
            subject="",  # about the accounts as a whole, not one named thing
            amount=forecast.low_point.balance,
            occurs_on=forecast.first_negative_date,
        )
    ]


def _price_increases(session: Session, user: User) -> list[InsightRead]:
    report = reports_service.subscriptions(session, user)
    return [
        InsightRead(
            id=f"price:{row.schedule_id}:{row.last_charged_date:%Y-%m-%d}",
            kind=InsightKind.PRICE_INCREASE,
            severity=InsightSeverity.INFO,
            subject=row.description or "",
            amount=row.last_charged_amount if row.last_charged_amount is not None else row.amount,
            baseline=row.previous_amount,
            delta_pct=_delta_pct(
                row.last_charged_amount if row.last_charged_amount is not None else row.amount,
                row.previous_amount or 0,
            ),
            occurs_on=row.last_charged_date,
            schedule_id=row.schedule_id,
        )
        for row in report.subscriptions
        if row.is_active
        and row.price_increased
        and row.price_change is not None
        and row.price_change >= MIN_PRICE_INCREASE
        and row.last_charged_date is not None
    ]


def _detected_recurring(session: Session, user: User) -> list[InsightRead]:
    """REC-4's strongest finds, surfaced where the user already looks. The
    suggestion itself lives on `/schedules/suggestions`; this is the nudge."""
    report = schedules_service.suggest_recurring(session, user)
    strong = [s for s in report.suggestions if s.confidence >= MIN_DETECTION_CONFIDENCE]
    return [
        InsightRead(
            id=f"detected:{suggestion.signature}",
            kind=InsightKind.NEW_RECURRING,
            severity=InsightSeverity.INFO,
            subject=suggestion.label,
            amount=suggestion.amount,
            baseline=suggestion.monthly_cost,
            occurs_on=suggestion.next_expected_date,
            signature=suggestion.signature,
        )
        for suggestion in strong[:MAX_DETECTION_INSIGHTS]
    ]


def feed(session: Session, user: User, *, as_of: date | None = None) -> InsightsRead:
    """DASH-11 — every producer, ranked, capped.

    `as_of` re-bases the month-relative producers (how much of the month has
    elapsed, which month's envelopes to read) the way `reports.safe_to_spend`
    takes one. The forward-looking producers — the forecast, detection — are
    about *now* whatever day the figures are read at, so they ignore it.
    """
    as_of = as_of or schedules_service.today()
    month = as_of.replace(day=1)

    insights = [
        *_spending_trends(session, user, as_of=as_of, month=month),
        *_overspent(session, user, month=month),
        *_low_balance(session, user),
        *_price_increases(session, user),
        *_detected_recurring(session, user),
    ]
    # "Ignorer" on a card dismisses the notification it is (NOTIF-1).
    dismissed = NotificationRepository(session).dismissed_subjects(
        user.id, {kind.value for kind in InsightKind}
    )
    insights = [i for i in insights if i.id not in dismissed]
    # Warnings first, then by how much money the observation is about — the
    # order someone would read them in if they only had time for two.
    insights.sort(key=lambda i: (_SEVERITY_ORDER[i.severity], -abs(i.amount)))

    return InsightsRead(
        as_of=as_of,
        month=f"{month:%Y-%m}",
        insights=insights[:MAX_INSIGHTS],
    )
