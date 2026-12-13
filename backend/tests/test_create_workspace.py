from __future__ import annotations

from getpass import GetPassWarning
from io import StringIO
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError

from gradellm.tenancy.management.commands import create_workspace
from gradellm.tenancy.models import AuditLog, Membership, Role, Tenant

pytestmark = pytest.mark.django_db

PASSWORD = "practice-lantern-287!river"
LONG_EMAIL = "x" * 60 + "@" + "y" * 50 + "." + "z" * 34 + ".edu"


def _create(*, name="Lab", slug="lab", email="owner@example.edu"):
    output = StringIO()
    call_command(
        "create_workspace",
        "--name",
        name,
        "--slug",
        slug,
        "--email",
        email,
        stdout=output,
        stderr=output,
    )
    return output.getvalue()


def _assert_empty():
    assert not Tenant.objects.exists()
    assert not get_user_model().objects.exists()
    assert not Membership.objects.exists()
    assert not AuditLog.objects.exists()


@pytest.mark.parametrize("email", ["Owner@Example.EDU", LONG_EMAIL])
def test_bootstrap_when_registration_is_closed(settings, email):
    settings.GRADELLM_ALLOW_REGISTRATION = False
    with patch.object(create_workspace, "getpass", return_value=PASSWORD) as prompt:
        output = _create(email=email)
    assert prompt.call_count == 2
    assert PASSWORD not in output and email.lower() not in output.lower()
    workspace = Tenant.objects.get(slug="lab", name="Lab")
    owner = get_user_model().objects.get(username=email.lower(), email=email.lower())
    assert owner.check_password(PASSWORD)
    assert owner.is_active and not owner.is_staff and not owner.is_superuser
    assert Membership.objects.get(tenant=workspace, user=owner).role == Role.OWNER
    log = AuditLog.objects.get(tenant=workspace, action="tenant.created")
    assert log.actor == owner
    assert log.target_id == str(workspace.pk)
    assert log.payload == {"slug": "lab", "organisation": "Lab", "source": "create_workspace"}


@pytest.mark.parametrize(
    "options",
    [
        {"name": " "},
        {"name": "x" * 201},
        {"slug": ""},
        {"slug": "admin"},
        {"slug": "LAB"},
        {"slug": "lab--one"},
        {"slug": "a" * 65},
        {"email": "invalid"},
        {"email": "a" + LONG_EMAIL},
    ],
)
def test_invalid_details_fail_before_the_password_prompt(options):
    with patch.object(create_workspace, "getpass") as prompt, pytest.raises(CommandError):
        _create(**options)
    prompt.assert_not_called()
    _assert_empty()


@pytest.mark.parametrize("field", ["username", "email"])
def test_existing_identity_is_never_reused_or_modified(field):
    identity = {"username": "another", "email": "another@example.edu"}
    identity[field] = "Owner@Example.EDU"
    account = get_user_model().objects.create_user(**identity)
    with patch.object(create_workspace, "getpass") as prompt, pytest.raises(CommandError):
        _create()
    prompt.assert_not_called()
    account.refresh_from_db()
    assert not account.has_usable_password()
    assert not Membership.objects.exists()
    assert not Tenant.objects.exists()


def test_existing_workspace_is_never_overwritten_or_suffixed(tenant):
    with patch.object(create_workspace, "getpass") as prompt, pytest.raises(CommandError):
        _create(slug=tenant.slug)
    prompt.assert_not_called()
    assert Tenant.objects.get().name == tenant.name
    assert not get_user_model().objects.exists()
    assert not Membership.objects.exists()


@pytest.mark.parametrize(
    "replies",
    [
        (PASSWORD, "something-different"),
        ("too-short", "too-short"),
        ("123456789012345", "123456789012345"),
        (PASSWORD, EOFError()),
        (GetPassWarning(),),
    ],
)
def test_password_errors_are_private_and_create_nothing(replies):
    with (
        patch.object(create_workspace, "getpass", side_effect=replies),
        pytest.raises(CommandError) as error,
    ):
        _create()
    for reply in replies:
        if isinstance(reply, str):
            assert reply not in str(error.value)
    _assert_empty()


def test_failed_audit_rolls_back_owner_and_membership():
    with (
        patch.object(create_workspace, "getpass", return_value=PASSWORD),
        patch.object(
            create_workspace, "record_audit", side_effect=RuntimeError("audit failed")
        ),
        pytest.raises(RuntimeError, match="audit failed"),
    ):
        _create()
    _assert_empty()
