import base64
import io

import httpx
import pytest
from PIL import Image
from rest_framework.test import APIClient

from gradellm.gateway import CompletionRequest, Deployment
from gradellm.gateway.errors import DeploymentFailure
from gradellm.gateway.transports.litellm import LiteLLMTransport
from gradellm.judges.providers.litellm import LiteLLMJudge
from gradellm.media.attachments import MediaAttachment
from gradellm.tenancy.services import issue_api_key


def test_proxy_passes_bytes_auth_and_accounts_for_usage(monkeypatch):
    monkeypatch.setenv("LITELLM_API_KEY", "local-fixture")
    monkeypatch.setenv("LITELLM_BASE_URL", "http://proxy.test/v1/")
    media = MediaAttachment("figure.png", "image/png", b"example")

    def respond(url, *, json, headers, **kwargs):
        assert url == "http://proxy.test/v1/chat/completions"
        assert headers["Authorization"] == "Bearer local-fixture"
        parts = json["messages"][1]["content"]
        assert parts[-1]["image_url"]["url"].endswith(base64.b64encode(media.data).decode())
        return httpx.Response(
            200,
            headers={"x-litellm-response-cost": "0.025"},
            json={
                "model": "class-panel",
                "choices": [{"message": {"content": "accepted"}}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 4, "total_tokens": 7},
            },
        )

    monkeypatch.setattr(httpx, "post", respond)
    result = LiteLLMTransport().complete(
        LiteLLMJudge().gateway_deployment(),
        CompletionRequest(system="s", user="u", media=[media]),
    )
    assert str(result.cost_usd) == "0.025"
    assert (result.input_tokens, result.output_tokens, result.tokens_used) == (3, 4, 7)
    assert (
        media.fingerprint != MediaAttachment(media.path, media.mime_type, b"other").fingerprint
    )


@pytest.mark.parametrize(
    ("status", "failure"), [(401, "auth"), (429, "rate_limit"), (503, "transport")]
)
def test_proxy_classifies_failures_without_exposing_upstream_bodies(
    monkeypatch, status, failure
):
    monkeypatch.setenv("LITELLM_BASE_URL", "http://proxy.test/v1")
    monkeypatch.setattr(
        httpx,
        "post",
        lambda *args, **kwargs: httpx.Response(
            status, text="private body", headers={"retry-after": "5"}
        ),
    )
    with pytest.raises(DeploymentFailure) as error:
        LiteLLMTransport().complete(
            Deployment("example", "litellm", "judge", api_key="fixture"),
            CompletionRequest(system="s", user="u"),
        )
    assert error.value.failure == failure
    assert error.value.retry_after == 5
    assert "private body" not in str(error.value)


@pytest.mark.django_db
def test_a_visual_only_submission_requires_a_judge_that_can_see_it(tenant):
    _, secret = issue_api_key(tenant=tenant, name="fixture", scopes=["run.execute"])
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {secret}")
    image = io.BytesIO()
    Image.new("RGB", (8, 8), "blue").save(image, "PNG")
    response = client.post(
        "/api/v1/judge/",
        {
            "criterion": "Identify the color",
            "judges": ["heuristic"],
            "files": [
                {
                    "path": "figure.png",
                    "content_base64": base64.b64encode(image.getvalue()).decode(),
                }
            ],
        },
        format="json",
    )
    assert response.status_code == 400
    assert "multimedia judge" in str(response.data)


@pytest.mark.django_db
def test_multipart_submission_enters_the_same_ingestion_path_as_inline(tenant, assignment):
    from django.core.files.uploadedfile import SimpleUploadedFile

    _, secret = issue_api_key(tenant=tenant, name="fixture", scopes=["*"])
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {secret}")
    body = {
        "assignment": assignment.slug,
        "auto_evaluate": False,
        "files": [
            SimpleUploadedFile("design.md", b"Use a persistent queue."),
            SimpleUploadedFile("app.py", b"class Queue: pass"),
        ],
    }
    result = client.post("/api/v1/submissions/", body, format="multipart")
    assert result.status_code == 201, result.data
    from gradellm.submissions.models import Asset

    assert set(
        Asset.objects.filter(submission_id=result.data["submission"]["id"]).values_list(
            "path", flat=True
        )
    ) == {"design.md", "app.py"}
    invalid = client.post(
        "/api/v1/submissions/",
        {
            "assignment": assignment.slug,
            "files": [{"path": "design.md", "content_base64": "?"}],
        },
        format="json",
    )
    assert invalid.status_code == 400


@pytest.mark.django_db
def test_an_adhoc_call_enforces_the_callers_virtual_key(tenant):
    from gradellm.spend.models import SpendRecord
    from gradellm.spend.services import create_virtual_key

    issued = create_virtual_key(
        tenant=tenant,
        name="Design reviewers",
        team="architecture",
        allowed_model_groups=["litellm"],
        scopes=["run.execute"],
    )
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {issued.secret}")
    result = client.post(
        "/api/v1/judge/",
        {
            "criterion": "Is the code explained?",
            "text": "A queue stores pending jobs.",
            "judges": ["heuristic"],
        },
        format="json",
    )
    assert result.status_code == 403, result.data
    assert not result.data["verdicts"]
    assert SpendRecord.objects.filter(tenant=tenant, virtual_key=issued.virtual_key).exists()


@pytest.mark.django_db
def test_mixed_file_upload_apportions_the_evidence_budget(tenant):
    from gradellm.judges.adhoc import MAX_CONTENT_BYTES

    _, secret = issue_api_key(tenant=tenant, name="fixture", scopes=["run.execute"])
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {secret}")
    text = ("# Design\n\nStore results in a durable queue.\n" * 1600).encode()
    files = [
        {"path": f"design-{i}.md", "content_base64": base64.b64encode(text).decode()}
        for i in range(8)
    ]
    assert len(text) * len(files) > MAX_CONTENT_BYTES
    response = client.post(
        "/api/v1/judge/",
        {"criterion": "Explain the design", "judges": ["heuristic"], "files": files},
        format="json",
    )
    assert response.status_code == 200, response.data
    assert len(response.data["read"]) == 8
    assert all(
        item["excerpt_truncated"] and item["included_facts"] > 0
        for item in response.data["read"]
    )


def test_configuration_reads_docker_status_without_starting_a_container(monkeypatch):
    from gradellm.sandbox.providers import DockerSandbox, _mount_probe_results

    monkeypatch.setattr("gradellm.sandbox.providers.shutil.which", lambda _: "/bin/docker")
    provider = DockerSandbox()
    monkeypatch.setattr(provider, "_probe_key", lambda: ("fixture-image", "/tmp", ""))
    monkeypatch.setattr(
        provider, "_daemon_responds", lambda: pytest.fail("a status read reached Docker")
    )
    assert provider.last_availability() is None
    import time

    monkeypatch.setitem(
        _mount_probe_results, provider._probe_key(), (time.monotonic() + 5, False)
    )
    assert provider.last_availability() is False
    monkeypatch.setitem(
        _mount_probe_results, provider._probe_key(), (time.monotonic() - 1, False)
    )
    assert provider.last_availability() is None


def test_judge_parses_json_strings_with_braces_and_skips_an_echoed_schema():
    from gradellm.judges.base import extract_json

    response = '{"type":"object","properties":{"score":{"type":"number"}}}\n{"score":7,"reasoning":"The student wrote an opening {."}'
    assert extract_json(response, required_key="score") == {
        "score": 7,
        "reasoning": "The student wrote an opening {.",
    }


def test_an_echoed_schema_is_never_a_cacheable_verdict():
    from gradellm.judges.pipeline import _worth_storing
    from gradellm.llmcache.base import ModelCall, ModelCompletion

    schema = {"properties": {"score": {"type": "number"}}}
    call = ModelCall(
        tenant_slug="class",
        provider="litellm",
        model="example",
        system_prompt="score",
        user_prompt="memo",
        response_schema=schema,
    )
    assert not _worth_storing(call, ModelCompletion(text="{}", parsed=schema))
    assert _worth_storing(call, ModelCompletion(text='{"score":4}', parsed={"score": 4}))


def test_text_model_can_decline_native_schema_support(monkeypatch):
    monkeypatch.setenv("LITELLM_BASE_URL", "http://local.test/v1")
    formats = []

    def respond(url, *, json, **kwargs):
        formats.append(json.get("response_format", {}).get("type"))
        if len(formats) == 1:
            return httpx.Response(
                400, text="response_format json_schema is not supported by this model"
            )
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"score":7}'}}]})

    monkeypatch.setattr(httpx, "post", respond)
    response = LiteLLMTransport().complete(
        Deployment("model", "litellm", "example", api_key="fixture"),
        CompletionRequest(
            system="criteria", user="submission", response_schema={"type": "object"}
        ),
    )
    assert formats == ["json_schema", None]
    assert response.text == '{"score":7}'
