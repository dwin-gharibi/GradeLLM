from __future__ import annotations

import pytest

from gradellm.core.enums import AssetKind, JudgeMode, VotingStrategy
from gradellm.rubrics.models import Check, Criterion, Rubric
from gradellm.submissions.models import Assignment, Learner
from gradellm.submissions.services import IncomingFile, ingest_submission
from gradellm.tenancy.models import Tenant

PYTHON_SOURCE = '''\
"""A small inventory module."""

from dataclasses import dataclass


@dataclass
class Item:
    """One stock item."""

    sku: str
    quantity: int


class Inventory:
    """Tracks stock levels."""

    def __init__(self) -> None:
        self._items: dict[str, Item] = {}

    def add(self, sku: str, quantity: int) -> None:
        """Add stock for a SKU, creating it if needed."""
        if quantity < 0:
            raise ValueError("quantity must not be negative")
        if sku in self._items:
            self._items[sku].quantity += quantity
        else:
            self._items[sku] = Item(sku=sku, quantity=quantity)

    def remove(self, sku: str, quantity: int) -> None:
        """Remove stock, raising if there is not enough."""
        item = self._items.get(sku)
        if item is None or item.quantity < quantity:
            raise KeyError(sku)
        item.quantity -= quantity

    def total(self) -> int:
        """Total units across every SKU."""
        return sum(item.quantity for item in self._items.values())
'''

README = """\
# Inventory

A tiny inventory tracker built for the data-structures assignment.

## Design

The `Inventory` class wraps a dictionary keyed by SKU. Lookups are O(1) and
mutations validate their inputs before touching state.

## Usage

```python
inventory = Inventory()
inventory.add("ABC-1", 10)
```

## Testing

Run `pytest` from the project root.
"""


@pytest.fixture
def tenant(db):
    return Tenant.objects.create(slug="test-uni", name="Test University")


@pytest.fixture
def rubric(tenant):
    rubric = Rubric.objects.create(
        tenant=tenant,
        slug="software-project",
        version=1,
        title="Software project rubric",
        total_points=100,
        pass_threshold=0.6,
        judge_mode=JudgeMode.BALANCED,
        voting_strategy=VotingStrategy.WEIGHTED,
    )

    correctness = Criterion.objects.create(
        tenant=tenant,
        rubric=rubric,
        key="correctness",
        title="Correctness",
        description="The code parses, runs, and behaves as specified.",
        weight=40,
        order=0,
        applies_to_kinds=[AssetKind.SOURCE_CODE],
        modality_weights={"static": 0.6, "rule": 0.3, "judge": 0.1},
        is_critical=True,
    )
    Check.objects.create(
        tenant=tenant,
        criterion=correctness,
        key="parses",
        check_type=Check.CheckType.METRIC,
        config={"evidence_key": "syntax.valid", "operator": "eq", "value": True},
        penalty=10,
        is_blocking=False,
    )

    Criterion.objects.create(
        tenant=tenant,
        rubric=rubric,
        key="quality",
        title="Code quality",
        description="Readability, structure, and absence of risky patterns.",
        weight=35,
        order=1,
        applies_to_kinds=[AssetKind.SOURCE_CODE],
        modality_weights={"static": 0.7, "rule": 0.2, "judge": 0.1},
    )

    Criterion.objects.create(
        tenant=tenant,
        rubric=rubric,
        key="documentation",
        title="Documentation",
        description="A README that explains the design and how to run it.",
        weight=25,
        order=2,
        modality_weights={"static": 0.6, "rule": 0.3, "judge": 0.1},
    )

    rubric.refresh_fingerprint()
    return rubric


@pytest.fixture
def assignment(tenant, rubric):
    return Assignment.objects.create(
        tenant=tenant,
        slug="inventory",
        title="Inventory tracker",
        instructions=(
            "Build an inventory tracker with add, remove and total operations. "
            "Include a README describing your design."
        ),
        default_rubric=rubric,
    )


@pytest.fixture
def learner(tenant):
    return Learner.objects.create(
        tenant=tenant, display_name="Ada Lovelace", email="ada@example.edu"
    )


@pytest.fixture
def submission(tenant, assignment, learner):
    return ingest_submission(
        tenant=tenant,
        assignment=assignment,
        learner=learner,
        files=[
            IncomingFile(path="src/inventory.py", data=PYTHON_SOURCE.encode()),
            IncomingFile(path="README.md", data=README.encode()),
        ],
    )
