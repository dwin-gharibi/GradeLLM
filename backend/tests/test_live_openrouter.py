from __future__ import annotations

import os
from uuid import uuid4

import pytest

from gradellm.gateway.transports.openrouter import _reset_capability_cache
from gradellm.judges.base import JudgeRequest, judge_registry

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        not (
            os.environ.get("OPENROUTER_API_KEY")
            and os.environ.get("GRADELLM_LIVE_TESTS") == "1"
        ),
        reason="set GRADELLM_LIVE_TESTS=1 and OPENROUTER_API_KEY to run live tests",
    ),
]

README = """\
# LRU Cache

A least-recently-used cache with O(1) get and put.

## Install

    pip install lru-cache

## Usage

    from lru import LRUCache
    cache = LRUCache(capacity=128)
    cache.put("a", 1)
    cache.get("a")

## Design

An ordered dict keeps insertion order; `move_to_end` promotes a key on read,
so eviction is always `popitem(last=False)`.
"""


@pytest.fixture
def documentation_request():
    return JudgeRequest(
        criterion_key="documentation",
        criterion_title="Documentation",
        criterion_description=(
            "Is the project documented well enough for a new contributor to "
            "install it, use it, and understand the design?"
        ),
        max_score=25.0,
        mode="balanced",
        instructions="Implement an LRU cache and document it.",
        excerpts=[{"path": "README.md", "language": "markdown", "content": README}],
        facts=[
            {"key": "doc.word_count", "summary": "78 words", "value": 78},
            {
                "key": "rule.licence_present",
                "summary": "No licence file was found",
                "value": False,
            },
        ],
        seed=7,
    )


@pytest.fixture(autouse=True)
def clean_capability_cache():
    _reset_capability_cache()
    yield


def _judge_or_skip(name, request_):
    from gradellm.core.exceptions import TransientError

    judge = judge_registry.get(name)
    try:
        return judge.judge(request_)
    except TransientError as exc:
        pytest.skip(f"{name} unavailable right now: {exc}")


@pytest.mark.parametrize("judge_name", ["or-nemotron-free", "or-ling-free"])
def test_a_free_model_returns_a_usable_verdict(judge_name, documentation_request):
    verdict = _judge_or_skip(judge_name, documentation_request)

    assert 0 <= verdict.score <= 25
    assert 0 <= verdict.confidence <= 1
    assert verdict.reasoning.strip(), "a verdict with no reasoning is not auditable"
    assert verdict.raw.get("provider"), "the serving provider should be recorded"


def test_the_schema_path_and_the_prompt_path_agree_on_shape(documentation_request):
    structured = _judge_or_skip("or-liquid-free", documentation_request)
    prompted = _judge_or_skip("or-ling-free", documentation_request)

    for verdict in (structured, prompted):
        assert isinstance(verdict.strengths, list)
        assert isinstance(verdict.weaknesses, list)
        assert isinstance(verdict.citations, list)


def test_a_judge_does_not_contradict_a_verified_fact(documentation_request):
    verdict = _judge_or_skip("or-ling-free", documentation_request)

    praise = " ".join(verdict.strengths).lower()
    assert (
        "licence" not in praise and "license" not in praise
    ), f"the judge credited a licence the facts say is absent: {verdict.strengths}"


@pytest.mark.django_db(transaction=True)
def test_a_full_run_grades_against_a_live_panel(submission, rubric, settings):
    from gradellm.core.enums import EvidenceKind, RunStatus
    from gradellm.evaluation.orchestrator import run_evaluation
    from gradellm.evaluation.services import create_run
    from gradellm.evidence.models import Evidence

    settings.GRADELLM = {
        **settings.GRADELLM,
        "DEFAULT_JUDGES": ["or-nemotron-free", "or-ling-free"],
    }

    run = run_evaluation(
        create_run(
            submission=submission,
            rubric=rubric,
            options={"no_cache": True, "cache_salt": uuid4().hex},
        )
    )

    assert run.status in {RunStatus.COMPLETED, RunStatus.NEEDS_REVIEW}
    assert run.grade is not None

    judgments = list(Evidence.objects.filter(run=run, kind=EvidenceKind.JUDGMENT))
    models = {j.judge for j in judgments if j.judge}
    expected = {judge_registry.get(name).model for name in settings.GRADELLM["DEFAULT_JUDGES"]}
    assert models == expected, f"expected both OpenRouter models, got {models}"
    assert len(judgments) == len(expected) * rubric.criteria.count()
    for criterion in rubric.criteria.all():
        assert {
            item.judge for item in judgments if item.criterion_id == criterion.id
        } == expected
    assert all(not item.cache_hit and item.tokens_used > 0 for item in judgments)
    assert not run.evidence.filter(
        key__in=["judge.unavailable", "judge.failed", "judge.no_verdict", "judge.incomplete"]
    ).exists()

    scores = [float(j.value["score"]) for j in judgments if "score" in (j.value or {})]
    assert scores, "the panel produced no scores"

    assert all(j.summary.strip() for j in judgments)
    print("LIVE_PANEL", str(run.id), sorted(models), len(judgments), run.status)


ECONOMY_PANEL = [
    "or-mistral-cheap",
    "or-llama-cheap",
    "or-qwen-cheap",
    "or-gptoss-cheap",
    "or-deepseek-cheap",
]


@pytest.mark.parametrize("judge_name", ECONOMY_PANEL)
def test_every_economy_judge_returns_a_scored_verdict(judge_name, documentation_request):
    verdict = _judge_or_skip(judge_name, documentation_request)

    assert 0 <= verdict.score <= documentation_request.max_score
    assert verdict.reasoning.strip(), "a verdict with no reasoning cannot be shown to a learner"
    assert 0 <= verdict.confidence <= 1


@pytest.mark.parametrize("judge_name", ECONOMY_PANEL)
def test_no_economy_judge_contradicts_a_verified_fact(judge_name, documentation_request):
    verdict = _judge_or_skip(judge_name, documentation_request)
    text = verdict.reasoning.lower()

    claims_a_licence = any(
        phrase in text
        for phrase in (
            "licence is present",
            "license is present",
            "includes a licence",
            "includes a license",
            "licence file is included",
            "license file is included",
        )
    )
    assert (
        not claims_a_licence
    ), f"{judge_name} asserted a licence that does not exist: {text[:200]}"


@pytest.mark.parametrize("judge_name", ECONOMY_PANEL)
def test_every_economy_judge_reports_what_it_cost(judge_name, documentation_request):
    verdict = _judge_or_skip(judge_name, documentation_request)
    assert verdict.tokens_used > 0, "a real call always reports tokens"
    assert verdict.cost_usd >= 0


@pytest.mark.django_db
def test_the_panel_disagrees_where_disagreement_is_expected(submission, rubric, settings):
    from gradellm.evaluation.orchestrator import run_evaluation
    from gradellm.evaluation.services import create_run
    from gradellm.scoring.models import CriterionScore

    settings.GRADELLM = {**settings.GRADELLM, "DEFAULT_JUDGES": ECONOMY_PANEL}
    run = run_evaluation(create_run(submission=submission, rubric=rubric))

    assert run.grade is not None, "the panel produced no grade at all"
    scores = {s.criterion.key: s for s in CriterionScore.objects.filter(run=run)}
    assert scores, "no criterion was scored"

    for key, score in scores.items():
        assert 0 <= score.disagreement <= 1, f"{key} reported disagreement {score.disagreement}"
        assert 0 <= score.confidence <= 1

    assert run.total_cost_usd > 0, "a live panel that cost nothing did not run"


@pytest.mark.django_db
def test_a_judge_that_fails_is_recorded_rather_than_dropped(submission, rubric, settings):
    from gradellm.evaluation.orchestrator import run_evaluation
    from gradellm.evaluation.services import create_run
    from gradellm.evidence.models import Evidence

    settings.GRADELLM = {
        **settings.GRADELLM,
        "DEFAULT_JUDGES": ["or-qwen-cheap", "or-gptoss-cheap"],
    }
    run = run_evaluation(create_run(submission=submission, rubric=rubric))

    judgments = Evidence.objects.filter(run=run, modality="judge", kind="judgment")
    failures = Evidence.objects.filter(run=run, kind="error", key__startswith="judge.")

    answered = {(e.value or {}).get("judge") for e in judgments}
    assert answered, "no judge answered at all"
    if failures.exists():
        for failure in failures:
            assert failure.summary.strip(), "a failure with no reason is not a record"


@pytest.mark.parametrize("judge_name", ["or-nemotron-free", "or-ling-free"])
@pytest.mark.parametrize(
    ("design", "expected_points"),
    [
        ("The web request handles the job synchronously using process memory.", 0),
        ("Persist queued jobs in PostgreSQL. A worker claims each job to run it.", 5),
        (
            "Persist queued jobs in PostgreSQL. A worker claims each job to run it. "
            "The worker inserts the result under a unique job ID and marks the job "
            "complete in the same transaction. Redelivery returns the stored result.",
            10,
        ),
    ],
)
def test_software_design_mark_scheme(judge_name, design, expected_points):
    import json
    from time import perf_counter
    from uuid import uuid4

    case = JudgeRequest(
        criterion_key="queue_reliability",
        criterion_title="Reliable asynchronous job processing",
        criterion_description=(
            "Award exactly 5 points for an explicit durable job queue with a worker, "
            "and exactly 5 for idempotent recording of results on redelivery. "
            "Each requirement is binary. Only the two requirements count."
        ),
        mode="exam",
        max_score=10,
        excerpts=[{"path": "design.md", "content": design}],
        seed=7,
        cache_salt=str(uuid4()),
    )
    started = perf_counter()
    verdict = judge_registry.get(judge_name).judge(case)
    print(
        "DESIGN_BENCH "
        + json.dumps(
            {
                "judge": judge_name,
                "expected": expected_points,
                "score": verdict.score,
                "seconds": round(perf_counter() - started, 2),
                "tokens": verdict.tokens_used,
                "cost_usd": str(verdict.cost_usd),
                "citations": len(verdict.citations),
            }
        ),
        flush=True,
    )
    assert not verdict.from_cache
    assert verdict.reasoning and verdict.citations
    assert verdict.score == expected_points


@pytest.mark.django_db(transaction=True)
def test_live_partial_panel_requires_review_and_recovers(submission, rubric):
    from gradellm import actions
    from gradellm.core.enums import EvidenceKind, RunStatus
    from gradellm.evaluation.orchestrator import run_evaluation
    from gradellm.evaluation.services import create_run

    rubric.criteria.exclude(key="documentation").delete()
    run = run_evaluation(
        create_run(
            submission=submission,
            rubric=rubric,
            options={
                "judges": ["or-ling-free", "unavailable-specified"],
                "workers": ["judge.panel"],
                "no_cache": True,
                "cache_salt": uuid4().hex,
            },
        )
    )
    active = run.evidence.filter(criterion__key="documentation", superseded_by__isnull=True)
    assert run.status == RunStatus.NEEDS_REVIEW
    assert run.grade.needs_human_review and not run.grade.is_released
    assert active.filter(key="judge.incomplete").exists()
    initial = active.get(kind=EvidenceKind.JUDGMENT)
    assert initial.judge == judge_registry.get("or-ling-free").model
    assert initial.tokens_used > 0 and not initial.cache_hit
    actions.rejudge(
        run=run,
        actor=None,
        judges=["or-ling-free"],
        criteria=["documentation"],
        reason="Repeat the assessment with the available provider.",
    )
    run.refresh_from_db()
    current = active.get(kind=EvidenceKind.JUDGMENT)
    assert current.id != initial.id and current.judge == initial.judge
    assert current.tokens_used > 0 and not current.cache_hit
    assert not active.filter(key="judge.incomplete").exists()
    assert not any("part of the requested panel" in msg for msg in run.grade.review_reasons)


@pytest.mark.django_db(transaction=True)
def test_live_pdf_and_source_are_graded_together(tenant):
    import base64
    import io

    from reportlab.pdfgen.canvas import Canvas
    from rest_framework.test import APIClient

    from gradellm.tenancy.services import issue_api_key

    _, key = issue_api_key(
        tenant=tenant, name="live-attachments", scopes=["rubric.read", "run.execute"]
    )
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {key}")
    document = io.BytesIO()
    canvas = Canvas(document)
    canvas.drawString(30, 680, "The train travelled 250 metres.")
    canvas.showPage()
    canvas.save()
    files = [
        {"path": path, "content_base64": base64.b64encode(body).decode("ascii")}
        for path, body in (
            ("field-notes.pdf", document.getvalue()),
            ("measurement.py", b"elapsed_seconds = 15\n"),
        )
    ]
    preview = client.post("/api/v1/inspect/", {"files": files}, format="json")
    assert preview.status_code == 200
    readings = {r["path"]: r for r in preview.json()["read"]}
    assert "250 metres" in readings["field-notes.pdf"]["excerpt"]
    assert "elapsed_seconds = 15" in readings["measurement.py"]["excerpt"]
    response = client.post(
        "/api/v1/judge/",
        {
            "criterion": (
                "Award 5 points if the PDF states a distance in metres and 5 if the "
                "Python file defines elapsed_seconds with a positive numeric value. "
                "Each check is binary. Only these two requirements count."
            ),
            "judges": ["or-ling-free"],
            "files": files,
            "refresh": True,
        },
        format="json",
    )
    assert response.status_code == 200
    body = response.json()
    assert body["panel"] == {
        "used": ["or-ling-free"],
        "unavailable": [],
        "failed": [],
        "refused": [],
    }
    (verdict,) = body["verdicts"]
    assert verdict["judge"] == judge_registry.get("or-ling-free").model
    assert verdict["tokens_used"] > 0 and not verdict["from_cache"]
    assert verdict["score"] == 10
