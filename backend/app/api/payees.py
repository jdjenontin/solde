from uuid import UUID

from fastapi import APIRouter, Query

from app.core.deps import CurrentUser, DbSession
from app.schemas.payees import (
    PayeeAliasCreate,
    PayeeAliasRead,
    PayeeCreate,
    PayeeMerge,
    PayeeMergeResult,
    PayeeRead,
    PayeeUpdate,
)
from app.services import payees as payees_service
from app.services import rules as rules_service

router = APIRouter(prefix="/payees", tags=["payees"])


@router.get("", response_model=list[PayeeRead])
def list_payees(
    user: CurrentUser,
    session: DbSession,
    search: str | None = Query(default=None),
) -> list[PayeeRead]:
    payees = payees_service.list_payees(session, user, search=search)
    return payees_service.to_reads(session, user, payees)


@router.post("", response_model=PayeeRead, status_code=201)
def create_payee(
    body: PayeeCreate,
    user: CurrentUser,
    session: DbSession,
) -> PayeeRead:
    payee = payees_service.create_payee(session, user, body)
    return payees_service.to_reads(session, user, [payee])[0]


@router.patch("/{payee_id}", response_model=PayeeRead)
def update_payee(
    payee_id: UUID,
    body: PayeeUpdate,
    user: CurrentUser,
    session: DbSession,
) -> PayeeRead:
    payee = payees_service.update_payee(session, user, payee_id, body)
    return payees_service.to_reads(session, user, [payee])[0]


@router.post("/{payee_id}/merge", response_model=PayeeMergeResult)
def merge_payees(
    payee_id: UUID,
    body: PayeeMerge,
    user: CurrentUser,
    session: DbSession,
) -> PayeeMergeResult:
    """Fold the `source_payee_ids` into `{payee_id}`, which survives."""
    payee, merged_ids, repointed = payees_service.merge_payees(
        session, user, payee_id, body.source_payee_ids
    )
    return PayeeMergeResult(
        payee=payees_service.to_reads(session, user, [payee])[0],
        merged_payee_ids=merged_ids,
        transactions_repointed=repointed,
    )


@router.get("/{payee_id}/aliases", response_model=list[PayeeAliasRead])
def list_aliases(
    payee_id: UUID,
    user: CurrentUser,
    session: DbSession,
) -> list[PayeeAliasRead]:
    payees_service.get_payee(session, user, payee_id)  # 404s if it isn't theirs
    aliases = rules_service.list_aliases(session, user, payee_id=payee_id)
    return [PayeeAliasRead.model_validate(a, from_attributes=True) for a in aliases]


@router.post("/{payee_id}/aliases", response_model=PayeeAliasRead, status_code=201)
def create_alias(
    payee_id: UUID,
    body: PayeeAliasCreate,
    user: CurrentUser,
    session: DbSession,
) -> PayeeAliasRead:
    """RULE-3 — teach the importer that a messy bank string means this payee."""
    alias = rules_service.create_alias(
        session, user, payee_id, pattern=body.pattern, match_type=body.match_type
    )
    return PayeeAliasRead.model_validate(alias, from_attributes=True)


@router.delete("/{payee_id}/aliases/{alias_id}", status_code=204)
def delete_alias(
    payee_id: UUID,
    alias_id: UUID,
    user: CurrentUser,
    session: DbSession,
) -> None:
    rules_service.delete_alias(session, user, alias_id)
