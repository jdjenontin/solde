from datetime import date
from enum import Enum
from uuid import UUID

from pydantic import BaseModel

from app.models.enums import AccountType


class ReportInterval(str, Enum):
    """Monthly buckets everywhere; `/networth` also accepts `day`. The parameter
    exists so adding week/quarter later is additive rather than a breaking
    change."""

    MONTH = "month"
    DAY = "day"


class CashFlowPeriod(BaseModel):
    period: str  # YYYY-MM
    income: int
    expense: int  # signed, so always <= 0
    net: int


class CashFlowRead(BaseModel):
    """DASH-3 — income vs expense vs net per period. Transfers are excluded:
    moving your own money between your own accounts is neither."""

    from_period: str
    to_period: str
    interval: ReportInterval
    periods: list[CashFlowPeriod]
    total_income: int
    total_expense: int
    total_net: int


class NetWorthPoint(BaseModel):
    period: str  # YYYY-MM, or YYYY-MM-DD for `interval=day`
    as_of: date  # last day of the period — the replay cut-off
    assets: int
    liabilities: int  # signed (a debt is negative), so net_worth = assets + liabilities
    net_worth: int
    receivables: int  # Σ RECEIVABLE balances, already inside `assets`


class NetWorthRead(BaseModel):
    """DASH-2 — net worth by ledger replay: `balance at t = opening_balance +
    Σ amount where date <= t`, summed across every active account. ACC-7
    (v3.1): an account with valuations replays from its latest valuation
    dated ≤ t instead, plus the ledger after it."""

    from_period: str
    to_period: str
    interval: ReportInterval
    points: list[NetWorthPoint]


class NetWorthCompareRow(BaseModel):
    account_id: UUID
    name: str
    type: AccountType
    balance_a: int
    balance_b: int
    delta: int  # balance_b - balance_a


class NetWorthCompareRead(BaseModel):
    """Net worth at two dates, account by account — the same replay as
    `/networth`, so each total matches the chart's point for that day."""

    date_a: date
    date_b: date
    net_worth_a: int
    net_worth_b: int
    receivables_a: int
    receivables_b: int
    rows: list[NetWorthCompareRow]


# --- v2.1 foresight (DASH-10 / BUD-9 / REC-5) --------------------------------


class ForecastPoint(BaseModel):
    """One day of the projection. The three deltas are kept apart so the UI can
    say *why* a day moves — a bill, a row already in the ledger, or the
    modelled everyday spending."""

    date: date
    scheduled_delta: int
    ledger_delta: int
    average_delta: int
    balance: int


class SafeToSpendRead(BaseModel):
    """BUD-9 — what is left for the rest of the budget month.

    `safe_to_spend = ready_to_assign + total_available − bills still due`, and
    by the conservation identity the first two are exactly the on-budget
    balance. So it reads plainly: *your accounts hold this much, these bills
    are still coming, the difference is yours to spend.*

    Expected **income** is reported but never added: counting money that hasn't
    arrived is what makes a "safe" figure unsafe.
    """

    month: str
    as_of: date
    days_remaining: int
    on_budget_balance: int
    ready_to_assign: int
    total_available: int
    upcoming_bills: int  # <= 0
    upcoming_income: int  # >= 0, shown for context, deliberately not counted
    safe_to_spend: int
    per_day: int


class ForecastRead(BaseModel):
    """DASH-10 — projected balances across the on-budget accounts.

    Three components, none overlapping: occurrences the recurrence says are
    coming and are not yet posted, transactions already entered with a future
    date, and a flat daily rate for everyday spending derived from recent
    history (scheduled items excluded from that average, or every bill would
    count twice).
    """

    as_of: date
    until: date
    starting_balance: int
    ending_balance: int
    points: list[ForecastPoint]
    scheduled_total: int
    ledger_total: int
    average_total: int
    #: Signed centimes per day (negative), 0 when there is no history to learn
    #: from — a new instance forecasts bills only rather than inventing a rate.
    average_daily_rate: int
    average_lookback_months: int
    #: The lowest projected balance in the window, and when — the "you dip on
    #: the 28th" warning the whole report exists for.
    low_point: ForecastPoint | None
    first_negative_date: date | None
    account_ids: list[UUID]
    safe_to_spend: SafeToSpendRead


class SubscriptionRead(BaseModel):
    """REC-5 — one recurring charge, normalised to a comparable monthly cost.

    `previous_amount` is the most recent charge that differed from the latest
    one, not simply the one before it: a subscription billed at the same price
    for a year has no price change to report, and comparing adjacent identical
    charges would say so in the least useful way.
    """

    schedule_id: UUID
    description: str | None
    account_id: UUID
    category_id: UUID | None
    payee_id: UUID | None
    amount: int
    rrule_label: str
    is_active: bool
    next_due_date: date | None
    occurrences_per_year: int
    annual_cost: int
    monthly_cost: int
    charge_count: int
    last_charged_date: date | None
    last_charged_amount: int | None
    previous_amount: int | None
    #: Positive when the charge got bigger (compared on magnitude — both
    #: amounts are negative).
    price_change: int | None
    price_increased: bool


class SubscriptionsRead(BaseModel):
    """Totals cover **active** schedules only: a paused subscription costs
    nothing, but is still listed so it can be resumed or deleted.

    Subscriptions that are *declared* as schedules, only. One nobody declared
    is found by REC-4 detection and offered as a suggestion
    (`GET /schedules/suggestions`) rather than folded in here, so this list
    stays what the user decided to track.
    """

    as_of: date
    subscriptions: list[SubscriptionRead]
    total_monthly: int
    total_annual: int


# --- v2.2 insights (DASH-11) --------------------------------------------------


class InsightKind(str, Enum):
    """What kind of observation this is. The client keys its copy off this —
    the server ships figures, not sentences, because every other server message
    is English and the UI is French."""

    SPENDING_UP = "SPENDING_UP"
    SPENDING_DOWN = "SPENDING_DOWN"
    OVERSPENT = "OVERSPENT"
    LOW_BALANCE_AHEAD = "LOW_BALANCE_AHEAD"
    PRICE_INCREASE = "PRICE_INCREASE"
    NEW_RECURRING = "NEW_RECURRING"


class InsightSeverity(str, Enum):
    """Ordering, not decoration: warnings float to the top of the feed. Which
    colour each kind wears is the client's call (the money-colour rule reserves
    red for overspend, amber for a heads-up)."""

    WARNING = "WARNING"
    INFO = "INFO"


class InsightRead(BaseModel):
    """One observation. Deliberately a small bag of *figures*: an amount, what
    it is being compared against, and the ids needed to link somewhere useful.

    `amount` and `baseline` are signed centimes like every other amount in the
    API, so spending is negative on both sides and the client's usual
    formatting applies. `delta_pct` compares their magnitudes: positive means
    *more money moved*, whichever direction the sign points.
    """

    #: Stable across refreshes for the same observation — a list key, and what
    #: lets the UI avoid re-animating a card that hasn't changed.
    id: str
    kind: InsightKind
    severity: InsightSeverity
    #: What the insight is about: a category, a payee, a subscription.
    subject: str
    amount: int
    baseline: int | None = None
    delta_pct: int | None = None
    #: When the insight points at a moment (the day a balance goes negative,
    #: the next expected charge). Not called `date`: a field of that name
    #: shadows the `date` type in the class body and breaks its own annotation.
    occurs_on: date | None = None
    period: str | None = None  # YYYY-MM
    category_id: UUID | None = None
    schedule_id: UUID | None = None
    #: REC-4 handle, so a detected-recurring insight can deep-link into the
    #: suggestions list.
    signature: str | None = None


class InsightsRead(BaseModel):
    """DASH-11 — the feed.

    Always computed for *now*: it mixes month-to-date spending, a forward
    forecast and detection over recent history, none of which mean anything
    asked about a past month, so there is deliberately no `month=` parameter.
    """

    as_of: date
    month: str
    insights: list[InsightRead]


# --- v3.1 balance-sheet reports (DASH-6 trends / DASH-7 budget performance) ---


class TrendGroupBy(str, Enum):
    CATEGORY = "category"
    PAYEE = "payee"


class TrendGroup(BaseModel):
    """One category or payee: its monthly series over `periods` (signed
    centimes, expenses negative), plus the last month against the previous
    month and the same month a year earlier — percentage change in magnitude,
    like an insight's `delta_pct`; `None` when the baseline is zero."""

    id: UUID
    name: str
    parent_id: UUID | None = None
    #: Category groups only: CAT-7 categories are included but flagged.
    exclude_from_budget: bool = False
    series: list[int]
    total: int
    last: int
    mom_pct: int | None
    yoy_pct: int | None


class TrendsRead(BaseModel):
    group_by: TrendGroupBy
    from_period: str
    to_period: str
    periods: list[str]
    groups: list[TrendGroup]


class BudgetPerformanceRow(BaseModel):
    """DASH-7 — one envelope over the trailing window. A month counts once:
    `months_over` when available < 0, `months_under` when ≥ 0 with an
    allocation or activity; untouched months are neither."""

    category_id: UUID
    name: str
    parent_id: UUID | None
    months_over: int
    months_under: int
    avg_overspend: int
    avg_left: int
    assigned_total: int
    activity_total: int


class BudgetPerformanceRead(BaseModel):
    from_period: str
    to_period: str
    months: int
    rows: list[BudgetPerformanceRow]
