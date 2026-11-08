"""Data access for REC-4 — the ledger scan detection mines, and the memory of
what the user has already said no to."""

from datetime import date
from uuid import UUID

from sqlalchemy import select as sa_select
from sqlmodel import Session, select

from app.models.account import Account
from app.models.enums import TransactionType
from app.models.scheduled import RecurringSuggestionDismissal
from app.models.transaction import Transaction


class DetectionRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def charges(
        self, user_id: UUID, *, since: date
    ) -> list[
        tuple[UUID | None, str | None, str | None, UUID, UUID | None, TransactionType, date, int]
    ]:
        """Everything detection is allowed to learn from, oldest first.

        Four exclusions, each a different kind of false positive:

        - **transfers** move your own money and are already paired;
        - **split parents** carry no single category, so a schedule built from
          one couldn't be created (v2.1 schedules are single-category);
        - **rows with a `scheduled_id`** came *from* a schedule — detecting
          them would suggest re-declaring what is already declared;
        - **archived accounts** are not somewhere new money will move.
        """
        rows = self.session.exec(
            sa_select(
                Transaction.payee_id,
                Transaction.description,
                Transaction.original_description,
                Transaction.account_id,
                Transaction.category_id,
                Transaction.type,
                Transaction.date,
                Transaction.amount,
            )
            .join(Account, Account.id == Transaction.account_id)
            .where(
                Transaction.user_id == user_id,
                Transaction.date >= since,
                Transaction.type.in_((TransactionType.EXPENSE, TransactionType.INCOME)),
                Transaction.is_split.is_(False),
                Transaction.scheduled_id.is_(None),
                Account.is_active.is_(True),
            )
            .order_by(Transaction.date, Transaction.created_at)
        ).all()
        return [
            (payee_id, description, original, account_id, category_id, txn_type, when, int(amount))
            for payee_id, description, original, account_id, category_id, txn_type, when, amount in rows
        ]

    def dismissed_signatures(self, user_id: UUID) -> set[str]:
        rows = self.session.exec(
            sa_select(RecurringSuggestionDismissal.signature).where(
                RecurringSuggestionDismissal.user_id == user_id
            )
        ).all()
        # A single-column select still yields Rows, and a set of one-tuples
        # matches no signature at all — the failure mode is a dismissal that
        # silently does nothing.
        return {signature for (signature,) in rows}

    def get_dismissal(self, user_id: UUID, signature: str) -> RecurringSuggestionDismissal | None:
        return self.session.exec(
            select(RecurringSuggestionDismissal).where(
                RecurringSuggestionDismissal.user_id == user_id,
                RecurringSuggestionDismissal.signature == signature,
            )
        ).first()

    def add_dismissal(
        self, dismissal: RecurringSuggestionDismissal
    ) -> RecurringSuggestionDismissal:
        self.session.add(dismissal)
        return dismissal

    def delete_dismissal(self, dismissal: RecurringSuggestionDismissal) -> None:
        self.session.delete(dismissal)
