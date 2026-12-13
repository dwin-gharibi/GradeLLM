from datetime import timedelta
from uuid import uuid4

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from gradellm.configuration.policy import resubmission_decision
from gradellm.configuration.schemas import GradeLLMConfig
from gradellm.core.hashing import stable_hash
from gradellm.submissions.models import Asset, Submission
from gradellm.tenancy.models import Membership, Role

pytestmark = pytest.mark.django_db


def test_replacing_an_existing_row_counts_towards_limit_and_cooldown(
    tenant, assignment, learner
):
    now = timezone.now()
    old = now - timedelta(hours=3)
    prior = Submission.objects.create(
        tenant=tenant, assignment=assignment, learner=learner, attempt=2
    )
    replacement = Submission.objects.create(
        tenant=tenant,
        assignment=assignment,
        learner=learner,
        attempt=3,
        external_ref="replacement",
        submitted_at=old,
    )
    Submission.objects.filter(pk=prior.pk).update(created_at=old, updated_at=old)
    Submission.objects.filter(pk=replacement.pk).update(
        created_at=old - timedelta(hours=1), updated_at=now
    )
    config = GradeLLMConfig()
    rules = config.policy.resubmission
    rules.max_attempts = 3
    exhausted = resubmission_decision(assignment=assignment, learner=learner, config=config)
    assert not exhausted.allowed and exhausted.attempts_used == 3

    rules.max_attempts = 4
    rules.cooldown_minutes = 15
    cooling = resubmission_decision(assignment=assignment, learner=learner, config=config)
    assert not cooling.allowed and 0 < cooling.retry_after_s <= 900
    Submission.objects.filter(pk=replacement.pk).update(updated_at=old)
    ready = resubmission_decision(assignment=assignment, learner=learner, config=config)
    assert ready.allowed and ready.attempts_used == 3


@pytest.mark.parametrize("original", [{}, {"language": "python", "part": 1}])
def test_retry_compares_file_metadata_and_preserves_existing_empty_hashes(
    tenant, assignment, django_user_model, original
):
    user = django_user_model.objects.create_user(username="retry-instructor")
    Membership.objects.create(tenant=tenant, user=user, role=Role.INSTRUCTOR)
    api = APIClient()
    api.force_authenticate(user=user)
    token = uuid4()
    entry = ("main.py", b"x", original) if original else ("main.py", b"x")
    saved = Submission.objects.create(
        tenant=tenant,
        assignment=assignment,
        metadata={
            "grade_request_key": stable_hash([tenant.pk, ("user", user.pk), token]),
            "grade_request_hash": stable_hash([None, None, None, "upload", {}, [entry]]),
        },
    )
    asset = Asset.objects.create(
        tenant=tenant, submission=saved, path="main.py", text_content="x", metadata=original
    )
    file = {"path": asset.path, "content": "x", "metadata": dict(reversed(original.items()))}
    body = {
        "assignment": assignment.slug,
        "grading_request_id": str(token),
        "files": [file],
        "auto_evaluate": False,
    }
    url = "/api/v1/submissions/"
    retry = api.post(url, body, format="json")
    assert retry.status_code == 201 and retry.json()["submission"]["id"] == str(saved.pk)
    file["metadata"] = {"language": "python", "part": 2}
    changed = api.post(url, body, format="json")
    assert changed.status_code == 400 and "different solution" in str(changed.data)
    assert Submission.objects.get().pk == saved.pk
    assert saved.assets.get().metadata == original
    assert not saved.runs.exists()
