"""All SQLModel table classes, imported here so Alembic's
`target_metadata = SQLModel.metadata` sees the full schema."""

from app.models.account import Account
from app.models.attachment import Attachment, AttachmentBlob
from app.models.backup_run import BackupRun
from app.models.category import Category, CategoryAllocation
from app.models.goal import SavingsGoal
from app.models.import_draft import ImportDraft
from app.models.loan import LoanDetails
from app.models.notification import Notification
from app.models.payee import Payee
from app.models.reconciliation import Reconciliation
from app.models.rule import PayeeAlias, Rule
from app.models.saved_search import SavedSearch
from app.models.scheduled import (
    RecurringSuggestionDismissal,
    ScheduledOccurrenceSkip,
    ScheduledTransaction,
)
from app.models.tag import Tag, TransactionTag
from app.models.transaction import Transaction, TransactionSplit
from app.models.user import User
from app.models.valuation import AccountValuation

__all__ = [
    "Account",
    "AccountValuation",
    "Attachment",
    "AttachmentBlob",
    "BackupRun",
    "Category",
    "CategoryAllocation",
    "ImportDraft",
    "LoanDetails",
    "Notification",
    "Payee",
    "PayeeAlias",
    "Reconciliation",
    "RecurringSuggestionDismissal",
    "Rule",
    "SavedSearch",
    "SavingsGoal",
    "ScheduledOccurrenceSkip",
    "ScheduledTransaction",
    "Tag",
    "Transaction",
    "TransactionSplit",
    "TransactionTag",
    "User",
]
