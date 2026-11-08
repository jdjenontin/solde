from uuid import UUID

from sqlmodel import Session

from app.core.errors import ConflictError, UnprocessableError
from app.models._util import utcnow
from app.models.payee import Payee
from app.models.user import User
from app.repositories.payees import PayeeRepository
from app.repositories.rules import PayeeAliasRepository
from app.repositories.transactions import TransactionRepository
from app.schemas.payees import PayeeCreate, PayeeRead, PayeeUpdate
from app.services import rules as rules_service


def list_payees(session: Session, user: User, *, search: str | None = None) -> list[Payee]:
    return PayeeRepository(session).list(user.id, search=search)


def get_payee(session: Session, user: User, payee_id: UUID) -> Payee:
    return PayeeRepository(session).require(user.id, payee_id)


def to_reads(session: Session, user: User, payees: list[Payee]) -> list[PayeeRead]:
    usage = TransactionRepository(session).payee_usage(user.id, [p.id for p in payees])
    reads = []
    for payee in payees:
        count, last = usage.get(payee.id, (0, None))
        reads.append(
            PayeeRead.model_validate(
                {**payee.model_dump(), "transaction_count": count, "last_used": last}
            )
        )
    return reads


def create_payee(session: Session, user: User, data: PayeeCreate) -> Payee:
    repo = PayeeRepository(session)
    if repo.get_by_name(user.id, data.name) is not None:
        raise ConflictError(f"A payee named {data.name!r} already exists.")

    payee = Payee(user_id=user.id, name=data.name, default_category_id=data.default_category_id)
    repo.add(payee)
    session.commit()
    session.refresh(payee)
    return payee


def update_payee(session: Session, user: User, payee_id: UUID, data: PayeeUpdate) -> Payee:
    repo = PayeeRepository(session)
    payee = get_payee(session, user, payee_id)

    updates = data.model_dump(exclude_unset=True)
    new_name = updates.get("name")
    if new_name is not None and new_name != payee.name:
        existing = repo.get_by_name(user.id, new_name)
        if existing is not None and existing.id != payee.id:
            raise ConflictError(f"A payee named {new_name!r} already exists.")

    for field, value in updates.items():
        setattr(payee, field, value)
    payee.updated_at = utcnow()
    repo.add(payee)
    session.commit()
    session.refresh(payee)
    return payee


def merge_payees(
    session: Session, user: User, target_payee_id: UUID, source_payee_ids: list[UUID]
) -> tuple[Payee, list[UUID], int]:
    """Fold `source_payee_ids` into `target_payee_id`: repoint every
    transaction, then delete the sources. This is the one path allowed to
    delete a payee (`docs/api.md` §4 forbids a bare `DELETE` because
    payees are referenced by ledger history) — it removes those references
    first, so no transaction is ever orphaned.

    The target keeps its own `default_category_id`. Adopting a source's would
    be guesswork when several disagree, and the import-time learning
    (`docs/import.md` §8) re-derives it from the merged history
    anyway.

    Whole thing is one transaction: a failure part-way leaves the sources and
    their transactions untouched rather than half-merged.
    """
    target = get_payee(session, user, target_payee_id)

    seen: set[UUID] = set()
    sources: list[Payee] = []
    for source_id in source_payee_ids:
        if source_id == target.id:
            raise UnprocessableError("Cannot merge a payee into itself.")
        if source_id in seen:
            continue
        seen.add(source_id)
        sources.append(get_payee(session, user, source_id))

    repo = PayeeRepository(session)
    source_ids = [s.id for s in sources]
    repointed = TransactionRepository(session).repoint_payee(user.id, source_ids, target.id)
    # Aliases follow their payee rather than being cascaded away with it: what
    # the importer already learned about these bank strings stays true, it just
    # points at the survivor now.
    PayeeAliasRepository(session).repoint(user.id, source_ids, target.id)
    for source in sources:
        # RULE-3's learning loop: the merged-away name becomes an alias for the
        # survivor, so the next import resolves that bank string on its own
        # instead of creating the same mess again. Deliberately before the
        # delete, and best-effort — it must never fail the merge.
        rules_service.seed_alias_from_merge(session, user, name=source.name, payee_id=target.id)
        repo.delete(source)
    session.commit()
    session.refresh(target)
    return target, source_ids, repointed


def resolve_payee(
    session: Session, user: User, *, payee_id: UUID | None, payee_name: str | None
) -> UUID | None:
    """Inline get-or-create: `payee_id` is used directly (must belong to the
    user); otherwise `payee_name` resolves to an existing payee or creates
    one. Neither given means no payee — a valid, optional state."""
    if payee_id is not None:
        return get_payee(session, user, payee_id).id

    if not payee_name:
        return None

    repo = PayeeRepository(session)
    existing = repo.get_by_name(user.id, payee_name)
    if existing is not None:
        return existing.id

    payee = repo.add(Payee(user_id=user.id, name=payee_name))
    session.flush()
    return payee.id
