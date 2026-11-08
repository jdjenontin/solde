from uuid import UUID

from fastapi import APIRouter

from app.core.deps import CurrentUser, DbSession
from app.schemas.rules import (
    RuleApplyRequest,
    RuleApplyResult,
    RuleCreate,
    RulePreviewRead,
    RulePreviewRequest,
    RuleRead,
    RuleUpdate,
    to_read,
)
from app.services import rules as rules_service
from app.services import transactions as transactions_service

router = APIRouter(prefix="/rules", tags=["rules"])


@router.get("", response_model=list[RuleRead])
def list_rules(
    user: CurrentUser,
    session: DbSession,
) -> list[RuleRead]:
    """In evaluation order: priority ascending, then age. The first rule whose
    conditions all match wins."""
    rules = rules_service.list_rules(session, user)
    counts = rules_service.match_counts(session, user, rules)
    return [to_read(r, counts[r.id]) for r in rules]


@router.post("", response_model=RuleRead, status_code=201)
def create_rule(
    body: RuleCreate,
    user: CurrentUser,
    session: DbSession,
) -> RuleRead:
    return to_read(rules_service.create_rule(session, user, body))


@router.post("/preview", response_model=RulePreviewRead)
def preview_rule(body: RulePreviewRequest, user: CurrentUser, session: DbSession) -> RulePreviewRead:
    """What these conditions would match in the existing ledger — before saving."""
    count, sample = rules_service.preview(session, user, body.conditions)
    return RulePreviewRead(
        match_count=count, sample=transactions_service.to_reads(session, sample)
    )


@router.post("/apply", response_model=RuleApplyResult)
def apply_rules(
    body: RuleApplyRequest,
    user: CurrentUser,
    session: DbSession,
) -> RuleApplyResult:
    """RULE-2 — run the active rules back over existing transactions. Always
    explicit and filtered; `dry_run` reports what would change without writing."""
    return rules_service.apply_to_existing(session, user, body)


@router.patch("/{rule_id}", response_model=RuleRead)
def update_rule(
    rule_id: UUID,
    body: RuleUpdate,
    user: CurrentUser,
    session: DbSession,
) -> RuleRead:
    return to_read(rules_service.update_rule(session, user, rule_id, body))


@router.delete("/{rule_id}", status_code=204)
def delete_rule(
    rule_id: UUID,
    user: CurrentUser,
    session: DbSession,
) -> None:
    rules_service.delete_rule(session, user, rule_id)
