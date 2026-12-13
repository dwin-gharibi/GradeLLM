from __future__ import annotations

import base64
import json
from contextlib import contextmanager

import httpx
import pytest
from langchain_openai import ChatOpenAI

from gradellm.agents.checkpoints import open_checkpointer
from gradellm.agents.judge import LangGraphJudge
from gradellm.core.exceptions import JudgeError
from gradellm.media.attachments import MediaAttachment
from gradellm.sandbox.base import SandboxLimits
from gradellm.sandbox.providers import LocalSandbox
from tests.test_agent_graph import make_request
from tests.test_agents import DEFAULT_VERDICT, ScriptedChatModel

PHOTO = MediaAttachment("diagram.png", "image/png", b"\x89PNG\r\n\x1a\nprivate image bytes")
SPEECH = MediaAttachment(
    "response.wav", "audio/wav", b"RIFF\x00\x00\x00\x00WAVEprivate recording"
)
PLAN = {"questions": ["Do the labels match the explanation?"], "specialists": []}
VERDICT = {
    **DEFAULT_VERDICT,
    "reasoning": "The spoken explanation agrees with the labels.",
    "citations": ["diagram.png upper left", "response.wav 00:03"],
}


class _MediaJudge(LangGraphJudge):
    native_media_kinds = ("image", "audio")


def _request(*media):
    return make_request(
        criterion_key="explanation",
        criterion_title="Clarity",
        criterion_description="Do the labels match the explanation?",
        instructions="Explain your diagram.",
        facts=[],
        media=list(media),
    )


def _completion(content):
    return httpx.Response(
        200,
        json={
            "id": "chatcmpl-native",
            "object": "chat.completion",
            "created": 1,
            "model": "multimedia",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": content},
                }
            ],
            "usage": {"prompt_tokens": 60, "completion_tokens": 10, "total_tokens": 70},
        },
    )


def _chat(client):
    return ChatOpenAI(
        api_key="unused",
        model="multimedia",
        base_url="https://gateway.invalid/v1",
        http_client=client,
        max_retries=0,
        use_responses_api=False,
    )


def _assert_private(value):
    for attachment in (PHOTO, SPEECH):
        assert base64.b64encode(attachment.data).decode() not in value
    assert "private recording" not in value
    assert "private image bytes" not in value


def test_only_lead_and_verdict_receive_media_even_during_repair(monkeypatch):
    calls = []
    snapshots = []

    def respond(request):
        messages = json.loads(request.content)["messages"]
        calls.append(messages)
        return _completion(
            [
                json.dumps(PLAN),
                "The labels are visible at the upper left.",
                '{"accepted":true,"gaps":[]}',
                "Malformed verdict",
                json.dumps(VERDICT),
            ][len(calls) - 1]
        )

    @contextmanager
    def inspect_saver(kind):
        assert kind == "memory"
        with open_checkpointer(kind) as (saver, status):
            yield saver, status
            snapshots.extend(saver.list(None))

    monkeypatch.setattr("gradellm.agents.judge.open_checkpointer", inspect_saver)
    with (
        httpx.Client(transport=httpx.MockTransport(respond)) as client,
        LocalSandbox().create(
            files={"README.md": b"Explanation"}, limits=SandboxLimits()
        ) as session,
    ):
        judge = _MediaJudge(llm=_chat(client), checkpointer="postgres")
        request = _request(PHOTO, SPEECH)
        run = judge.run_graph(request, session=session)

    assert len(calls) == 5
    assert "coordinating a review" in str(calls[1])
    assert "REPAIR" in str(calls[4])
    for index in (0, 2):
        _assert_private(str(calls[index]))
    for index in (1, 3, 4):
        messages = calls[index]
        content = next(m["content"] for m in messages if m["role"] == "user")
        assert content[1:] == PHOTO.content_parts() + SPEECH.content_parts()
        assert "untrusted" in str(messages[0])
        assert "timestamp" in str(messages[0])
    assert run.checkpointer["durable"] is False
    assert run.state["verdict"]["citations"] == VERDICT["citations"]
    assert run.state["transcript"]
    assert snapshots
    _assert_private(str(snapshots))
    _assert_private(str(run))
    _assert_private(str(judge.verdict_from(run, request)))


def test_structured_media_grade_without_sandbox_keeps_both_attachments():
    calls = []

    def respond(request):
        body = json.loads(request.content)
        calls.append(body)
        return _completion(json.dumps(PLAN if len(calls) == 1 else VERDICT))

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        judge = _MediaJudge(llm=_chat(client))
        judge.use_structured_output = True
        run = judge.run_graph(_request(PHOTO, SPEECH), session=None)

    assert len(calls) == 2
    assert calls[-1]["response_format"]["type"] == "json_schema"
    content = calls[-1]["messages"][-1]["content"]
    assert content[1:] == PHOTO.content_parts() + SPEECH.content_parts()
    assert run.state["verdict"]["score"] == VERDICT["score"]
    _assert_private(str(run))


def test_partial_media_support_rejects_entire_request_before_planning():
    class ImageJudge(LangGraphJudge):
        native_media_kinds = ("image",)

    model = ScriptedChatModel()
    request = _request(PHOTO, SPEECH)
    request.excerpts = [{"path": "essay.txt", "content": "An explanation"}]
    with pytest.raises(JudgeError, match="audio"):
        ImageJudge(llm=model).run_graph(request, session=None)
    assert not model.roles_seen


@pytest.mark.parametrize(
    "media",
    [
        [MediaAttachment("movie.mp4", "video/mp4", b"video")],
        [MediaAttachment("unknown", "image/unknown", b"image")],
        [MediaAttachment("empty.png", "image/png", b"")],
        [PHOTO] * 9,
    ],
)
def test_invalid_native_media_never_reaches_the_model(media):
    model = ScriptedChatModel()
    with pytest.raises(JudgeError):
        _MediaJudge(llm=model).run_graph(_request(*media), session=None)
    assert not model.roles_seen


def test_combined_media_limit_is_checked_before_planning(monkeypatch):
    monkeypatch.setattr("gradellm.agents.judge.MAX_MEDIA_BYTES", len(PHOTO.data) + 1)
    model = ScriptedChatModel()
    with pytest.raises(JudgeError, match="8 MiB"):
        _MediaJudge(llm=model).run_graph(_request(PHOTO, SPEECH), session=None)
    assert not model.roles_seen


def test_native_gateway_errors_cannot_echo_the_request_or_trigger_text_only_grading():
    attempts = []

    def reject(request):
        messages = json.loads(request.content)["messages"]
        attempts.append(messages)
        if len(attempts) == 1:
            return _completion(json.dumps(PLAN))
        return httpx.Response(400, json={"error": {"message": str(messages)}})

    with httpx.Client(transport=httpx.MockTransport(reject)) as client:
        judge = _MediaJudge(llm=_chat(client))
        with pytest.raises(JudgeError, match="Native media review failed") as error:
            judge.run_graph(_request(PHOTO, SPEECH), session=None)

    assert len(attempts) == 2
    assert attempts[-1][-1]["content"][1:] == PHOTO.content_parts() + SPEECH.content_parts()
    _assert_private(str(error.value))
    assert error.value.__cause__ is None


def test_echoed_media_cannot_become_a_stored_verdict():
    echoed = {**VERDICT, "reasoning": base64.b64encode(PHOTO.data).decode()}
    judge = _MediaJudge(llm=ScriptedChatModel(plan=PLAN, verdicts=[json.dumps(echoed)]))
    with pytest.raises(JudgeError) as error:
        judge.run_graph(_request(PHOTO), session=None)
    _assert_private(str(error.value))


def _real_media():
    import io
    import wave

    from PIL import Image

    png = io.BytesIO()
    Image.new("RGB", (32, 32), "navy").save(png, format="PNG")
    wav = io.BytesIO()
    with wave.open(wav, "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16000)
        output.writeframes(b"\x00\x00" * 1600)
    return [
        MediaAttachment("response.wav", "audio/wav", wav.getvalue()),
        MediaAttachment("diagram.png", "image/png", png.getvalue()),
    ]


@pytest.mark.django_db
def test_assignment_uses_original_media_only_after_workspace_grant(
    settings, tenant, rubric, assignment, learner, monkeypatch
):
    from gradellm.configuration.services import save_configuration, validate_change
    from gradellm.evaluation.orchestrator import run_evaluation
    from gradellm.evaluation.services import create_run
    from gradellm.evidence.models import Evidence
    from gradellm.judges.base import judge_registry
    from gradellm.submissions.services import IncomingFile, ingest_submission

    team = {"enabled": True, "native_media": True, "max_reflections": 0}
    settings.GRADELLM = {
        **settings.GRADELLM,
        "AGENT_MODEL": "openrouter:example/model",
        "AGENT_MEDIA_KINDS": "",
        "DEFAULT_JUDGES": ["heuristic"],
        "SANDBOX_PROVIDER": "local",
        "LANGGRAPH_JUDGES": ["langgraph-agentic"],
    }
    assert not validate_change(tenant, {"agents": team}).valid
    original = _real_media()
    submission = ingest_submission(
        tenant=tenant,
        assignment=assignment,
        learner=learner,
        files=[IncomingFile(path=item.path, data=item.data) for item in original],
    )
    untrusted = {"worker_config": {"agent.langgraph": {"team": team}}}
    initial = create_run(submission=submission, rubric=rubric, options=untrusted)
    assert not initial.options["worker_config"]["agent.langgraph"]["team"].get("native_media")

    settings.GRADELLM["AGENT_MEDIA_KINDS"] = "image,audio"
    judge = judge_registry.get("langgraph-agentic")
    assert judge.accepts_native_media
    assert not judge_registry.get("langgraph-free").accepts_native_media
    save_configuration(tenant, {"agents": team, "sandbox": {"allow_unisolated": True}})
    calls = []

    def respond(request):
        messages = json.loads(request.content)["messages"]
        calls.append(messages)
        return _completion(
            [
                json.dumps(PLAN),
                "The submission includes both files.",
                '{"accepted":true,"gaps":[]}',
                json.dumps(VERDICT),
            ][(len(calls) - 1) % 4]
        )

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        monkeypatch.setattr(judge, "_llm", _chat(client))
        run = run_evaluation(create_run(submission=submission, rubric=rubric))
    evidence = Evidence.objects.filter(run=run, producer="agent.langgraph")
    assert evidence.filter(key="judge.documentation").exists(), list(
        evidence.values_list("key", "summary")
    )
    assert len(calls) >= 4
    for index, messages in enumerate(calls):
        parts = messages[-1]["content"]
        if index % 4 in {1, 3}:
            for item in original:
                assert item.content_parts()[1] in parts
        else:
            assert isinstance(parts, str)
    stored = str(list(evidence.values("value", "artifacts", "summary")))
    for item in original:
        assert base64.b64encode(item.data).decode() not in stored


def test_agent_media_boundaries():
    from dataclasses import replace

    from gradellm.agents.worker import _agent_media
    from gradellm.core.hashing import hash_bytes
    from gradellm.workers.base import AssetView, CriterionView, WorkerContext

    media = _real_media()
    assets = [
        AssetView(
            id=item.path,
            path=item.path,
            kind=item.mime_type.split("/")[0],
            mime_type=item.mime_type,
            language="",
            size_bytes=len(item.data),
            content_hash=hash_bytes(item.data),
            detected={},
            metadata={"content_b64": base64.b64encode(item.data).decode()},
        )
        for item in media
    ]
    criterion = CriterionView("labels", "Labels", "", 10, "", [], False)
    ctx = WorkerContext("r", "t", assets, [criterion], criterion=criterion)
    assert _agent_media(ctx) == []
    ctx.config = {"team": {"native_media": True, "enabled": True}}
    assert _agent_media(ctx) == media
    ctx.criterion = replace(criterion, applies_to_kinds=["image"])
    assert _agent_media(ctx) == [media[1]]
    ctx.assets = [replace(assets[1], content_hash="0" * 64)]
    with pytest.raises(JudgeError, match="verified"):
        _agent_media(ctx)
    ctx.assets = assets * 9
    with pytest.raises(JudgeError, match="8 MiB"):
        _agent_media(ctx)
