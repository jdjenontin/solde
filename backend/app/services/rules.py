"""RULE-1/2/3 — the rules engine and payee normalisation.

Three entry points into the same matcher, which is the point of the feature:
the same rule that categorises a bank import also categorises the row you type
in by hand, and can be run back over history on demand.

- **Import** (`imports.create_preview`): before the preview is built, so what
  the user reviews already reflects their rules.
- **Manual entry** (`transactions.create_transaction`): fills only what the
  user left blank — a rule never overrides something they typed.
- **Retroactive** (`POST /rules/apply`): explicit, filtered, never automatic.

`match_rule` is deliberately pure (no session, no ORM): the whole priority /
first-match-wins contract is unit-testable without a database.
"""

import re
from dataclasses import dataclass
from uuid import UUID

from sqlmodel import Session

from app.core.errors import NotFoundError, UnprocessableError
from app.models._util import utcnow
from app.models.enums import CategoryType, TransactionType
from app.models.rule import PayeeAlias, Rule
from app.models.transaction import Transaction
from app.models.user import User
from app.repositories.categories import CategoryRepository
from app.repositories.payees import PayeeRepository
from app.repositories.rules import PayeeAliasRepository, RuleRepository
from app.repositories.tags import TagRepository
from app.repositories.transactions import TransactionRepository
from app.schemas.rules import (
    RuleActions,
    RuleApplyChange,
    RuleApplyRequest,
    RuleApplyResult,
    RuleCondition,
    RuleCreate,
    RuleField,
    RuleOperator,
    RuleUpdate,
)
from app.services.import_parsing import normalise

MATCH_TYPES = ("CONTAINS", "EXACT")


@dataclass
class RuleSubject:
    """What a rule is tested against — the same shape whether it came from a
    CSV row, a manual entry form, or an existing ledger row."""

    amount: int
    #: Free-text description as it will be stored.
    description: str
    #: The payee's name, when one is already resolved.
    payee_name: str | None = None


def _normalised(text: str | None) -> str:
    if not text:
        return ""
    normalised_desc, _ = normalise(text)
    return normalised_desc


def _subject_text(subject: RuleSubject, field: RuleField) -> str:
    if field is RuleField.PAYEE:
        return _normalised(subject.payee_name)
    return _normalised(subject.description)


def _condition_matches(condition: RuleCondition, subject: RuleSubject) -> bool:
    if condition.field is RuleField.AMOUNT:
        if condition.op is RuleOperator.EQUALS:
            return subject.amount == condition.value
        low, high = condition.amount_min, condition.amount_max
        # Signed centimes throughout, so a range over expenses is written with
        # negative bounds (-5000..-1000) and compares the natural way.
        if low is not None and subject.amount < low:
            return False
        return not (high is not None and subject.amount > high)

    haystack = _subject_text(subject, condition.field)
    needle = _normalised(str(condition.value))
    if not haystack:
        return False
    if condition.op is RuleOperator.CONTAINS:
        return needle in haystack
    if condition.op is RuleOperator.EQUALS:
        return haystack == needle
    # REGEX runs against the same normalised text as the other text operators,
    # so one rule form doesn't quietly see different input from another. The
    # pattern was compiled at save time, so it cannot be broken here.
    return re.search(str(condition.value), haystack, re.IGNORECASE) is not None


def match_rule(rules: list[Rule], subject: RuleSubject) -> Rule | None:
    """First rule whose conditions **all** match, in repository order
    (priority, then created_at). Inactive rules are the caller's to filter."""
    for rule in rules:
        if _matches([RuleCondition.model_validate(c) for c in rule.conditions], subject):
            return rule
    return None


def actions_of(rule: Rule) -> RuleActions:
    return RuleActions.model_validate(rule.actions)


# --- validation --------------------------------------------------------------


def _validate_actions(session: Session, user: User, actions: RuleActions) -> None:
    """Every id a rule points at must exist and be the user's, checked when the
    rule is saved. A rule referencing a deleted category would otherwise fail
    silently, mid-import, on rows the user is about to accept."""
    if (
        actions.set_category_id is not None
        and CategoryRepository(session).get(user.id, actions.set_category_id) is None
    ):
        raise NotFoundError("Category not found.")
    if (
        actions.set_payee_id is not None
        and PayeeRepository(session).get(user.id, actions.set_payee_id) is None
    ):
        raise NotFoundError("Payee not found.")
    tags = TagRepository(session)
    for tag_id in actions.add_tag_ids:
        if tags.get(user.id, tag_id) is None:
            raise NotFoundError(f"Tag {tag_id} not found.")


# --- CRUD --------------------------------------------------------------------


def list_rules(session: Session, user: User) -> list[Rule]:
    return RuleRepository(session).list(user.id)


def _subjects(
    session: Session, user: User, transactions: list[Transaction]
) -> list[tuple[Transaction, RuleSubject]]:
    """The rows a rule can act on, as rule subjects. Transfers carry no
    category and splits carry theirs on the lines; a rule that set one would
    break either invariant, so neither is a subject."""
    payee_names = {p.id: p.name for p in PayeeRepository(session).list(user.id)}
    return [
        (
            txn,
            RuleSubject(
                amount=txn.amount,
                description=txn.description or txn.original_description or "",
                payee_name=payee_names.get(txn.payee_id) if txn.payee_id else None,
            ),
        )
        for txn in transactions
        if txn.type != TransactionType.TRANSFER and not txn.is_split
    ]


def _ledger_subjects(session: Session, user: User) -> list[tuple[Transaction, RuleSubject]]:
    return _subjects(session, user, TransactionRepository(session).list_for_rule_apply(user.id))


def _matches(conditions: list[RuleCondition], subject: RuleSubject) -> bool:
    return bool(conditions) and all(_condition_matches(c, subject) for c in conditions)


def match_counts(session: Session, user: User, rules: list[Rule]) -> dict[UUID, int]:
    """How many existing transactions each rule's conditions match — on its
    own, whatever its priority (the "134 fois" on the rules page)."""
    subjects = [subject for _, subject in _ledger_subjects(session, user)]
    counts = {}
    for rule in rules:
        conditions = [RuleCondition.model_validate(c) for c in rule.conditions]
        counts[rule.id] = sum(1 for s in subjects if _matches(conditions, s))
    return counts


def preview(
    session: Session, user: User, conditions: list[RuleCondition], *, sample_size: int = 5
) -> tuple[int, list[Transaction]]:
    """The rule editor's "matches N existing transactions", before saving:
    the count, plus the most recent few."""
    hits = [txn for txn, s in _ledger_subjects(session, user) if _matches(conditions, s)]
    hits.sort(key=lambda t: (t.date, t.id), reverse=True)
    return len(hits), hits[:sample_size]


def get_rule(session: Session, user: User, rule_id: UUID) -> Rule:
    rule = RuleRepository(session).require(user.id, rule_id)
    return rule


def create_rule(session: Session, user: User, data: RuleCreate) -> Rule:
    _validate_actions(session, user, data.actions)
    rule = Rule(
        user_id=user.id,
        name=data.name,
        priority=data.priority,
        is_active=data.is_active,
        conditions=[c.model_dump(mode="json") for c in data.conditions],
        actions=data.actions.model_dump(mode="json"),
    )
    RuleRepository(session).add(rule)
    session.commit()
    session.refresh(rule)
    return rule


def update_rule(session: Session, user: User, rule_id: UUID, data: RuleUpdate) -> Rule:
    rule = get_rule(session, user, rule_id)
    updates = data.model_dump(exclude_unset=True)

    if data.actions is not None:
        _validate_actions(session, user, data.actions)
        updates["actions"] = data.actions.model_dump(mode="json")
    if data.conditions is not None:
        updates["conditions"] = [c.model_dump(mode="json") for c in data.conditions]

    for field_name, value in updates.items():
        setattr(rule, field_name, value)
    rule.updated_at = utcnow()
    RuleRepository(session).add(rule)
    session.commit()
    session.refresh(rule)
    return rule


def delete_rule(session: Session, user: User, rule_id: UUID) -> None:
    rule = get_rule(session, user, rule_id)
    RuleRepository(session).delete(rule)
    session.commit()


# --- RULE-3: payee aliases ----------------------------------------------------


def normalise_pattern(pattern: str) -> str:
    """Store what will actually be compared. A user typing `Leclerc` and a bank
    sending `CB LECLERC 4412` have to meet somewhere; that somewhere is the
    normalised form."""
    cleaned = _normalised(pattern)
    if not cleaned:
        raise UnprocessableError("Alias pattern is empty once normalised.")
    return cleaned


def list_aliases(session: Session, user: User, *, payee_id: UUID | None = None) -> list[PayeeAlias]:
    return PayeeAliasRepository(session).list(user.id, payee_id=payee_id)


def create_alias(
    session: Session, user: User, payee_id: UUID, *, pattern: str, match_type: str
) -> PayeeAlias:
    if match_type not in MATCH_TYPES:
        raise UnprocessableError(f"match_type must be one of {', '.join(MATCH_TYPES)}.")
    if PayeeRepository(session).get(user.id, payee_id) is None:
        raise NotFoundError("Payee not found.")

    normalised_pattern = normalise_pattern(pattern)
    repo = PayeeAliasRepository(session)
    existing = repo.get_by_pattern(user.id, normalised_pattern)
    if existing is not None:
        # One pattern, one payee — otherwise import has to guess which.
        raise UnprocessableError(
            f"The pattern {normalised_pattern!r} is already mapped to another payee."
        )

    alias = PayeeAlias(
        user_id=user.id,
        payee_id=payee_id,
        pattern=normalised_pattern,
        match_type=match_type,
    )
    repo.add(alias)
    session.commit()
    session.refresh(alias)
    return alias


def delete_alias(session: Session, user: User, alias_id: UUID) -> None:
    repo = PayeeAliasRepository(session)
    alias = repo.require(user.id, alias_id)
    repo.delete(alias)
    session.commit()


def match_alias(aliases: list[PayeeAlias], normalised_desc: str) -> PayeeAlias | None:
    """First alias that matches, in repository order (longest pattern first, so
    the most specific alias wins)."""
    if not normalised_desc:
        return None
    for alias in aliases:
        if alias.match_type == "EXACT":
            if normalised_desc == alias.pattern:
                return alias
        elif alias.pattern in normalised_desc:
            return alias
    return None


def seed_alias_from_merge(session: Session, user: User, *, name: str, payee_id: UUID) -> None:
    """RULE-3's learning loop: when a messy payee is merged into a clean one,
    remember the messy name so the next import resolves it without asking.

    Uses the *payee candidate* form rather than the plain normalised one, i.e.
    with the bank's nature prefix dropped: a merged-away payee called
    "CB LECLERC 4412 LYON" is worth remembering as `LECLERC LYON`, which then
    matches however the bank prefixes it next time. (A hand-written alias keeps
    exactly what the user typed — there, the prefix may well be the point.)

    Best-effort by design — a pattern already claimed by another payee is left
    alone rather than failing the merge the user actually asked for.
    """
    _, candidate = normalise(name)
    learn_alias(session, user, pattern=candidate, payee_id=payee_id, source="MERGE")


def learn_alias(
    session: Session, user: User, *, pattern: str, payee_id: UUID, source: str
) -> None:
    """Remember `pattern` (already in payee-candidate form) as meaning
    `payee_id`. Best-effort: a pattern another alias already claims is left
    alone — learning must never fail the action it rides on."""
    pattern = pattern.strip()
    repo = PayeeAliasRepository(session)
    if not pattern or repo.get_by_pattern(user.id, pattern) is not None:
        return
    repo.add(
        PayeeAlias(
            user_id=user.id, payee_id=payee_id, pattern=pattern, match_type="CONTAINS", source=source
        )
    )


# --- RULE-2: retroactive apply ------------------------------------------------


def _category_fits(session: Session, user: User, category_id: UUID, txn_type: TransactionType) -> bool:
    """A rule must never produce an invalid transaction — an INCOME row with an
    EXPENSE envelope would break the budget's one classification axis."""
    category = CategoryRepository(session).get(user.id, category_id)
    if category is None:
        return False
    expected = CategoryType.INCOME if txn_type == TransactionType.INCOME else CategoryType.EXPENSE
    return category.type == expected


def apply_to_existing(
    session: Session, user: User, request: RuleApplyRequest
) -> RuleApplyResult:
    rules = RuleRepository(session).list(user.id, active_only=True)
    txn_repo = TransactionRepository(session)
    transactions = txn_repo.list_for_rule_apply(
        user.id,
        account_id=request.account_id,
        date_from=request.date_from,
        date_to=request.date_to,
    )

    changes: list[RuleApplyChange] = []
    matched = 0
    for txn, subject in _subjects(session, user, transactions):
        if request.only_uncategorised and txn.category_id is not None:
            continue
        rule = match_rule(rules, subject)
        if rule is None:
            continue
        matched += 1

        actions = actions_of(rule)
        change = RuleApplyChange(transaction_id=txn.id, rule_id=rule.id)
        touched = False

        wants_category = actions.set_category_id is not None and (
            txn.category_id is None or not request.only_uncategorised
        )
        if wants_category and _category_fits(session, user, actions.set_category_id, txn.type):
            change.set_category_id = actions.set_category_id
            touched = True
        if actions.set_payee_id is not None and (
            txn.payee_id is None or not request.only_uncategorised
        ):
            change.set_payee_id = actions.set_payee_id
            touched = True
        if actions.add_tag_ids:
            existing = set(txn_repo.tag_ids_for([txn.id]).get(txn.id, []))
            new_tags = [t for t in actions.add_tag_ids if t not in existing]
            if new_tags:
                change.added_tag_ids = new_tags
                touched = True

        if not touched:
            continue
        changes.append(change)

        if request.dry_run:
            continue
        if change.set_category_id is not None:
            txn.category_id = change.set_category_id
        if change.set_payee_id is not None:
            txn.payee_id = change.set_payee_id
        if change.added_tag_ids:
            existing = txn_repo.tag_ids_for([txn.id]).get(txn.id, [])
            txn_repo.replace_tags(txn.id, [*existing, *change.added_tag_ids])
        txn.updated_at = utcnow()
        txn_repo.add(txn)

    if not request.dry_run and changes:
        session.commit()

    return RuleApplyResult(
        examined=len(transactions),
        matched=matched,
        changed=len(changes),
        dry_run=request.dry_run,
        changes=changes,
    )


# --- applied on manual entry ---------------------------------------------------


@dataclass
class RuleSuggestion:
    category_id: UUID | None = None
    payee_id: UUID | None = None
    tag_ids: list[UUID] | None = None
    exclude: bool = False
    rule_id: UUID | None = None


def suggest_for(
    session: Session,
    user: User,
    *,
    amount: int,
    description: str | None,
    payee_name: str | None,
    txn_type: TransactionType,
    rules: list[Rule] | None = None,
) -> RuleSuggestion:
    """What the rules would do to this transaction. The caller decides how much
    of it to take — on manual entry, only the fields the user left blank."""
    active = rules if rules is not None else RuleRepository(session).list(user.id, active_only=True)
    if not active:
        return RuleSuggestion()

    rule = match_rule(
        active,
        RuleSubject(amount=amount, description=description or "", payee_name=payee_name),
    )
    if rule is None:
        return RuleSuggestion()

    actions = actions_of(rule)
    category_id = actions.set_category_id
    if category_id is not None and not _category_fits(session, user, category_id, txn_type):
        category_id = None

    return RuleSuggestion(
        category_id=category_id,
        payee_id=actions.set_payee_id,
        tag_ids=list(actions.add_tag_ids) or None,
        exclude=actions.exclude,
        rule_id=rule.id,
    )
