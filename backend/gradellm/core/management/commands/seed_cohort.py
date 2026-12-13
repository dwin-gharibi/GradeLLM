from __future__ import annotations

import random
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from gradellm.submissions.models import Assignment
from gradellm.submissions.services import IncomingFile, ingest_submission, resolve_learner
from gradellm.tenancy.models import Tenant

FIRST_NAMES = [
    "Ava",
    "Noor",
    "Mateo",
    "Sara",
    "Kenji",
    "Amara",
    "Luca",
    "Zeynep",
    "Omar",
    "Freya",
    "Diego",
    "Mei",
    "Tobias",
    "Priya",
    "Hugo",
    "Leila",
    "Kwame",
    "Anika",
    "Ravi",
    "Elif",
]
LAST_NAMES = [
    "Okonkwo",
    "Rahimi",
    "Silva",
    "Nakamura",
    "Haddad",
    "Novak",
    "Costa",
    "Yilmaz",
    "Ahmed",
    "Lindqvist",
    "Moreau",
    "Zhang",
    "Weber",
    "Iyer",
]

TIERS = [
    ("exemplary", 0.12),
    ("solid", 0.32),
    ("passing", 0.28),
    ("struggling", 0.17),
    ("broken", 0.06),
    ("unmarkable", 0.05),
]

SUBMITTED_NOTES = """\
# LRU cache - working notes

Doubly linked list + dict. Move to front on get. Evict from the tail when the
map is full.

TODO: write it up properly and push the actual file before the deadline.
"""

BASE_SOLUTION = '''\
"""An LRU cache."""

from collections import OrderedDict


class LRUCache:
    """Least-recently-used cache with O(1) get and put."""

    def __init__(self, capacity: int) -> None:
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        self._capacity = capacity
        self._items: OrderedDict[str, object] = OrderedDict()

    def get(self, key: str):
        """Return the value for ``key``, promoting it to most-recent."""
        if key not in self._items:
            return None
        self._items.move_to_end(key)
        return self._items[key]

    def put(self, key: str, value) -> None:
        """Insert or update ``key``, evicting the least-recent if full."""
        if key in self._items:
            self._items.move_to_end(key)
        self._items[key] = value
        if len(self._items) > self._capacity:
            self._items.popitem(last=False)

    def __len__(self) -> int:
        return len(self._items)
'''

TERSE_SOLUTION = """\
from collections import OrderedDict


class LRUCache:
    def __init__(self, capacity):
        self.capacity = capacity
        self.d = OrderedDict()

    def get(self, k):
        if k not in self.d:
            return None
        self.d.move_to_end(k)
        return self.d[k]

    def put(self, k, v):
        self.d[k] = v
        if len(self.d) > self.capacity:
            self.d.popitem(last=False)
"""

BROKEN_SOLUTION = """\
class LRUCache:
    def __init__(self, capacity):
        self.capacity = capacity
        self.d = {}

    def get(self, k):
        try:
            return self.d[k]
        except:
            return None

    def put(self, k, v):
        self.d[k] = v
"""

FULL_TESTS = """\
import unittest

from lru import LRUCache


class LRUCacheTests(unittest.TestCase):
    def test_get_returns_stored_value(self):
        cache = LRUCache(2)
        cache.put("a", 1)
        self.assertEqual(cache.get("a"), 1)

    def test_missing_key_returns_none(self):
        self.assertIsNone(LRUCache(2).get("nope"))

    def test_eviction_drops_the_least_recently_used(self):
        cache = LRUCache(2)
        cache.put("a", 1)
        cache.put("b", 2)
        cache.get("a")
        cache.put("c", 3)
        self.assertIsNone(cache.get("b"))
        self.assertEqual(cache.get("a"), 1)

    def test_capacity_is_never_exceeded(self):
        cache = LRUCache(3)
        for index in range(10):
            cache.put(str(index), index)
        self.assertEqual(len(cache), 3)


if __name__ == "__main__":
    unittest.main()
"""

THIN_TESTS = """\
import unittest

from lru import LRUCache


class LRUCacheTests(unittest.TestCase):
    def test_it_works(self):
        cache = LRUCache(2)
        cache.put("a", 1)
        self.assertEqual(cache.get("a"), 1)


if __name__ == "__main__":
    unittest.main()
"""

GOOD_README = """\
# LRU Cache

An O(1) least-recently-used cache.

## Install

    pip install .

## Usage

    from lru import LRUCache

    cache = LRUCache(capacity=128)
    cache.put("session", token)
    cache.get("session")

## Design

`OrderedDict` keeps insertion order, `move_to_end` promotes a key on read, and
eviction is `popitem(last=False)`. A hand-rolled doubly linked list would save a
little memory per entry; the standard library version is easier to trust.

## Testing

    python -m unittest discover
"""

THIN_README = """\
# lru

lru cache. run the tests.
"""


def _submission_files(tier: str) -> list[IncomingFile]:
    if tier == "exemplary":
        return [
            IncomingFile(path="lru.py", data=BASE_SOLUTION.encode()),
            IncomingFile(path="test_lru.py", data=FULL_TESTS.encode()),
            IncomingFile(path="README.md", data=GOOD_README.encode()),
            IncomingFile(path="LICENSE", data=b"MIT License\n\nCopyright (c) 2026\n"),
        ]
    if tier == "solid":
        return [
            IncomingFile(path="lru.py", data=BASE_SOLUTION.encode()),
            IncomingFile(path="test_lru.py", data=FULL_TESTS.encode()),
            IncomingFile(path="README.md", data=GOOD_README.encode()),
        ]
    if tier == "passing":
        return [
            IncomingFile(path="lru.py", data=TERSE_SOLUTION.encode()),
            IncomingFile(path="test_lru.py", data=FULL_TESTS.encode()),
            IncomingFile(path="README.md", data=THIN_README.encode()),
        ]
    if tier == "struggling":
        return [
            IncomingFile(path="lru.py", data=TERSE_SOLUTION.encode()),
            IncomingFile(path="test_lru.py", data=THIN_TESTS.encode()),
        ]
    if tier == "unmarkable":
        return [
            IncomingFile(path="notes.md", data=SUBMITTED_NOTES.encode()),
        ]
    return [
        IncomingFile(path="lru.py", data=BROKEN_SOLUTION.encode()),
        IncomingFile(path="test_lru.py", data=FULL_TESTS.encode()),
    ]


class Command(BaseCommand):
    help = "Create and grade a synthetic cohort against the demo assignment."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--tenant", default="demo")
        parser.add_argument("--assignment", default="lru-cache")
        parser.add_argument("--size", type=int, default=40)
        parser.add_argument("--seed", type=int, default=1337, help="Reproducibility.")
        parser.add_argument(
            "--spread-days",
            type=int,
            default=0,
            help=(
                "Backdate submissions across this many days. A real cohort "
                "trickles in and then spikes at the deadline, and a console "
                "whose time charts show one vertical spike is not showing "
                "anything."
            ),
        )
        parser.add_argument(
            "--no-evaluate",
            action="store_true",
            help="Ingest without grading - useful for load-testing the queue.",
        )

    def handle(self, *args, **options) -> None:
        tenant = Tenant.objects.filter(slug=options["tenant"]).first()
        if tenant is None:
            raise CommandError(f"No tenant {options['tenant']!r}. Run seed_demo first.")
        assignment = Assignment.objects.filter(
            tenant=tenant, slug=options["assignment"]
        ).first()
        if assignment is None:
            raise CommandError(f"No assignment {options['assignment']!r} in {tenant.slug}.")

        rng = random.Random(options["seed"])
        tiers = [name for name, _ in TIERS]
        weights = [weight for _, weight in TIERS]

        planned = list(tiers) if options["size"] >= len(tiers) else []
        planned += rng.choices(tiers, weights=weights, k=max(0, options["size"] - len(planned)))
        rng.shuffle(planned)

        submissions = []
        for index in range(options["size"]):
            tier = planned[index]
            name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
            with transaction.atomic():
                learner = resolve_learner(
                    tenant=tenant,
                    display_name=name,
                    email=f"student{index:03d}@example.edu",
                    external_id=f"cohort-{index:03d}",
                    source="seed",
                )
                submission = ingest_submission(
                    tenant=tenant,
                    assignment=assignment,
                    files=_submission_files(tier),
                    learner=learner,
                    source="seed",
                    external_ref=f"cohort-{index:03d}",
                    metadata={"tier": tier},
                )
            submissions.append((submission, tier))

        if options["spread_days"] > 0:
            self._backdate(submissions, options["spread_days"], rng)

        self.stdout.write(f"Ingested {len(submissions)} submissions.")
        if options["no_evaluate"]:
            return

        self._evaluate(submissions, assignment)

    def _backdate(self, submissions, days: int, rng: random.Random) -> None:
        from django.utils import timezone

        from gradellm.submissions.models import Submission

        now = timezone.now()
        for submission, _tier in submissions:
            offset = int(days * (rng.random() ** 2))
            when = now - timedelta(days=offset, hours=rng.randrange(0, 24))
            Submission.objects.filter(pk=submission.pk).update(
                created_at=when, submitted_at=when
            )
            submission.created_at = when

    def _evaluate(self, submissions, assignment) -> None:
        from gradellm.evaluation.orchestrator import run_evaluation
        from gradellm.evaluation.services import create_run

        graded = 0
        failed = 0
        for submission, tier in submissions:
            try:
                run = run_evaluation(
                    create_run(submission=submission, rubric=assignment.default_rubric)
                )
            except Exception as exc:
                failed += 1
                self.stderr.write(f"  {tier}: {type(exc).__name__}: {exc}")
                continue

            graded += 1
            if submission.created_at:
                from gradellm.evaluation.models import EvaluationRun
                from gradellm.scoring.models import Grade

                EvaluationRun.objects.filter(pk=run.pk).update(created_at=submission.created_at)
                Grade.objects.filter(run=run).update(created_at=submission.created_at)

            grade = getattr(run, "grade", None)
            if grade is not None:
                flag = " [review]" if grade.needs_human_review else ""
                self.stdout.write(
                    f"  {tier:<11} {grade.percentage:5.1f}%  conf {grade.confidence:.0%}{flag}"
                )

        self.stdout.write(
            self.style.SUCCESS(f"\nGraded {graded} submissions ({failed} failed).")
        )
