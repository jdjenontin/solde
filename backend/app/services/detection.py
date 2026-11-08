"""REC-4 — finding a recurrence in history that nobody declared.

Pure pattern-matching over `(date, amount)` series: no session, no ORM, so the
whole judgement — *is this a subscription or just a shop you visit often?* — is
unit-testable without a database, the same split `recurrence` and `rules` use.

Three rules hold the feature together:

1. **A suggestion is never a schedule.** Nothing here writes to the ledger or
   creates a `scheduled_transactions` row. The output is a filled-in form the
   user confirms through the ordinary `POST /schedules`, so every invariant
   that guards a declared schedule guards a detected one too.
2. **A suggested series starts in the future.** `dtstart` is the *next*
   expected occurrence, never the first observed one — a schedule that started
   in the past would have `auto_post` backfill occurrences the bank already
   recorded, duplicating months of history on the day it is created.
3. **Regularity is the signal, not frequency.** Weekly groceries at the same
   shop are frequent but erratic in amount and spacing; a subscription is dull.
   The gates below are tuned to say no to the first.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from itertools import pairwise
from statistics import median

from app.services import recurrence

#: Three points make a pattern; two make a coincidence. The cost of this floor
#: is that a yearly charge needs three years of history before it is detected —
#: accepted deliberately: a wrong yearly guess from two points would ask the
#: user to schedule something on evidence nobody could check.
MIN_OCCURRENCES = 3

#: How far back detection reads. A year covers every cadence up to annual and
#: keeps the scan bounded.
DEFAULT_LOOKBACK_MONTHS = 12
MAX_LOOKBACK_MONTHS = 60

#: Share of gaps that must land within the cadence's tolerance.
MIN_REGULARITY = 0.6
#: Largest relative spread of amounts around the median still called "stable".
#: A subscription that raised its price ~15 % stays inside this; a supermarket
#: does not.
MAX_AMOUNT_SPREAD = 0.20
#: A series is only suggested while it still looks alive — a cancelled
#: subscription is history, not a plan. Slack on top of one interval, because a
#: bill can be a few days late without being gone.
STALE_INTERVAL_FACTOR = 1.5
STALE_SLACK_DAYS = 5


@dataclass(frozen=True)
class Cadence:
    """One recurrence shape the detector can recognise."""

    #: Days between occurrences, and how far a single gap may stray from that.
    days: int
    tolerance: int
    occurrences_per_year: int
    #: The RRULE this cadence produces. MONTHLY-family rules get a BYMONTHDAY
    #: appended by `_monthly_rrule` — without one, RFC 5545 takes the day from
    #: DTSTART and a series anchored on the 31st simply skips February.
    rrule: str
    monthly: bool = False


CADENCES: tuple[Cadence, ...] = (
    Cadence(days=7, tolerance=2, occurrences_per_year=52, rrule="RRULE:FREQ=WEEKLY"),
    Cadence(days=14, tolerance=3, occurrences_per_year=26, rrule="RRULE:FREQ=WEEKLY;INTERVAL=2"),
    Cadence(days=30, tolerance=5, occurrences_per_year=12, rrule="RRULE:FREQ=MONTHLY", monthly=True),
    Cadence(
        days=61,
        tolerance=8,
        occurrences_per_year=6,
        rrule="RRULE:FREQ=MONTHLY;INTERVAL=2",
        monthly=True,
    ),
    Cadence(
        days=91,
        tolerance=10,
        occurrences_per_year=4,
        rrule="RRULE:FREQ=MONTHLY;INTERVAL=3",
        monthly=True,
    ),
    Cadence(
        days=183,
        tolerance=15,
        occurrences_per_year=2,
        rrule="RRULE:FREQ=MONTHLY;INTERVAL=6",
        monthly=True,
    ),
    Cadence(days=365, tolerance=25, occurrences_per_year=1, rrule="RRULE:FREQ=YEARLY"),
)


@dataclass(frozen=True)
class Series:
    """A detected recurrence: the cadence, the rule that reproduces it, and how
    much of a case the evidence actually makes."""

    cadence: Cadence
    rrule: str
    #: The next occurrence the rule puts after today — and the `dtstart` a
    #: schedule created from this suggestion should use (rule 2 above).
    next_expected_date: date
    first_seen: date
    last_seen: date
    occurrences: int
    #: The most recent amount, not an average: it is what will be charged next
    #: time, and a mean of a price that changed is a figure nobody was ever
    #: billed.
    amount: int
    amount_varies: bool
    #: 0–1. Occurrence count, gap regularity and amount stability, weighted.
    confidence: float


def _median_int(values: list[int]) -> int:
    """Median as an int — money and day numbers are both integers, and an
    even-length median lands on a .5 often enough to matter."""
    return round(median(values))


def _gaps(dates: list[date]) -> list[int]:
    return [(later - earlier).days for earlier, later in pairwise(dates)]


def _classify(median_gap: int) -> Cadence | None:
    """The cadence whose spacing the series matches, if any. A gap that falls
    between two cadences (say 45 days) belongs to neither and is dropped —
    "roughly every six weeks" is not something to put in a calendar."""
    for cadence in CADENCES:
        if abs(median_gap - cadence.days) <= cadence.tolerance:
            return cadence
    return None


def _regularity(gaps: list[int], cadence: Cadence) -> float:
    within = sum(1 for gap in gaps if abs(gap - cadence.days) <= cadence.tolerance)
    return within / len(gaps)


def _amount_spread(amounts: list[int]) -> float:
    """Relative spread of the amounts around their median. 0 when every charge
    is identical."""
    reference = abs(_median_int(amounts))
    if reference == 0:
        return 1.0
    return max(abs(abs(amount) - reference) for amount in amounts) / reference


def _monthly_rrule(base: str, dates: list[date]) -> str:
    """Anchor a MONTHLY-family rule to a day of the month.

    Two shapes only, because they are the two intentions: a fixed day, or "the
    end of the month". Anything from the 29th up becomes the latter — a rule
    pinned to the 29th, 30th or 31st has *no* occurrence in a shorter month,
    which is never what a bill means (`docs/automation.md` §2, the month-end
    trap the schedule form warns about).
    """
    days = [d.day for d in dates]
    month_end_hits = sum(1 for d in dates if (_month_end(d) - d).days <= 2)
    day = _median_int(days)
    if day >= 29 or month_end_hits >= len(dates) / 2:
        return f"{base};BYMONTHDAY=-1"
    return f"{base};BYMONTHDAY={day}"


def _month_end(value: date) -> date:
    return (value.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def _confidence(occurrences: int, regularity: float, spread: float) -> float:
    """How much of a case the evidence makes, on three axes that fail in
    different ways: too few points, ragged spacing, or an amount that wanders.

    Weighted rather than multiplied so one soft axis doesn't veto an otherwise
    convincing series — a subscription whose price rose once is still a
    subscription.
    """
    count_score = min(1.0, (occurrences - MIN_OCCURRENCES + 1) / 4)
    amount_score = 1.0 - min(1.0, spread / MAX_AMOUNT_SPREAD)
    return round(0.35 * count_score + 0.40 * regularity + 0.25 * amount_score, 2)


def analyse(charges: list[tuple[date, int]], *, today: date) -> Series | None:
    """The recurrence behind these charges, or `None` when there isn't one.

    `charges` is `(date, amount)` oldest first. Every gate below is a reason a
    real series gets rejected, which is the right way round: a suggestion the
    user has to think about costs more than one that was never made.
    """
    if len(charges) < MIN_OCCURRENCES:
        return None

    dates = [when for when, _ in charges]
    amounts = [amount for _, amount in charges]

    # Two charges on the same day are one event as far as a recurrence goes
    # (an annual fee split in two, a retry), and a zero gap would drag the
    # median below every cadence.
    if len(set(dates)) < MIN_OCCURRENCES:
        return None

    gaps = _gaps(dates)
    cadence = _classify(_median_int(gaps))
    if cadence is None:
        return None

    regularity = _regularity(gaps, cadence)
    if regularity < MIN_REGULARITY:
        return None

    spread = _amount_spread(amounts)
    if spread > MAX_AMOUNT_SPREAD:
        return None

    last_seen = dates[-1]
    if last_seen < today - timedelta(
        days=int(cadence.days * STALE_INTERVAL_FACTOR) + STALE_SLACK_DAYS
    ):
        # The series stopped. Suggesting it would be asking the user to
        # re-subscribe to something they cancelled.
        return None

    rrule = _monthly_rrule(cadence.rrule, dates) if cadence.monthly else cadence.rrule
    # Expanded from the last observed occurrence so the rule is anchored to the
    # real series, then wound forward past today: what comes out is both the
    # date to show and the `dtstart` to create the schedule with.
    next_expected = recurrence.next_occurrence_after(rrule, last_seen, after=today)
    if next_expected is None:  # pragma: no cover — the synthesised rules are infinite
        return None

    return Series(
        cadence=cadence,
        rrule=rrule,
        next_expected_date=next_expected,
        first_seen=dates[0],
        last_seen=last_seen,
        occurrences=len(charges),
        amount=amounts[-1],
        amount_varies=len(set(amounts)) > 1,
        confidence=_confidence(len(charges), regularity, spread),
    )
