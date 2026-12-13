from __future__ import annotations

import textwrap

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from gradellm.core.enums import AssetKind, JudgeMode, VotingStrategy
from gradellm.rubrics.models import Check, Criterion, Rubric
from gradellm.rules.models import RuleSet
from gradellm.submissions.models import Assignment
from gradellm.submissions.services import IncomingFile, ingest_submission, resolve_learner
from gradellm.tenancy.models import Membership, Role, Tenant
from gradellm.tenancy.services import issue_api_key

RULES = """\
- id: readme_present
  criterion: documentation
  severity: high
  assert:
    any:
      - {fact: submission.filenames, contains: README.md}
      - {fact: submission.filenames, contains: readme.md}
  message: "The submission has no README."
  success_message: "A README is present."

- id: readme_has_substance
  criterion: documentation
  severity: medium
  when:
    - {fact: asset.name, matches: "(?i)^readme"}
  assert:
    - {fact: text.word_count, gte: 80}
  message: "The README is too short to explain the design."

- id: no_debug_leftovers
  criterion: quality
  severity: low
  when:
    - {fact: asset.kind, eq: source_code}
  assert:
    not: {fact: asset.text.content, matches: "console\\\\.log\\\\("}
  message: "Debug logging was left in the source."

- id: type_hints_used
  criterion: quality
  severity: low
  when:
    - {fact: asset.language, eq: python}
  assert:
    - {fact: evidence.docs.type_hint_coverage, gte: 0.5}
  message: "Fewer than half of the functions carry type hints."
"""

SOLUTION = '''\
"""A bounded LRU cache."""

from __future__ import annotations

from collections import OrderedDict
from typing import Generic, TypeVar

K = TypeVar("K")
V = TypeVar("V")


class LRUCache(Generic[K, V]):
    """A cache that evicts the least recently used entry when full."""

    def __init__(self, capacity: int) -> None:
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        self._capacity = capacity
        self._items: OrderedDict[K, V] = OrderedDict()

    def get(self, key: K) -> V | None:
        """Return the value for `key`, marking it as recently used."""
        if key not in self._items:
            return None
        self._items.move_to_end(key)
        return self._items[key]

    def put(self, key: K, value: V) -> None:
        """Insert or update `key`, evicting the oldest entry if needed."""
        if key in self._items:
            self._items.move_to_end(key)
        self._items[key] = value
        if len(self._items) > self._capacity:
            self._items.popitem(last=False)

    def __len__(self) -> int:
        return len(self._items)
'''

TESTS = """\
import unittest

from lru import LRUCache


class TestLRUCache(unittest.TestCase):
    def test_get_returns_stored_value(self):
        cache = LRUCache(2)
        cache.put("a", 1)
        self.assertEqual(cache.get("a"), 1)

    def test_evicts_least_recently_used(self):
        cache = LRUCache(2)
        cache.put("a", 1)
        cache.put("b", 2)
        cache.get("a")           # "a" is now the most recently used
        cache.put("c", 3)        # evicts "b"
        self.assertIsNone(cache.get("b"))
        self.assertEqual(cache.get("a"), 1)

    def test_rejects_non_positive_capacity(self):
        with self.assertRaises(ValueError):
            LRUCache(0)


if __name__ == "__main__":
    unittest.main()
"""

README = """\
# LRU Cache

A bounded least-recently-used cache built for the data-structures assignment.

## Design

The cache wraps an `OrderedDict`, which gives O(1) lookup and O(1) reordering.
On every `get` the key moves to the end of the ordering, so the front of the
dictionary is always the least recently used entry. When `put` pushes the size
past the capacity, that front entry is evicted with `popitem(last=False)`.

I chose `OrderedDict` over a hand-rolled doubly linked list plus hash map
because it has the same asymptotic behaviour, is part of the standard library,
and is far harder to get subtly wrong. The linked-list version would be worth
writing if we needed to control memory layout, which this assignment does not.

## Complexity

| Operation | Time | Space |
| --------- | ---- | ----- |
| `get`     | O(1) | O(1)  |
| `put`     | O(1) | O(1)  |

Overall space is O(capacity).

## Testing

Run `python -m unittest discover`. The suite covers retrieval, eviction
ordering, and the capacity guard.
"""


class Command(BaseCommand):
    help = "Create a demo tenant, rubric, rule set and submission."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--tenant", default="demo", help="Tenant slug to create.")
        parser.add_argument(
            "--evaluate",
            action="store_true",
            help="Grade the seeded submission immediately.",
        )
        parser.add_argument("--reset", action="store_true", help="Delete the tenant first.")

    @transaction.atomic
    def _create_test_suite(self, tenant, assignment):
        from gradellm.testing.models import Expectation, TestCase, TestSuite

        suite = TestSuite.objects.create(
            tenant=tenant,
            assignment=assignment,
            slug="lru-acceptance",
            title="LRU acceptance",
            description=(
                "What the brief asks for, checked by running it rather than reading it."
            ),
            criterion_key="correctness",
            setup_command="python -c 'import unittest'",
            timeout_s=180,
        )

        cases = [
            (
                "imports",
                "The module imports cleanly",
                "python -c 'import lru'",
                Expectation.EXIT_CODE,
                "",
                1.0,
                True,
            ),
            (
                "evicts-oldest",
                "Evicts the least recently used key",
                (
                    'python -c "from lru import LRUCache; c=LRUCache(2); '
                    "c.put('a',1); c.put('b',2); c.get('a'); c.put('c',3); print(c.get('b'))\""
                ),
                Expectation.STDOUT_CONTAINS,
                "None",
                3.0,
                False,
            ),
            (
                "promotes-on-read",
                "A read promotes the key it read",
                (
                    'python -c "from lru import LRUCache; c=LRUCache(2); '
                    "c.put('a',1); c.put('b',2); c.get('a'); c.put('c',3); print(c.get('a'))\""
                ),
                Expectation.STDOUT_CONTAINS,
                "1",
                3.0,
                False,
            ),
            (
                "own-tests",
                "The submission's own tests pass",
                "python -m unittest discover -q",
                Expectation.EXIT_CODE,
                "",
                2.0,
                False,
            ),
        ]

        for order, (key, title, command, expectation, expected, points, blocking) in enumerate(
            cases
        ):
            TestCase.objects.create(
                tenant=tenant,
                suite=suite,
                key=key,
                title=title,
                command=command,
                expectation=expectation,
                expected=expected,
                points=points,
                is_blocking=blocking,
                order=order,
            )
        return suite

    def handle(self, *args, **options) -> None:
        slug = options["tenant"]

        if options["reset"]:
            self._reset(slug)

        tenant, created = Tenant.objects.get_or_create(
            slug=slug, defaults={"name": "Demo University"}
        )
        if not created:
            self.stdout.write(
                self.style.WARNING(
                    f"Tenant '{slug}' already exists. Use --reset to start clean."
                )
            )
            return

        user = self._create_instructor(tenant)
        rubric = self._create_rubric(tenant)
        self._create_rules(tenant, rubric)
        assignment = self._create_assignment(tenant, rubric)
        self._create_test_suite(tenant, assignment)
        submission = self._create_submission(tenant, assignment)
        _, api_key = issue_api_key(tenant=tenant, name="demo-integration", scopes=["*"])

        self.stdout.write(self.style.SUCCESS("\nSeeded the demo tenant.\n"))
        self.stdout.write(f"  Tenant       {tenant.slug}")
        self.stdout.write(f"  Instructor   {user.username} / demo-password")
        self.stdout.write(
            f"  Rubric       {rubric.slug}@{rubric.version} "
            f"({rubric.criteria.count()} criteria, {rubric.total_points:.0f} points)"
        )
        self.stdout.write(f"  Assignment   {assignment.slug}")
        self.stdout.write(
            f"  Submission   {submission.id} ({submission.assets.count()} assets)"
        )
        self.stdout.write(f"  API key      {api_key}")

        if options["evaluate"]:
            self._evaluate(submission, rubric)
        else:
            self.stdout.write(
                "\nRun with --evaluate to grade it, or POST to "
                "/api/v1/runs/ with this submission id."
            )

    def _reset(self, slug: str) -> None:
        from gradellm.evaluation.models import EvaluationRun

        tenant = Tenant.objects.filter(slug=slug).first()
        if tenant is None:
            return

        runs, _ = EvaluationRun.objects.filter(tenant=tenant).delete()
        objects, _ = Tenant.objects.filter(pk=tenant.pk).delete()
        self.stdout.write(
            self.style.WARNING(
                f"Removed tenant '{slug}' ({runs + objects} objects, "
                "including every run graded under it)."
            )
        )

    def _create_instructor(self, tenant):
        user, created = get_user_model().objects.get_or_create(
            username="instructor", defaults={"email": "instructor@demo.edu"}
        )
        if created:
            user.set_password("demo-password")
            user.save()
        Membership.objects.get_or_create(
            tenant=tenant, user=user, defaults={"role": Role.INSTRUCTOR}
        )
        return user

    def _create_rubric(self, tenant) -> Rubric:
        rubric = Rubric.objects.create(
            tenant=tenant,
            slug="data-structures",
            version=1,
            title="Data structures assignment",
            description="Correctness, quality and documentation of a data structure.",
            total_points=100,
            pass_threshold=0.6,
            judge_mode=JudgeMode.EDUCATIONAL,
            voting_strategy=VotingStrategy.WEIGHTED,
            is_default=True,
        )

        correctness = Criterion.objects.create(
            tenant=tenant,
            rubric=rubric,
            key="correctness",
            title="Correctness",
            description=(
                "The implementation is correct, including its edge cases, and "
                "its tests genuinely demonstrate that."
            ),
            weight=45,
            order=0,
            applies_to_kinds=[AssetKind.SOURCE_CODE],
            modality_weights={"execution": 0.55, "static": 0.20, "rule": 0.10, "judge": 0.15},
            is_critical=True,
            judge_prompt=(
                "Judge whether the data structure is actually correct. Check the "
                "eviction ordering, the empty and full cases, and whether the "
                "tests would catch a wrong implementation."
            ),
            score_anchors=[
                {
                    "score": 45,
                    "rationale": "Correct throughout, with tests that would catch regressions.",
                },
                {
                    "score": 30,
                    "rationale": "Correct in the common case; an edge case is wrong or untested.",
                },
                {
                    "score": 15,
                    "rationale": "The core operation is wrong, or the tests assert nothing.",
                },
            ],
        )
        Check.objects.create(
            tenant=tenant,
            criterion=correctness,
            key="behaviour",
            check_type=Check.CheckType.JUDGE,
            title="Run it and see",
            config={"agentic": True},
        )
        Check.objects.create(
            tenant=tenant,
            criterion=correctness,
            key="parses",
            check_type=Check.CheckType.METRIC,
            config={"evidence_key": "syntax.valid", "operator": "eq", "value": True},
            penalty=15,
            is_blocking=True,
        )

        Criterion.objects.create(
            tenant=tenant,
            rubric=rubric,
            key="quality",
            title="Code quality",
            description="Readability, structure, naming, and absence of risky patterns.",
            weight=30,
            order=1,
            applies_to_kinds=[AssetKind.SOURCE_CODE],
            modality_weights={"static": 0.55, "rule": 0.20, "judge": 0.25},
            judge_prompt=(
                "Judge readability and structure as a reviewer would. Reward "
                "clear naming and small functions; note complexity that is not "
                "justified by the problem."
            ),
        )

        Criterion.objects.create(
            tenant=tenant,
            rubric=rubric,
            key="documentation",
            title="Documentation",
            description=(
                "A README that explains the design and the trade-offs, not just how to run it."
            ),
            weight=25,
            order=2,
            applies_to_kinds=[AssetKind.MARKDOWN, AssetKind.SOURCE_CODE],
            modality_weights={"static": 0.40, "rule": 0.30, "judge": 0.30},
            judge_prompt=(
                "Judge whether a reader could understand the design decisions "
                "and why they were made. Reward stated trade-offs; a list of "
                "commands is not documentation."
            ),
        )

        rubric.refresh_fingerprint()
        return rubric

    def _create_rules(self, tenant, rubric) -> RuleSet:
        rule_set = RuleSet.objects.create(
            tenant=tenant,
            slug="baseline",
            title="Baseline requirements",
            description="Hard requirements checked before any judge runs.",
            source=RULES,
        )
        rule_set.rubrics.add(rubric)
        return rule_set

    def _create_assignment(self, tenant, rubric) -> Assignment:
        return Assignment.objects.create(
            tenant=tenant,
            slug="lru-cache",
            title="Implement an LRU cache",
            description="Build a bounded least-recently-used cache.",
            instructions=textwrap.dedent(
                """\
                Implement a bounded LRU (least recently used) cache with O(1)
                `get` and `put`.

                Requirements:
                - Evict the least recently used entry when the capacity is exceeded.
                - A `get` counts as a use and must affect the eviction order.
                - Reject a non-positive capacity.
                - Include tests that would catch a wrong eviction order.
                - Include a README explaining your design and its trade-offs.
                """
            ),
            default_rubric=rubric,
            late_penalty_per_day=0.05,
        )

    def _create_submission(self, tenant, assignment):
        learner = resolve_learner(
            tenant=tenant,
            display_name="Ada Lovelace",
            email="ada@demo.edu",
            external_id="demo-1",
            source="upload",
        )
        return ingest_submission(
            tenant=tenant,
            assignment=assignment,
            learner=learner,
            files=[
                IncomingFile(path="lru.py", data=SOLUTION.encode()),
                IncomingFile(path="test_lru.py", data=TESTS.encode()),
                IncomingFile(path="README.md", data=README.encode()),
            ],
        )

    def _evaluate(self, submission, rubric) -> None:
        from gradellm.evaluation.orchestrator import run_evaluation
        from gradellm.evaluation.services import create_run
        from gradellm.evidence.models import Evidence

        self.stdout.write("\nGrading...\n")
        run = run_evaluation(create_run(submission=submission, rubric=rubric))
        grade = run.grade

        self.stdout.write(self.style.SUCCESS(f"\n  {run.status.upper()}"))
        self.stdout.write(
            f"  Score        {grade.total_points:.1f}/{grade.max_points:.0f} "
            f"({grade.percentage:.0f}%, grade {grade.letter}) - "
            f"{'pass' if grade.passed else 'fail'}"
        )
        self.stdout.write(
            f"  Confidence   {grade.confidence:.0%} "
            f"(likely {grade.interval_low:.1f}-{grade.interval_high:.1f} points)"
        )
        self.stdout.write(
            f"  Evidence     {Evidence.objects.filter(run=run).count()} observations"
        )
        self.stdout.write(
            f"  Steps        {run.steps.count()} ({run.steps.filter(cache_hit=True).count()} cached)"
        )
        self.stdout.write(f"  Cost         ${run.total_cost_usd}")

        self.stdout.write("\n  Per criterion:")
        for score in run.criterion_scores.select_related("criterion"):
            flag = "  [review]" if score.needs_review else ""
            self.stdout.write(
                f"    {score.criterion.title:<20} {score.points:5.1f}/{score.max_points:<5.0f} "
                f"conf {score.confidence:.0%}{flag}"
            )

        report = getattr(run, "report", None)
        if report:
            self.stdout.write(f"\n{textwrap.indent(report.summary, '  ')}")

        if grade.needs_human_review:
            self.stdout.write(
                self.style.WARNING(
                    "\n  Flagged for human review:\n"
                    + "\n".join(f"    - {reason}" for reason in grade.review_reasons)
                )
            )
