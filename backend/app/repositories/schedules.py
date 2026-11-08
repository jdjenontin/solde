from datetime import date
from uuid import UUID

from sqlalchemy import select as sa_select
from sqlmodel import select

from app.models.scheduled import ScheduledOccurrenceSkip, ScheduledTransaction
from app.models.transaction import Transaction
from app.repositories.base import ScopedRepository


class ScheduleRepository(ScopedRepository[ScheduledTransaction]):
    model = ScheduledTransaction
    label = "Schedule"
    # NULLs last so exhausted/paused schedules sink below the ones that still
    # have a next date.
    default_order = (
        ScheduledTransaction.next_due_date.is_(None),
        ScheduledTransaction.next_due_date,
    )

    def list(self, user_id: UUID, *, is_active: bool | None = None) -> list[ScheduledTransaction]:
        return self.all(
            user_id,
            *([ScheduledTransaction.is_active == is_active] if is_active is not None else []),
        )

    def list_due(self, user_id: UUID | None, *, on_or_before: date) -> list[ScheduledTransaction]:
        """Active schedules whose cached next occurrence has come round. The
        `auto_post` job passes `user_id=None` to sweep every user at once."""
        stmt = select(ScheduledTransaction).where(
            ScheduledTransaction.is_active.is_(True),
            ScheduledTransaction.next_due_date.is_not(None),
            ScheduledTransaction.next_due_date <= on_or_before,
        )
        if user_id is not None:
            stmt = stmt.where(ScheduledTransaction.user_id == user_id)
        return list(self.session.exec(stmt.order_by(ScheduledTransaction.next_due_date)))

    def posted_dates(self, schedule_ids: list[UUID]) -> dict[UUID, set[date]]:
        """Which occurrences already made it into the ledger, per schedule —
        so the upcoming view can mark them settled instead of offering a
        confirm the unique index would reject."""
        if not schedule_ids:
            return {}
        rows = self.session.exec(
            sa_select(Transaction.scheduled_id, Transaction.date).where(
                Transaction.scheduled_id.in_(schedule_ids)
            )
        ).all()
        posted: dict[UUID, set[date]] = {schedule_id: set() for schedule_id in schedule_ids}
        for scheduled_id, occurrence_date in rows:
            posted[scheduled_id].add(occurrence_date)
        return posted

    def occurrence_exists(self, schedule_id: UUID, occurrence_date: date) -> bool:
        """Whether this occurrence is already in the ledger. Checked before the
        insert so the ordinary double-click path returns a clean 409 instead of
        a failed flush, which would poison the whole unit of work."""
        return (
            self.session.exec(
                sa_select(Transaction.id).where(
                    Transaction.scheduled_id == schedule_id,
                    Transaction.date == occurrence_date,
                )
            ).first()
            is not None
        )

    def clear_provenance(self, schedule_id: UUID) -> int:
        """Detach posted occurrences from a schedule being deleted. The
        transactions themselves stay — they are real money that really moved;
        only the link to the (now gone) template is dropped."""
        transactions = list(
            self.session.exec(select(Transaction).where(Transaction.scheduled_id == schedule_id))
        )
        for transaction in transactions:
            transaction.scheduled_id = None
            self.session.add(transaction)
        return len(transactions)

    def skipped_dates(self, user_id: UUID, schedule_ids: list[UUID]) -> dict[UUID, set[date]]:
        """Which occurrences the user set aside, per schedule."""
        skipped: dict[UUID, set[date]] = {schedule_id: set() for schedule_id in schedule_ids}
        if not schedule_ids:
            return skipped
        rows = self.session.exec(
            sa_select(ScheduledOccurrenceSkip.scheduled_id, ScheduledOccurrenceSkip.date).where(
                ScheduledOccurrenceSkip.user_id == user_id,
                ScheduledOccurrenceSkip.scheduled_id.in_(schedule_ids),
            )
        ).all()
        for scheduled_id, occurrence_date in rows:
            skipped[scheduled_id].add(occurrence_date)
        return skipped

    def get_skip(
        self, user_id: UUID, schedule_id: UUID, occurrence_date: date
    ) -> ScheduledOccurrenceSkip | None:
        return self.session.exec(
            select(ScheduledOccurrenceSkip).where(
                ScheduledOccurrenceSkip.user_id == user_id,
                ScheduledOccurrenceSkip.scheduled_id == schedule_id,
                ScheduledOccurrenceSkip.date == occurrence_date,
            )
        ).first()

    def add_skip(self, skip: ScheduledOccurrenceSkip) -> None:
        self.session.add(skip)

    def delete_skip(self, skip: ScheduledOccurrenceSkip) -> None:
        self.session.delete(skip)
