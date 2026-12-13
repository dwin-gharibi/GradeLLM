import json
import os

import pytest

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.live,
    pytest.mark.skipif(
        os.getenv("GRADELLM_LIVE_TESTS") != "1" or not os.getenv("OPENROUTER_API_KEY"),
        reason="A live account and explicit opt-in are required",
    ),
]


@pytest.mark.parametrize(
    ("reviewer", "answer", "missing"),
    [
        ("units", "The distance was 42 metres.", ["seconds"]),
        ("units", "The experiment took 15 seconds to travel 30 metres.", []),
        ("report", "The elapsed time was 8 seconds.", ["metres"]),
        ("report", "My measurements were 8 and 30.", ["metres", "seconds"]),
    ],
)
def test_live_reviewer_uses_granted_tool_and_records_a_grade(
    tenant, learner, settings, reviewer, answer, missing
):
    from gradellm.configuration.services import save_configuration
    from gradellm.evaluation.orchestrator import run_evaluation
    from gradellm.evaluation.services import create_run
    from gradellm.graders.models import GraderProfile, WorkspaceExtension
    from gradellm.rubrics.models import Check, Criterion, Rubric
    from gradellm.submissions.models import Assignment
    from gradellm.submissions.services import IncomingFile, ingest_submission

    model = os.getenv("GRADELLM_LIVE_AGENT_MODEL", "nvidia/nemotron-3.5-lightning:free")
    settings.GRADELLM = {
        **settings.GRADELLM,
        "SANDBOX_PROVIDER": "local",
        "DEFAULT_JUDGES": ["langgraph-agentic"],
        "LANGGRAPH_JUDGES": ["langgraph-agentic"],
        "AGENT_MODEL": f"openrouter:{model}",
        "AGENT_MAX_TOKENS": 3200,
        "AGENT_TIMEOUT_S": 45,
        "AGENT_REASONING_TOKENS": 512,
    }

    skill = WorkspaceExtension.objects.create(
        tenant=tenant,
        title="Units",
        kind="skill",
        description="Check the answer file for units of distance and time.",
        terms=["metres", "seconds"],
        sample="one second",
    )
    if reviewer == "report":
        skill = WorkspaceExtension.objects.create(
            tenant=tenant,
            title="Report inspector",
            kind="plugin",
            description="Check for the two measurement units and the report outline.",
            checks=[skill.name, "document_outline"],
        )
    lead = GraderProfile.objects.create(
        tenant=tenant,
        slug=reviewer,
        title="Lab report" if reviewer == "report" else "Measurement units",
        description="Verify units in a lab report.",
        skills=["read", skill.name],
        tool_allowlist=[skill.tool],
        sandbox_mode="isolated",
        harness="focused",
        brief=(
            f"Call the {skill.tool} tool with path answer.txt before reporting. "
            "Cite its output. Report which units are absent."
        ),
    )
    save_configuration(
        tenant,
        {
            "sandbox": {"allow_unisolated": True},
            "agents": {
                "enabled": False,
                "lead_profile": lead.slug,
                "max_reflections": 0,
                "max_steps": 10,
            },
        },
    )
    rubric = Rubric.objects.create(
        tenant=tenant, slug="lab-report", title="Lab report", total_points=25
    )
    criterion = Criterion.objects.create(
        tenant=tenant,
        rubric=rubric,
        key="units",
        title="Measurement units",
        description=(
            "Check answer.txt for metres and seconds. "
            "Award half the available credit for each unit present."
        ),
        weight=rubric.total_points,
        modality_weights={"judge": 1},
    )
    Check.objects.create(
        tenant=tenant,
        criterion=criterion,
        key="units",
        check_type=Check.CheckType.JUDGE,
        config={"langgraph": True},
    )
    rubric.refresh_fingerprint()
    assignment = Assignment.objects.create(
        tenant=tenant,
        slug="measurements",
        title="Measurements",
        instructions="Report the distance in metres and the elapsed time in seconds.",
        default_rubric=rubric,
    )
    submission = ingest_submission(
        tenant=tenant,
        assignment=assignment,
        learner=learner,
        files=[IncomingFile(path="answer.txt", data=answer.encode())],
    )
    run = run_evaluation(
        create_run(
            submission=submission,
            options={"workers": ["agent.langgraph"], "no_cache": True},
        )
    )
    evidence = run.evidence.all()
    print("AGENT_TEAM", model, run.status, list(evidence.values_list("key", flat=True)))
    for event in evidence.filter(kind="error"):
        print("AGENT_ERROR", event.summary[:200])
    assert run.status in {"completed", "needs_review"}
    assert run.steps.get().worker == "agent.langgraph"
    judgment = evidence.judgments().get()
    assert judgment.producer == "agent.langgraph"
    assert judgment.key == f"judge.{criterion.key}"
    assert judgment.judge == model
    assert not judgment.cache_hit
    record = run.spend_records.get()
    assert (record.judge, record.model, record.outcome) == ("langgraph-agentic", model, "ok")
    assert record.total_tokens == judgment.tokens_used > 0
    calls = evidence.get(key=f"agent.transcript.{criterion.key}").artifacts["transcript"]
    assert calls and all(row["tool"] == skill.tool for row in calls)
    assert any(
        row["ok"]
        and all(
            ("Missing · " + unit in row["result"]) == (unit in missing)
            and unit in row["result"]
            for unit in ("seconds", "metres")
        )
        for row in calls
    )
    verdict = judgment.value
    expected = (2 - len(missing)) * criterion.weight / 2
    print("VERIFIED_CALLS", len(calls), "CREDIT", verdict["score"], "OF", criterion.weight)
    assert verdict["score"] == expected
    assert run.criterion_scores.get(criterion=criterion).points == expected
    assert run.grade.total_points == expected
    assert run.grade.max_points == criterion.weight
    print(
        "LIVE_GRADE",
        json.dumps(
            {
                "run": str(run.id),
                "reviewer": lead.title,
                "model": judgment.judge,
                "judge": record.judge,
                "tokens": record.total_tokens,
                "cache_hit": judgment.cache_hit,
                "answer": answer,
                "tool": skill.title,
                "tool_calls": len(calls),
                "findings": next(row["result"][:700] for row in calls if row["ok"]),
                "score": run.grade.total_points,
                "max_points": run.grade.max_points,
                "reason": verdict.get("reasoning", judgment.summary)[:800],
                "expected": expected,
                "status": run.status,
            },
            ensure_ascii=False,
        ),
    )
