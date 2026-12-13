from __future__ import annotations

import pytest

from gradellm.core.exceptions import RuleError
from gradellm.rules.engine import FactBundle, RuleEvaluator, evaluate_rules, load_rules

RULES_YAML = """
- id: readme_present
  criterion: documentation
  severity: high
  assert:
    any:
      - {fact: submission.filenames, contains: README.md}
      - {fact: submission.filenames, contains: readme.md}
  message: "The submission has no README."

- id: minimum_length
  criterion: documentation
  when:
    - {fact: asset.kind, eq: markdown}
  assert:
    - {fact: text.word_count, gte: 50}
  message: "The document is shorter than 50 words."

- id: no_hardcoded_secrets
  criterion: security
  severity: critical
  when:
    - {fact: asset.kind, eq: source_code}
  assert:
    not: {fact: asset.text.content, matches: "API_KEY\\\\s*=\\\\s*['\\"]"}
  message: "A credential appears to be hard-coded."
"""


class TestLoading:
    def test_loads_yaml(self):
        rules = load_rules(RULES_YAML)
        assert len(rules) == 3
        assert rules[0].id == "readme_present"
        assert rules[0].criterion == "documentation"

    def test_rule_without_id_is_rejected(self):
        with pytest.raises(RuleError, match="missing an 'id'"):
            load_rules("- assert: {fact: a, eq: 1}")

    def test_rule_without_assert_is_rejected(self):
        with pytest.raises(RuleError, match="no 'assert'"):
            load_rules("- id: x")

    def test_accepts_a_mapping_with_a_rules_key(self):
        assert len(load_rules({"rules": [{"id": "a", "assert": {"fact": "x", "eq": 1}}]})) == 1


class TestOperators:
    @pytest.mark.parametrize(
        "condition,expected",
        [
            ({"fact": "n", "eq": 5}, True),
            ({"fact": "n", "gt": 4}, True),
            ({"fact": "n", "gt": 5}, False),
            ({"fact": "n", "gte": 5}, True),
            ({"fact": "n", "lt": 6}, True),
            ({"fact": "n", "between": [1, 10]}, True),
            ({"fact": "name", "eq": "ada"}, True),
            ({"fact": "name", "matches": "^a"}, True),
            ({"fact": "name", "starts_with": "ad"}, True),
            ({"fact": "items", "contains": "b"}, True),
            ({"fact": "items", "not_contains": "z"}, True),
            ({"fact": "items", "length_gte": 3}, True),
            ({"fact": "items", "length_lte": 2}, False),
            ({"fact": "missing", "exists": False}, True),
            ({"fact": "n", "exists": True}, True),
            ({"fact": "empty_list", "empty": True}, True),
            ({"fact": "prose", "word_count_gte": 3}, True),
        ],
    )
    def test_operator(self, condition, expected):
        facts = FactBundle(
            {
                "n": 5,
                "name": "ada",
                "items": ["a", "b", "c"],
                "empty_list": [],
                "prose": "one two three four",
            }
        )
        assert RuleEvaluator(facts).evaluate(condition) is expected

    def test_unknown_operator_is_an_error(self):
        with pytest.raises(RuleError, match="unknown operator"):
            RuleEvaluator(FactBundle({"n": 1})).evaluate({"fact": "n", "wat": 1})

    def test_missing_fact_fails_closed(self):
        assert RuleEvaluator(FactBundle({})).evaluate({"fact": "nope", "gte": 1}) is False


class TestBooleanCombinators:
    def setup_method(self):
        self.evaluator = RuleEvaluator(FactBundle({"a": 1, "b": 2}))

    def test_all(self):
        assert self.evaluator.evaluate(
            {"all": [{"fact": "a", "eq": 1}, {"fact": "b", "eq": 2}]}
        )

    def test_any(self):
        assert self.evaluator.evaluate(
            {"any": [{"fact": "a", "eq": 99}, {"fact": "b", "eq": 2}]}
        )

    def test_none(self):
        assert self.evaluator.evaluate(
            {"none": [{"fact": "a", "eq": 99}, {"fact": "b", "eq": 99}]}
        )

    def test_not(self):
        assert self.evaluator.evaluate({"not": {"fact": "a", "eq": 99}})

    def test_bare_list_is_an_implicit_all(self):
        assert self.evaluator.evaluate([{"fact": "a", "eq": 1}, {"fact": "b", "eq": 2}])

    def test_nesting_is_bounded(self):
        deep = {"all": [{"fact": "a", "eq": 1}]}
        for _ in range(40):
            deep = {"all": [deep]}
        with pytest.raises(RuleError, match="nesting"):
            self.evaluator.evaluate(deep)


class TestJsonPath:
    def test_jsonpath_selects_values(self):
        facts = FactBundle(
            {"tests": [{"name": "a", "passed": True}, {"name": "b", "passed": False}]}
        )
        assert RuleEvaluator(facts).evaluate(
            {"jsonpath": "$.tests[*].passed", "contains": False}
        )

    def test_invalid_jsonpath_is_an_error(self):
        with pytest.raises(RuleError, match="invalid jsonpath"):
            FactBundle({}).jsonpath("$[[[")


class TestEvaluation:
    def test_non_applicable_rule_is_reported_as_skipped_not_passed(self):
        rules = load_rules(RULES_YAML)
        facts = {
            "submission": {"filenames": ["README.md"]},
            "asset": {"kind": "source_code", "text": {"content": "x = 1"}},
            "text": {"word_count": 5},
        }
        outcomes = {o.rule.id: o for o in evaluate_rules(rules, facts)}

        assert outcomes["minimum_length"].applicable is False
        assert outcomes["readme_present"].applicable is True
        assert outcomes["readme_present"].passed is True

    def test_failing_rule_is_reported(self):
        rules = load_rules(RULES_YAML)
        facts = {
            "submission": {"filenames": ["main.py"]},
            "asset": {"kind": "source_code", "text": {"content": 'API_KEY = "x"'}},
        }
        outcomes = {o.rule.id: o for o in evaluate_rules(rules, facts)}

        assert outcomes["readme_present"].passed is False
        assert outcomes["no_hardcoded_secrets"].passed is False
        assert outcomes["no_hardcoded_secrets"].rule.severity == "critical"

    def test_a_broken_rule_does_not_break_the_batch(self):
        rules = load_rules(
            [
                {"id": "bad", "assert": {"fact": "x", "nonexistent_operator": 1}},
                {"id": "good", "assert": {"fact": "x", "eq": 1}},
            ]
        )
        outcomes = {o.rule.id: o for o in evaluate_rules(rules, {"x": 1})}
        assert outcomes["bad"].passed is False
        assert "error" in outcomes["bad"].detail
        assert outcomes["good"].passed is True


@pytest.mark.django_db
class TestRuleSetModel:
    def test_saving_compiles_the_source(self, tenant):
        from gradellm.rules.models import RuleSet

        rule_set = RuleSet.objects.create(
            tenant=tenant, slug="basics", title="Basics", source=RULES_YAML
        )
        assert len(rule_set.compiled) == 3
        assert rule_set.compiled[0]["id"] == "readme_present"

    def test_malformed_source_is_rejected_at_save(self, tenant):
        from gradellm.rules.models import RuleSet

        with pytest.raises(RuleError):
            RuleSet.objects.create(
                tenant=tenant, slug="bad", title="Bad", source="- no_id: true"
            )
