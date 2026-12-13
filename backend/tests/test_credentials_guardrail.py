from __future__ import annotations

import pytest
from django.test import override_settings

from gradellm.guardrails import credentials
from gradellm.guardrails.base import GuardrailContext, run_pre_call

CONTEXT = GuardrailContext(
    tenant_slug="demo", run_id="r1", criterion_key="correctness", judge="claude"
)

SECRETS = {
    "anthropic": ("sk-ant-api03-" + "A" * 40, "sk-ant-api03-AAAA"),
    "openai": ("OPENAI_API_KEY=sk-proj-abcdefghijklmnopqrstuvwxyz012345", "sk-proj-abcd"),
    "openrouter": ("sk-or-v1-" + "0123456789abcdef" * 2 + "01234567", "sk-or-v1-0123"),
    "google": ("AIza" + "b" * 35, "AIzabbbb"),
    "aws_key_id": ("AKIAIOSFODNN7EXAMPLE", "AKIAIOSFODNN7EXAMPLE"),
    "aws_secret": (
        "aws_secret_access_key = wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
        "wJalrXUtnFEMI",
    ),
    "github": ("ghp_" + "0123456789abcdefghijklmnopqrstuvwxyzAB", "ghp_0123456789"),
    "slack": ("xoxb-1234567890-abcdefghij", "xoxb-1234567890"),
    "gradellm": ("Bearer glm_AbCdEfGhIjKlMnOpQrStUvWxYz0123456789", "glm_AbCdEfGh"),
    "private_key": ("-----BEGIN RSA " + "PRIVATE KEY-----MIIEow", "BEGIN RSA PRIVATE KEY"),
    "jwt": (
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abc123",
        "eyJhbGciOiJIUzI1NiJ9",
    ),
    "connection_string": ("postgres://user:hunter2pass@db:5432/app", "hunter2pass"),
}

INNOCENT = [
    "def add(a, b):\n    return a + b",
    "supercalifragilisticexpialidocious",
    "https://example.edu/courses/algorithms",
    "The submission uses an OrderedDict and move_to_end.",
    "import numpy as np\nx = np.arange(1000)",
]


@pytest.mark.parametrize("kind", sorted(SECRETS))
def test_a_credential_never_reaches_the_model(kind):
    text, needle = SECRETS[kind]

    with override_settings(GRADELLM={"GUARDRAILS": ["credentials"]}):
        report = run_pre_call(text, CONTEXT)

    assert needle not in report.text, (
        f"a {kind} credential in a submission is sent verbatim to a third-party "
        "model and stored in the evidence"
    )
    assert report.findings, "the credential was removed and nobody was told"


@pytest.mark.parametrize("text", INNOCENT)
def test_ordinary_submission_text_is_left_alone(text):
    with override_settings(GRADELLM={"GUARDRAILS": ["credentials"]}):
        report = run_pre_call(text, CONTEXT)

    assert report.text == text, "redacting ordinary code would corrupt what is graded"
    assert not report.findings


def test_the_finding_says_to_rotate_what_was_found():
    with override_settings(GRADELLM={"GUARDRAILS": ["credentials"]}):
        report = run_pre_call(SECRETS["github"][0], CONTEXT)

    assert "rotate" in report.findings[0].summary.lower(), (
        "a credential that reached this system is exposed whether or not it was "
        "redacted, and the report is where anyone would find out"
    )


def test_several_credentials_in_one_document_are_all_removed():
    document = "\n".join(text for text, _ in SECRETS.values())

    findings = credentials.detect(document)
    cleaned = credentials.redact(document, findings, "[{kind}]")

    for _, needle in SECRETS.values():
        assert needle not in cleaned, f"{needle} survived a multi-secret document"


def test_it_is_on_by_default():
    from django.conf import settings

    assert "credentials" in settings.GRADELLM["GUARDRAILS"], (
        "a guardrail that must be switched on to stop keys leaving the system "
        "is off for everyone who never read about it"
    )
