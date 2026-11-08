"""RFC 5545 recurrence handling for REC-* — pure date logic, no DB, no session.

Kept separate from the schedules service so the tricky part (month-end, leap
days, bounded expansion) is unit-testable without a database.

**Dates, not datetimes.** A scheduled transaction happens on an accounting
*date*; there is no time of day and therefore no DST to get wrong. We expand
with naive midnight datetimes and immediately take `.date()`, which keeps
`dateutil` out of any timezone arithmetic — the failure mode where a rule
expanded in one zone yields 2026-03-01 and in another 2026-02-28.
"""

import re
from datetime import date, datetime

from dateutil.rrule import rrulestr

from app.core.errors import UnprocessableError

# A guard against a caller asking for "every day until 2126": bounded work per
# request, and far more occurrences than any UI shows at once.
MAX_OCCURRENCES = 500

# `UNTIL=20260401T000000Z` — the RFC's UTC form, and what every client writes.
# dateutil insists UNTIL and DTSTART agree about awareness, and ours is naive
# (see the module docstring), so the trailing Z is dropped rather than making
# the whole expansion timezone-aware to satisfy a bound that is a date anyway.
_UNTIL_UTC_RE = re.compile(r"(UNTIL=\d{8}T\d{6})Z", re.IGNORECASE)


def _to_datetime(value: date) -> datetime:
    # Naive on purpose (see the module docstring): an accounting date has no
    # time of day, so attaching a zone here would only invite an offset to
    # shift an occurrence across a date boundary.
    return datetime(value.year, value.month, value.day)


def parse_rrule(rrule: str, dtstart: date):
    """Validate and build the recurrence. `dtstart` always comes from the
    column, never from a DTSTART line inside the string, so the two can't
    disagree about when the series starts."""
    text = rrule.strip()
    if not text:
        raise UnprocessableError("rrule is required.")
    if "DTSTART" in text.upper():
        raise UnprocessableError(
            "Put the start date in `dtstart`, not in the RRULE string."
        )
    try:
        return rrulestr(_UNTIL_UTC_RE.sub(r"\1", text), dtstart=_to_datetime(dtstart))
    except (ValueError, TypeError) as exc:
        raise UnprocessableError(f"Invalid RRULE: {exc}") from exc


def occurrences_between(
    rrule: str, dtstart: date, *, start: date, end: date, limit: int = MAX_OCCURRENCES
) -> list[date]:
    """Every occurrence in `[start, end]`, oldest first.

    `dateutil` yields occurrences lazily, so a COUNT-less rule costs only the
    window asked for — but the result is still capped, because `end` comes from
    a client-supplied `until=`.
    """
    if start > end:
        return []
    rule = parse_rrule(rrule, dtstart)
    found: list[date] = []
    for moment in rule.xafter(_to_datetime(start), count=limit, inc=True):
        occurrence = moment.date()
        if occurrence > end:
            break
        found.append(occurrence)
    return found


def next_occurrence_after(rrule: str, dtstart: date, after: date | None) -> date | None:
    """The first occurrence strictly after `after` (or the very first when
    `after` is None). `None` means the recurrence is exhausted — a finite rule
    (UNTIL/COUNT) that has run out, which is what empties `next_due_date`."""
    rule = parse_rrule(rrule, dtstart)
    if after is None:
        first = rule.after(_to_datetime(dtstart), inc=True)
    else:
        first = rule.after(_to_datetime(after), inc=False)
    return first.date() if first is not None else None


def describe(rrule: str) -> str:
    """A short French label for the common shapes, falling back to the raw rule.

    Deliberately not a full RFC 5545 renderer — it covers what the UI actually
    creates, and anything else stays honest by showing the rule itself.
    """
    parts = dict(
        piece.split("=", 1)
        for piece in rrule.strip().removeprefix("RRULE:").split(";")
        if "=" in piece
    )
    freq = parts.get("FREQ", "")
    interval = int(parts.get("INTERVAL", "1"))
    labels = {
        "DAILY": ("Tous les jours", "Tous les {n} jours"),
        "WEEKLY": ("Toutes les semaines", "Toutes les {n} semaines"),
        "MONTHLY": ("Tous les mois", "Tous les {n} mois"),
        "YEARLY": ("Tous les ans", "Tous les {n} ans"),
    }
    if freq not in labels:
        return rrule
    singular, plural = labels[freq]
    return singular if interval == 1 else plural.format(n=interval)
