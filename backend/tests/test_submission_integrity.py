from __future__ import annotations

import io
import zipfile

import pytest

from gradellm.core.exceptions import ConfigurationError
from gradellm.evaluation.models import EvaluationRun, EvaluationStep
from gradellm.submissions import services
from gradellm.submissions.models import Learner, Submission
from gradellm.submissions.services import IncomingFile, files_from_payload, ingest_submission

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "entry",
    [
        {"content": "missing path"},
        {"path": "missing.py"},
        {"path": "ambiguous.py", "content": "x", "content_base64": "eA=="},
        {"path": "empty.py", "content": None},
        {"path": "bad.py", "content": "x", "metadata": []},
        {"path": ["malformed"], "content": "x"},
    ],
)
def test_invalid_inline_file_rejects_the_whole_payload(entry):
    with pytest.raises(ConfigurationError):
        files_from_payload([{"path": "valid.py", "content": "x"}, entry])


@pytest.mark.parametrize(
    "paths",
    [
        [],
        [".git/config", "folder/.DS_Store"],
        ["ok.py", "../escape.py"],
        ["ok.py", "a//b"],
        ["ok.py", "ok.py"],
        ["src", "src/app.py"],
        ["src/app.py", "src"],
    ],
)
def test_unusable_inventory_is_rejected_before_storage(tenant, assignment, monkeypatch, paths):
    monkeypatch.setattr(
        services, "write_asset_bytes", lambda *a, **kw: pytest.fail("unexpected storage write")
    )
    with pytest.raises(ConfigurationError):
        ingest_submission(
            tenant=tenant,
            assignment=assignment,
            files=[IncomingFile(path, b"x") for path in paths],
        )
    assert not Submission.objects.exists()


def test_ignore_patterns_only_match_complete_path_components(tenant, assignment):
    submission = ingest_submission(
        tenant=tenant,
        assignment=assignment,
        files=[
            IncomingFile("myvenv/app.py", b"x"),
            IncomingFile("src/venv/ignored.py", b"y"),
            IncomingFile(".DS_Store.log", b"z"),
        ],
    )
    assert set(submission.assets.values_list("path", flat=True)) == {
        "myvenv/app.py",
        ".DS_Store.log",
    }


@pytest.mark.parametrize("archive", [True, False])
def test_oversized_file_cannot_replace_a_previous_attempt(
    tenant, assignment, learner, settings, archive
):
    options = {
        "tenant": tenant,
        "assignment": assignment,
        "learner": learner,
        "external_ref": "rev",
    }
    original = ingest_submission(**options, files=[IncomingFile("original.py", b"x")])
    asset = original.assets.get()
    settings.GRADELLM = {**settings.GRADELLM, "MAX_ASSET_BYTES": 1024}
    oversized = IncomingFile("big.txt", b"x" * 2048)
    if archive:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as bundle:
            bundle.writestr(oversized.path, oversized.data)
        oversized = IncomingFile("work.zip", buffer.getvalue())
    with pytest.raises(ConfigurationError, match="size limit"):
        ingest_submission(**options, files=[IncomingFile("valid.py", b"y"), oversized])
    original.refresh_from_db()
    assert original.attempt == 1 and original.assets.get() == asset


def test_expanded_paths_cannot_shadow_an_inline_file(tenant, assignment):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        bundle.writestr("main.py", b"x")
    with pytest.raises(ConfigurationError, match="unique path"):
        ingest_submission(
            tenant=tenant,
            assignment=assignment,
            files=[
                IncomingFile("work.zip", buffer.getvalue()),
                IncomingFile("work/main.py", b"y"),
            ],
        )


def test_reference_cannot_replace_another_learners_submission(tenant, assignment, learner):
    options = {"tenant": tenant, "assignment": assignment, "external_ref": "shared"}
    original = ingest_submission(
        **options, learner=learner, files=[IncomingFile("original.py", b"x")]
    )
    other = Learner.objects.create(tenant=tenant, display_name="Other learner")
    with pytest.raises(ConfigurationError, match="different learner"):
        ingest_submission(**options, learner=other, files=[IncomingFile("other.py", b"y")])
    assert original.assets.get().path == "original.py"


def test_replacement_preserves_existing_runs_and_advances_attempts(
    tenant, assignment, learner, rubric
):
    def submit(data, ref="revision"):
        return ingest_submission(
            tenant=tenant,
            assignment=assignment,
            learner=learner,
            external_ref=ref,
            files=[IncomingFile("answer.txt", data)],
        )

    first = submit(b"first")
    run = EvaluationRun.objects.create(tenant=tenant, submission=first, rubric=rubric)
    step = EvaluationStep.objects.create(
        tenant=tenant, run=run, asset=first.assets.get(), worker="fixture"
    )
    second = submit(b"second")
    third = submit(b"third")
    fourth = submit(b"fourth", ref="other")
    step.refresh_from_db()
    assert step.asset.text_content == "first"
    assert run.submission.assets.get() == step.asset
    assert first.pk != second.pk and second.pk == third.pk
    assert third.assets.get().text_content == "third"
    assert [first.attempt, second.attempt, third.attempt, fourth.attempt] == [1, 2, 3, 4]
