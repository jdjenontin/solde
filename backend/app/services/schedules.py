"""REC-1/2/3 — recurring transactions.

The two rules this module exists to hold:

1. **No phantom pending rows.** A schedule is a template plus a recurrence;
   until an occurrence is posted, nothing in the ledger corresponds to it and
   no balance moves. `upcoming` computes occurrences from the RRULE on demand.
2. **An occurrence posts at most once.** `post_occurrence` is the *only* way a
   schedule reaches the ledger, and both the manual confirm and the `auto_post`
   sweep call it. The guarantee itself is the partial unique index on
   `(scheduled_id, date)` — a database constraint, not a check-then-insert that
   two concurrent requests could both pass.
"""

import hashlib
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta
from sqlmodel import Session

from app.core.config import settings
from app.core.errors import ConflictError, NotFoundError, UnprocessableError
from app.core.money import divide_centimes
from app.models._util import utcnow
from app.models.enums import TransactionType
from app.models.scheduled import (
    RecurringSuggestionDismissal,
    ScheduledOccurrenceSkip,
    ScheduledTransaction,
)
from app.models.transaction import Transaction
from app.models.user import User
from app.repositories.accounts import AccountRepository
from app.repositories.detection import DetectionRepository
from app.repositories.payees import PayeeRepository
from app.repositories.schedules import ScheduleRepository
from app.repositories.transactions import TransactionRepository
from app.schemas.schedules import (
    AccountImpact,
    RecurringSuggestionRead,
    RecurringSuggestionsRead,
    ScheduleCreate,
    ScheduleRead,
    ScheduleUpdate,
    UpcomingOccurrence,
    UpcomingRead,
)
from app.services import accounts as accounts_service
from app.services import detection, recurrence
from app.services import payees as payees_service
from app.services.import_parsing import normalise
from app.services.transactions import (
    fingerprint_for,
    validate_amount_sign,
    validate_category_type,
)

# Bounds `until=` on the upcoming view: a bill list is a planning horizon, not
# an infinite projection.
MAX_HORIZON_DAYS = 730

# REC-4: a suggestion list is something to read in one sitting. Past this the
# tail is low-confidence noise anyway.
MAX_SUGGESTIONS = 20


@dataclass(frozen=True)
class _Charge:
    """One past transaction, reduced to what detection needs from it."""

    date: date
    amount: int
    account_id: UUID
    category_id: UUID | None
    payee_id: UUID | None
    label: str


def _modal[T](values: Iterable[T]) -> T | None:
    """The most common value, ties broken by first appearance."""
    counts = Counter(values)
    return counts.most_common(1)[0][0] if counts else None


def today() -> date:
    """"Today" in the instance's local timezone, matching how the budget engine
    decides what month it is (`budgets.month_of`)."""
    return datetime.now(UTC).astimezone(ZoneInfo(settings.timezone)).date()


def to_read(schedule: ScheduledTransaction) -> ScheduleRead:
    return ScheduleRead(
        **schedule.model_dump(), rrule_label=recurrence.describe(schedule.rrule)
    )


# --- validation --------------------------------------------------------------


def _validate_template(
    session: Session,
    user: User,
    *,
    account_id: UUID,
    txn_type: TransactionType,
    amount: int,
    category_id: UUID | None,
) -> None:
    """The same rules `create_transaction` enforces, applied when the template
    is saved rather than only when it fires — a schedule that could never post
    is worse than a rejected form."""
    if txn_type == TransactionType.TRANSFER:
        raise UnprocessableError(
            "Recurring transfers are not supported yet — a schedule targets one account."
        )
    if AccountRepository(session).get(user.id, account_id) is None:
        raise NotFoundError("Account not found.")

    validate_amount_sign(txn_type, amount)

    if txn_type == TransactionType.EXPENSE and category_id is None:
        # Splits on a schedule are deferred (v2.1 is single-category), so
        # unlike a transaction there is no split path that could supply one.
        raise UnprocessableError("category_id is required for a recurring expense.")
    if category_id is not None:
        validate_category_type(session, user, category_id, txn_type)


def _get(session: Session, user: User, schedule_id: UUID) -> ScheduledTransaction:
    schedule = ScheduleRepository(session).require(user.id, schedule_id)
    return schedule


# --- CRUD --------------------------------------------------------------------


def list_schedules(
    session: Session, user: User, *, is_active: bool | None = None
) -> list[ScheduledTransaction]:
    return ScheduleRepository(session).list(user.id, is_active=is_active)


def get_schedule(session: Session, user: User, schedule_id: UUID) -> ScheduledTransaction:
    return _get(session, user, schedule_id)


def create_schedule(session: Session, user: User, data: ScheduleCreate) -> ScheduledTransaction:
    _validate_template(
        session,
        user,
        account_id=data.account_id,
        txn_type=data.type,
        amount=data.amount,
        category_id=data.category_id,
    )
    # Validates the rule and seeds the cache in one step: a schedule is never
    # stored with an RRULE that can't be expanded.
    next_due = recurrence.next_occurrence_after(data.rrule, data.dtstart, after=None)

    payee_id = payees_service.resolve_payee(
        session, user, payee_id=data.payee_id, payee_name=data.payee_name
    )

    schedule = ScheduledTransaction(
        user_id=user.id,
        account_id=data.account_id,
        amount=data.amount,
        type=data.type,
        category_id=data.category_id,
        payee_id=payee_id,
        description=data.description,
        rrule=data.rrule.strip(),
        dtstart=data.dtstart,
        next_due_date=next_due,
        auto_post=data.auto_post,
    )
    ScheduleRepository(session).add(schedule)
    session.commit()
    session.refresh(schedule)
    return schedule


def update_schedule(
    session: Session, user: User, schedule_id: UUID, data: ScheduleUpdate
) -> ScheduledTransaction:
    schedule = _get(session, user, schedule_id)
    updates = data.model_dump(exclude_unset=True)

    payee_name = updates.pop("payee_name", None)
    if payee_name is not None or "payee_id" in updates:
        updates["payee_id"] = payees_service.resolve_payee(
            session,
            user,
            payee_id=updates.get("payee_id"),
            payee_name=payee_name,
        )

    merged = {
        "account_id": updates.get("account_id", schedule.account_id),
        "amount": updates.get("amount", schedule.amount),
        "category_id": updates.get("category_id", schedule.category_id),
    }
    _validate_template(
        session, user, txn_type=schedule.type, **merged  # `type` is fixed at creation
    )

    for field, value in updates.items():
        setattr(schedule, field, value)

    if "rrule" in updates or "dtstart" in updates:
        # The series moved, so the cached position is stale. Re-seed from the
        # last posted occurrence so editing the rule doesn't re-offer bills
        # that were already paid.
        schedule.rrule = schedule.rrule.strip()
        schedule.next_due_date = _seek(
            schedule, _skipped(session, user, schedule), after=schedule.last_run_date
        )

    schedule.updated_at = utcnow()
    ScheduleRepository(session).add(schedule)
    session.commit()
    session.refresh(schedule)
    return schedule


def delete_schedule(session: Session, user: User, schedule_id: UUID) -> None:
    schedule = _get(session, user, schedule_id)
    repo = ScheduleRepository(session)
    # Occurrences already posted are real transactions — real money that really
    # moved. Deleting the template drops the provenance link, never the ledger.
    repo.clear_provenance(schedule.id)
    session.flush()
    repo.delete(schedule)
    session.commit()


# --- REC-3: upcoming ---------------------------------------------------------


def expand_occurrences(
    session: Session, user: User, *, until: date
) -> list[UpcomingOccurrence]:
    """Every occurrence between where each series currently stands and `until`,
    posted or not.

    The single expansion path: the bills view, the projected balance impact and
    the forecast (`services/reports.py`) all read this, so none of them can
    disagree with the others about what is due.
    """
    horizon = (until - today()).days
    if horizon > MAX_HORIZON_DAYS:
        raise UnprocessableError(
            f"`until` is too far out: at most {MAX_HORIZON_DAYS} days ahead."
        )

    repo = ScheduleRepository(session)
    schedules = repo.list(user.id, is_active=True)
    ids = [s.id for s in schedules]
    posted = repo.posted_dates(ids)
    skipped = repo.skipped_dates(user.id, ids)
    now = today()
    # A skip moves the cursor past it, so it would vanish from the list at
    # once. It stays visible ("Sautée", with undo) through its own month.
    shown_from = now.replace(day=1)

    occurrences: list[UpcomingOccurrence] = []
    for schedule in schedules:
        cursor = schedule.next_due_date
        # From where the series currently stands, so an overdue bill from last
        # week is still listed rather than silently dropped.
        dates = (
            recurrence.occurrences_between(
                schedule.rrule, schedule.dtstart, start=cursor, end=until
            )
            if cursor is not None
            else []
        )
        dates += [
            d
            for d in skipped[schedule.id]
            if shown_from <= d <= until and (cursor is None or d < cursor)
        ]
        for occurrence_date in dates:
            occurrences.append(
                UpcomingOccurrence(
                    schedule_id=schedule.id,
                    date=occurrence_date,
                    account_id=schedule.account_id,
                    amount=schedule.amount,
                    type=schedule.type,
                    category_id=schedule.category_id,
                    payee_id=schedule.payee_id,
                    description=schedule.description,
                    auto_post=schedule.auto_post,
                    is_overdue=occurrence_date <= now,
                    is_posted=occurrence_date in posted.get(schedule.id, set()),
                    is_skipped=occurrence_date in skipped[schedule.id],
                )
            )
    occurrences.sort(key=lambda o: (o.date, o.schedule_id))
    return occurrences


def pending_occurrences(
    session: Session, user: User, *, until: date
) -> list[UpcomingOccurrence]:
    """Only what is still outstanding. An occurrence already in the ledger has
    already moved the balance, so projecting it again would count it twice —
    and a skipped one is money that won't move (or came in by import)."""
    return [
        o
        for o in expand_occurrences(session, user, until=until)
        if not o.is_posted and not o.is_skipped
    ]


def upcoming(session: Session, user: User, *, until: date) -> UpcomingRead:
    occurrences = expand_occurrences(session, user, until=until)

    # Projected balance impact: only what is still to be posted moves anything,
    # since an already-posted occurrence is in the balance already.
    pending = [o for o in occurrences if not o.is_posted and not o.is_skipped]
    accounts = AccountRepository(session).list(user.id)
    balances = accounts_service.balances(session, user, accounts)
    impact = []
    for account in accounts:
        delta = sum(o.amount for o in pending if o.account_id == account.id)
        if delta == 0:
            continue
        current = balances[account.id]["balance"]
        impact.append(
            AccountImpact(
                account_id=account.id,
                current_balance=current,
                projected_balance=current + delta,
            )
        )

    return UpcomingRead(
        until=until,
        occurrences=occurrences,
        total_income=sum(o.amount for o in pending if o.type == TransactionType.INCOME),
        total_expense=sum(o.amount for o in pending if o.type == TransactionType.EXPENSE),
        impact=impact,
    )


# --- REC-2: posting (the one path) -------------------------------------------


def _skipped(session: Session, user: User, schedule: ScheduledTransaction) -> set[date]:
    return ScheduleRepository(session).skipped_dates(user.id, [schedule.id])[schedule.id]


def _seek(schedule: ScheduledTransaction, skipped: set[date], *, after: date | None) -> date | None:
    """The first occurrence after `after` that isn't skipped — where the
    series stands. Terminates: `skipped` is finite."""
    found = recurrence.next_occurrence_after(schedule.rrule, schedule.dtstart, after=after)
    while found is not None and found in skipped:
        found = recurrence.next_occurrence_after(schedule.rrule, schedule.dtstart, after=found)
    return found


def _advance(schedule: ScheduledTransaction, posted_date: date, skipped: set[date]) -> None:
    schedule.last_run_date = max(posted_date, schedule.last_run_date or posted_date)
    schedule.next_due_date = _seek(schedule, skipped, after=schedule.last_run_date)
    schedule.updated_at = utcnow()


def post_occurrence(
    session: Session,
    user: User,
    schedule_id: UUID,
    *,
    occurrence_date: date | None = None,
    commit: bool = True,
) -> Transaction:
    """Materialise one occurrence as a real transaction.

    `commit=False` lets the `auto_post` sweep post a run of occurrences in one
    unit of work; the caller then commits once.
    """
    repo = ScheduleRepository(session)
    schedule = _get(session, user, schedule_id)
    if not schedule.is_active:
        raise UnprocessableError("This schedule is paused.")

    target = occurrence_date or schedule.next_due_date
    if target is None:
        raise UnprocessableError("This schedule has no occurrence left to post.")
    # An arbitrary date would let a client invent a bill the recurrence never
    # produced, so the date must actually be an occurrence of this rule.
    if not recurrence.occurrences_between(
        schedule.rrule, schedule.dtstart, start=target, end=target
    ):
        raise UnprocessableError(f"{target.isoformat()} is not an occurrence of this schedule.")
    skipped = _skipped(session, user, schedule)
    if target in skipped:
        raise UnprocessableError(
            f"The occurrence of {target.isoformat()} was skipped; restore it before posting."
        )

    # Ask before inserting. The unique index below is the actual guarantee, but
    # letting it fire costs the whole unit of work (a failed flush leaves the
    # session needing a rollback), and "already posted" is a normal thing for a
    # user to do — a double-click, or a sweep after a manual confirm.
    if repo.occurrence_exists(schedule.id, target):
        _advance(schedule, target, skipped)
        repo.add(schedule)
        if commit:
            session.commit()
        raise ConflictError(f"The occurrence of {target.isoformat()} has already been posted.")

    transaction = Transaction(
        user_id=user.id,
        account_id=schedule.account_id,
        date=target,
        amount=schedule.amount,
        type=schedule.type,
        category_id=schedule.category_id,
        payee_id=schedule.payee_id,
        description=schedule.description,
        scheduled_id=schedule.id,
        # A posted occurrence is an ordinary transaction in every other
        # respect, so it carries a fingerprint like any manual entry and can be
        # matched/reconciled against the bank's own copy of the same debit.
        fingerprint=fingerprint_for(
            schedule.account_id, target, schedule.amount, schedule.description
        ),
    )
    TransactionRepository(session).add(transaction)
    _advance(schedule, target, skipped)
    repo.add(schedule)
    # If two requests race past the check above, the partial unique index on
    # `(scheduled_id, date)` still refuses the second one — the guarantee is
    # the constraint, not the check.
    session.flush()

    if commit:
        session.commit()
        session.refresh(transaction)
    return transaction


def run_auto_post(
    session: Session, user: User, *, as_of: date | None = None
) -> list[Transaction]:
    """Post every due occurrence of this user's `auto_post` schedules.

    Safe to run repeatedly and safe to miss a day: it catches up by walking
    every occurrence from where the series stands up to `as_of`, and the unique
    index absorbs anything already posted.
    """
    cutoff = as_of or today()
    repo = ScheduleRepository(session)
    posted: list[Transaction] = []

    for schedule in repo.list_due(user.id, on_or_before=cutoff):
        if not schedule.auto_post:
            continue
        skipped = _skipped(session, user, schedule)
        due = recurrence.occurrences_between(
            schedule.rrule, schedule.dtstart, start=schedule.next_due_date, end=cutoff
        )
        for occurrence_date in due:
            if occurrence_date in skipped:
                continue
            try:
                posted.append(
                    post_occurrence(
                        session, user, schedule.id, occurrence_date=occurrence_date, commit=False
                    )
                )
            except ConflictError:
                # Already in the ledger (a previous partial run). Move the
                # cursor past it so the sweep doesn't stall on it forever.
                _advance(schedule, occurrence_date, skipped)
                repo.add(schedule)

    session.commit()
    for transaction in posted:
        session.refresh(transaction)
    return posted


# --- REC-6: skipping one occurrence -------------------------------------------


def skip_occurrence(
    session: Session, user: User, schedule_id: UUID, occurrence_date: date
) -> ScheduledTransaction:
    """Set one outstanding occurrence aside — typically because the bank import
    already brought that month's bill in. Idempotent. A skip at the cursor
    moves the cursor on, exactly as posting would, minus the transaction."""
    repo = ScheduleRepository(session)
    schedule = _get(session, user, schedule_id)
    if not recurrence.occurrences_between(
        schedule.rrule, schedule.dtstart, start=occurrence_date, end=occurrence_date
    ):
        raise UnprocessableError(
            f"{occurrence_date.isoformat()} is not an occurrence of this schedule."
        )
    if repo.get_skip(user.id, schedule.id, occurrence_date) is not None:
        return schedule
    if repo.occurrence_exists(schedule.id, occurrence_date):
        raise UnprocessableError(
            f"The occurrence of {occurrence_date.isoformat()} is already posted; "
            "delete that transaction instead."
        )
    if schedule.next_due_date is None or occurrence_date < schedule.next_due_date:
        raise UnprocessableError(
            f"The occurrence of {occurrence_date.isoformat()} is no longer outstanding."
        )

    repo.add_skip(
        ScheduledOccurrenceSkip(user_id=user.id, scheduled_id=schedule.id, date=occurrence_date)
    )
    if occurrence_date == schedule.next_due_date:
        skipped = _skipped(session, user, schedule) | {occurrence_date}
        schedule.next_due_date = _seek(schedule, skipped, after=occurrence_date)
    schedule.updated_at = utcnow()
    repo.add(schedule)
    session.commit()
    session.refresh(schedule)
    return schedule


def restore_occurrence(
    session: Session, user: User, schedule_id: UUID, occurrence_date: date
) -> ScheduledTransaction:
    """Undo a skip. Idempotent. A restored occurrence the cursor had already
    moved past becomes the one due again — unless a later occurrence has been
    posted since, which settles everything before it."""
    repo = ScheduleRepository(session)
    schedule = _get(session, user, schedule_id)
    skip = repo.get_skip(user.id, schedule.id, occurrence_date)
    if skip is None:
        return schedule
    repo.delete_skip(skip)
    behind_cursor = schedule.next_due_date is None or occurrence_date < schedule.next_due_date
    after_last_post = schedule.last_run_date is None or occurrence_date > schedule.last_run_date
    if behind_cursor and after_last_post:
        schedule.next_due_date = occurrence_date
    schedule.updated_at = utcnow()
    repo.add(schedule)
    session.commit()
    session.refresh(schedule)
    return schedule


# --- REC-4: detection --------------------------------------------------------
#
# Detection is *read-only over the ledger*: it proposes, and the ordinary
# `create_schedule` above is the only thing that writes. That is what keeps a
# detected schedule subject to exactly the same validation as a declared one.


def _signature(txn_type: TransactionType, kind: str, value: str) -> str:
    """A stable, URL-safe handle for a group. Hashed rather than the raw
    description because it travels in a path segment and a bank string is full
    of spaces and slashes."""
    return hashlib.sha256(f"{txn_type.value}|{kind}|{value}".encode()).hexdigest()


def _group_key(
    *,
    txn_type: TransactionType,
    payee_id: UUID | None,
    description: str | None,
    original_description: str | None = None,
) -> tuple[TransactionType, str, str] | None:
    """What counts as "the same recurring thing".

    The payee when there is one — it already survives the bank's varying
    strings (RULE-3 normalisation put it there). Otherwise the *normalised*
    description, the same uppercase/accent-stripped/digit-stripped form dedup
    and the rules engine match on, so `CB NETFLIX 4412` and `CB NETFLIX 9981`
    are one series rather than two singletons.
    """
    if payee_id is not None:
        return (txn_type, "payee", str(payee_id))
    text = normalise(original_description or description or "")[0]
    return (txn_type, "desc", text) if text else None


def _schedule_signatures(schedules: list[ScheduledTransaction]) -> set[str]:
    """The groups already covered by a declared schedule. Detection stays quiet
    about those — including paused ones: a paused schedule is a decision the
    user made, not a gap to fill."""
    keys = (
        _group_key(txn_type=s.type, payee_id=s.payee_id, description=s.description)
        for s in schedules
    )
    return {_signature(*key) for key in keys if key is not None}


def suggest_recurring(
    session: Session,
    user: User,
    *,
    lookback_months: int = detection.DEFAULT_LOOKBACK_MONTHS,
) -> RecurringSuggestionsRead:
    """REC-4 — recurrences the ledger shows but nobody declared."""
    now = today()
    since = now - relativedelta(months=lookback_months)

    repo = DetectionRepository(session)
    hidden = repo.dismissed_signatures(user.id) | _schedule_signatures(
        ScheduleRepository(session).list(user.id)
    )

    groups: dict[tuple[TransactionType, str, str], list[_Charge]] = defaultdict(list)
    for (
        payee_id,
        description,
        original,
        account_id,
        category_id,
        txn_type,
        when,
        amount,
    ) in repo.charges(user.id, since=since):
        key = _group_key(
            txn_type=txn_type,
            payee_id=payee_id,
            description=description,
            original_description=original,
        )
        if key is None:
            continue
        groups[key].append(
            _Charge(
                date=when,
                amount=amount,
                account_id=account_id,
                category_id=category_id,
                payee_id=payee_id,
                label=description or original or key[2],
            )
        )

    payee_names = {p.id: p.name for p in PayeeRepository(session).list(user.id)}

    suggestions: list[RecurringSuggestionRead] = []
    for key, charges in groups.items():
        signature = _signature(*key)
        if signature in hidden or len(charges) < detection.MIN_OCCURRENCES:
            continue

        series = detection.analyse([(c.date, c.amount) for c in charges], today=now)
        if series is None:
            continue

        latest = charges[-1]
        annual = series.amount * series.cadence.occurrences_per_year
        suggestions.append(
            RecurringSuggestionRead(
                signature=signature,
                label=payee_names.get(latest.payee_id) if latest.payee_id else latest.label,
                type=key[0],
                # The account and category it *usually* lands in: a charge that
                # moved banks once shouldn't decide where the schedule points.
                account_id=_modal(c.account_id for c in charges),
                category_id=_modal(c.category_id for c in charges),
                payee_id=latest.payee_id,
                description=payee_names.get(latest.payee_id) if latest.payee_id else latest.label,
                amount=series.amount,
                amount_varies=series.amount_varies,
                rrule=series.rrule,
                rrule_label=recurrence.describe(series.rrule),
                # Not the first occurrence: see `detection`'s rule 2 — a series
                # that starts in the past would auto-post its own history.
                dtstart=series.next_expected_date,
                next_expected_date=series.next_expected_date,
                first_seen=series.first_seen,
                last_seen=series.last_seen,
                occurrences=series.occurrences,
                occurrences_per_year=series.cadence.occurrences_per_year,
                monthly_cost=divide_centimes(annual, 12),
                confidence=series.confidence,
            )
        )

    # Best case first, then costliest — an expense's monthly cost is negative,
    # so ascending is descending in money terms.
    suggestions.sort(key=lambda s: (-s.confidence, s.monthly_cost, s.label))
    return RecurringSuggestionsRead(
        as_of=now,
        since=since,
        lookback_months=lookback_months,
        suggestions=suggestions[:MAX_SUGGESTIONS],
    )


def dismiss_suggestion(session: Session, user: User, signature: str) -> None:
    """"Stop suggesting this." Idempotent: dismissing twice is the same no."""
    repo = DetectionRepository(session)
    if repo.get_dismissal(user.id, signature) is None:
        repo.add_dismissal(RecurringSuggestionDismissal(user_id=user.id, signature=signature))
        session.commit()


def restore_suggestion(session: Session, user: User, signature: str) -> None:
    """Undo a dismissal — the "Annuler" next to it. Also idempotent: a
    suggestion that was never dismissed is already restored."""
    repo = DetectionRepository(session)
    dismissal = repo.get_dismissal(user.id, signature)
    if dismissal is not None:
        repo.delete_dismissal(dismissal)
        session.commit()
