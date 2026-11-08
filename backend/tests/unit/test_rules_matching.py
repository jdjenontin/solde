"""RULE-1 — the matcher. Pure logic: no database, no session."""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.models.rule import PayeeAlias, Rule
from app.schemas.rules import RuleActions, RuleCondition
from app.services.rules import RuleSubject, match_alias, match_rule


def _rule(*conditions: dict, priority: int = 0, name: str = "r") -> Rule:
    return Rule(
        user_id=uuid4(),
        name=name,
        priority=priority,
        is_active=True,
        conditions=list(conditions),
        actions={"set_category_id": str(uuid4())},
    )


def _subject(**overrides) -> RuleSubject:
    return RuleSubject(
        **{
            "amount": -4599,
            "description": "CB LECLERC 4412 LYON 12/03",
            "payee_name": None,
            **overrides,
        }
    )


class TestTextMatching:
    def test_contains_ignores_case_accents_and_card_digits(self) -> None:
        """The whole point: a user types `leclerc`, the bank sends
        `CB LECLERC 4412 LYON 12/03`, and they meet in normalised space."""
        rule = _rule({"field": "DESCRIPTION", "op": "CONTAINS", "value": "leclerc"})
        assert match_rule([rule], _subject()) is rule

    def test_accented_pattern_matches_unaccented_bank_text(self) -> None:
        rule = _rule({"field": "DESCRIPTION", "op": "CONTAINS", "value": "Café"})
        assert match_rule([rule], _subject(description="CB CAFE DE LA GARE")) is rule

    def test_contains_that_does_not_match(self) -> None:
        rule = _rule({"field": "DESCRIPTION", "op": "CONTAINS", "value": "CARREFOUR"})
        assert match_rule([rule], _subject()) is None

    def test_equals_is_the_whole_normalised_string(self) -> None:
        rule = _rule({"field": "DESCRIPTION", "op": "EQUALS", "value": "SPOTIFY"})
        assert match_rule([rule], _subject(description="Spotify")) is rule
        assert match_rule([rule], _subject(description="Spotify Premium")) is None

    def test_regex(self) -> None:
        rule = _rule({"field": "DESCRIPTION", "op": "REGEX", "value": "^CB (LECLERC|CARREFOUR)"})
        assert match_rule([rule], _subject()) is rule

    def test_payee_field_reads_the_payee_not_the_description(self) -> None:
        rule = _rule({"field": "PAYEE", "op": "CONTAINS", "value": "EDF"})
        assert match_rule([rule], _subject(payee_name="EDF")) is rule
        # The description mentions Leclerc, not EDF — a PAYEE rule must not
        # quietly fall back to the description.
        assert match_rule([rule], _subject(payee_name="Leclerc")) is None

    def test_a_missing_payee_never_matches(self) -> None:
        rule = _rule({"field": "PAYEE", "op": "CONTAINS", "value": "EDF"})
        assert match_rule([rule], _subject(payee_name=None)) is None


class TestAmountMatching:
    def test_equals_is_exact_signed_centimes(self) -> None:
        rule = _rule({"field": "AMOUNT", "op": "EQUALS", "value": -4599})
        assert match_rule([rule], _subject(amount=-4599)) is rule
        assert match_rule([rule], _subject(amount=4599)) is None

    def test_range_bounds_are_inclusive(self) -> None:
        rule = _rule(
            {"field": "AMOUNT", "op": "RANGE", "amount_min": -5000, "amount_max": -1000}
        )
        assert match_rule([rule], _subject(amount=-5000)) is rule
        assert match_rule([rule], _subject(amount=-1000)) is rule
        assert match_rule([rule], _subject(amount=-999)) is None
        assert match_rule([rule], _subject(amount=-5001)) is None

    def test_an_open_ended_range(self) -> None:
        rule = _rule({"field": "AMOUNT", "op": "RANGE", "amount_min": 100000})
        assert match_rule([rule], _subject(amount=250000)) is rule
        assert match_rule([rule], _subject(amount=-250000)) is None


class TestCombination:
    def test_conditions_are_anded(self) -> None:
        rule = _rule(
            {"field": "DESCRIPTION", "op": "CONTAINS", "value": "LECLERC"},
            {"field": "AMOUNT", "op": "RANGE", "amount_max": -1000},
        )
        assert match_rule([rule], _subject(amount=-4599)) is rule
        # Description still matches, amount no longer does.
        assert match_rule([rule], _subject(amount=-500)) is None

    def test_first_matching_rule_wins_in_priority_order(self) -> None:
        specific = _rule(
            {"field": "DESCRIPTION", "op": "CONTAINS", "value": "LECLERC"},
            priority=1,
            name="specific",
        )
        catch_all = _rule(
            {"field": "AMOUNT", "op": "RANGE", "amount_max": 0}, priority=10, name="catch-all"
        )
        # Repository order is (priority, created_at); the matcher trusts it.
        assert match_rule([specific, catch_all], _subject()).name == "specific"
        # And with the catch-all first, it wins — order is the whole contract.
        assert match_rule([catch_all, specific], _subject()).name == "catch-all"

    def test_no_rules_matches_nothing(self) -> None:
        assert match_rule([], _subject()) is None


class TestConditionValidation:
    """The jsonb columns will store anything; these models are the real schema."""

    def test_regex_is_compiled_at_save_time(self) -> None:
        with pytest.raises(ValidationError):
            RuleCondition(field="DESCRIPTION", op="REGEX", value="([unclosed")

    def test_amount_operators_are_restricted(self) -> None:
        with pytest.raises(ValidationError):
            RuleCondition(field="AMOUNT", op="CONTAINS", value="oops")

    def test_text_operators_are_restricted(self) -> None:
        with pytest.raises(ValidationError):
            RuleCondition(field="DESCRIPTION", op="RANGE", amount_min=1)

    def test_empty_text_value_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            RuleCondition(field="DESCRIPTION", op="CONTAINS", value="   ")

    def test_inverted_range_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            RuleCondition(field="AMOUNT", op="RANGE", amount_min=100, amount_max=10)

    def test_an_overlong_pattern_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            RuleCondition(field="DESCRIPTION", op="CONTAINS", value="x" * 201)

    def test_a_rule_that_does_nothing_is_rejected(self) -> None:
        with pytest.raises(ValidationError):
            RuleActions()


class TestAliasMatching:
    def _alias(self, pattern: str, match_type: str = "CONTAINS") -> PayeeAlias:
        return PayeeAlias(
            user_id=uuid4(), payee_id=uuid4(), pattern=pattern, match_type=match_type
        )

    def test_contains(self) -> None:
        alias = self._alias("LECLERC")
        assert match_alias([alias], "CB LECLERC LYON") is alias

    def test_exact(self) -> None:
        alias = self._alias("SPOTIFY", match_type="EXACT")
        assert match_alias([alias], "SPOTIFY") is alias
        assert match_alias([alias], "SPOTIFY PREMIUM") is None

    def test_the_most_specific_alias_wins(self) -> None:
        """Repository order is longest-pattern-first, so a general alias can't
        shadow a more specific one."""
        specific = self._alias("CARREFOUR CITY")
        general = self._alias("CARREFOUR")
        assert match_alias([specific, general], "CB CARREFOUR CITY PARIS") is specific

    def test_empty_description_matches_nothing(self) -> None:
        assert match_alias([self._alias("LECLERC")], "") is None
