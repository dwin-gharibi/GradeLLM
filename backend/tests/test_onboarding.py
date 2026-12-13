from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from rest_framework.test import APIClient

from gradellm.tenancy.models import AuditLog, Membership, Role, Tenant

pytestmark = pytest.mark.django_db

STRONG = "correct-horse-battery-staple-42"


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture(autouse=True)
def no_throttling(monkeypatch):
    from django.core.cache import cache
    from rest_framework.throttling import SimpleRateThrottle

    for scope in ("signup", "password_reset"):
        monkeypatch.setitem(SimpleRateThrottle.THROTTLE_RATES, scope, "10000/hour")
    cache.clear()


def _sign_up(api, email="head@university.edu", organisation="Example University", **extra):
    return api.post(
        "/api/auth/signup/",
        {"email": email, "password": STRONG, "organisation": organisation, **extra},
        format="json",
    )


def test_signing_up_creates_an_account_a_tenant_and_the_ownership_between_them(api):
    response = _sign_up(api)

    assert response.status_code == 201, response.content
    tenant = Tenant.objects.get(name="Example University")
    membership = Membership.objects.get(tenant=tenant)
    assert membership.role == Role.OWNER
    assert membership.user.email == "head@university.edu"


def test_the_response_signs_you_in(api):
    body = _sign_up(api).json()

    assert body["tokens"]["access"]
    assert body["tokens"]["refresh"]
    assert body["tenant"]["slug"] == "example-university"


def test_the_slug_is_derived_from_the_name_when_none_is_given(api):
    _sign_up(api, organisation="Sharif University of Technology")

    assert Tenant.objects.filter(slug="sharif-university-of-technology").exists()


def test_a_second_organisation_of_the_same_name_gets_its_own_slug(api):
    _sign_up(api, email="one@a.edu", organisation="Example University")
    _sign_up(api, email="two@b.edu", organisation="Example University")

    assert set(Tenant.objects.values_list("slug", flat=True)) == {
        "example-university",
        "example-university-2",
    }


def test_a_chosen_slug_is_used(api):
    _sign_up(api, slug="cs-dept")

    assert Tenant.objects.filter(slug="cs-dept").exists()


@pytest.mark.parametrize("slug", ["Not Valid", "trailing-", "double--hyphen", "UPPER"])
def test_a_malformed_slug_is_refused(api, slug):
    assert _sign_up(api, slug=slug).status_code == 400


@pytest.mark.parametrize("slug", ["admin", "api", "signin"])
def test_a_reserved_slug_is_refused(api, slug):
    response = _sign_up(api, slug=slug)

    assert response.status_code == 400
    assert "reserved" in response.content.decode()


def test_a_weak_password_is_refused_by_the_deployment_s_own_validators(api):
    response = api.post(
        "/api/auth/signup/",
        {"email": "weak@a.edu", "password": "password1234", "organisation": "A"},
        format="json",
    )

    assert response.status_code == 400
    assert not get_user_model().objects.filter(email="weak@a.edu").exists()


def test_a_short_password_is_refused_before_the_validators_run(api):
    assert (
        api.post(
            "/api/auth/signup/",
            {"email": "short@a.edu", "password": "abc", "organisation": "A"},
            format="json",
        ).status_code
        == 400
    )


def test_an_existing_address_cannot_sign_up_again(api):
    _sign_up(api)

    response = _sign_up(api, organisation="Second Attempt")

    assert response.status_code == 400
    assert "already exists" in response.content.decode()
    assert not Tenant.objects.filter(name="Second Attempt").exists()


def test_signing_up_cannot_attach_you_to_an_existing_tenant(api, tenant):
    response = _sign_up(api, slug=tenant.slug, organisation="Impostor")

    assert response.status_code == 201
    created = Tenant.objects.get(name="Impostor")
    assert created.slug != tenant.slug
    assert not Membership.objects.filter(tenant=tenant, user__email="head@university.edu")


def test_creating_a_tenant_is_audited(api):
    _sign_up(api)

    entry = AuditLog.objects.get(action="tenant.created")
    assert entry.payload["organisation"] == "Example University"


def test_sign_up_is_rate_limited(api, monkeypatch):
    from django.core.cache import cache
    from rest_framework.throttling import SimpleRateThrottle

    monkeypatch.setitem(SimpleRateThrottle.THROTTLE_RATES, "signup", "2/hour")
    cache.clear()

    codes = [
        _sign_up(api, email=f"n{index}@a.edu", organisation=f"Org {index}").status_code
        for index in range(4)
    ]

    assert codes[:2] == [201, 201]
    assert codes[2:] == [429, 429], f"the limit did not bite: {codes}"


def test_the_reset_endpoint_is_rate_limited_too(api, monkeypatch, person):
    from django.core.cache import cache
    from rest_framework.throttling import SimpleRateThrottle

    monkeypatch.setitem(SimpleRateThrottle.THROTTLE_RATES, "password_reset", "2/hour")
    cache.clear()

    codes = [_request_reset(api, person.email).status_code for _ in range(4)]

    assert 429 in codes


@pytest.fixture
def person(api):
    _sign_up(api, email="marker@university.edu")
    return get_user_model().objects.get(email="marker@university.edu")


def _request_reset(api, email):
    return api.post("/api/auth/password/reset/", {"email": email}, format="json")


def test_a_reset_request_sends_a_link(api, person):
    mail.outbox.clear()

    assert _request_reset(api, person.email).status_code == 200
    assert len(mail.outbox) == 1
    assert "uid=" in mail.outbox[0].body and "token=" in mail.outbox[0].body


def test_an_unknown_address_gets_the_same_answer_and_no_mail(api, person):
    mail.outbox.clear()
    known = _request_reset(api, person.email)
    unknown = _request_reset(api, "nobody@nowhere.test")

    assert known.status_code == unknown.status_code == 200
    assert known.json() == unknown.json()
    assert len(mail.outbox) == 1, "only the real address was written to"


def test_an_invited_account_with_no_password_yet_is_indistinguishable(api, tenant):
    user = get_user_model().objects.create_user(username="invited", email="invited@a.edu")
    user.set_unusable_password()
    user.save()
    mail.outbox.clear()

    response = _request_reset(api, "invited@a.edu")

    assert response.status_code == 200
    assert not mail.outbox


def _tokens_from_mail() -> tuple[str, str]:
    body = mail.outbox[-1].body
    uid = body.split("uid=")[1].split("&")[0]
    token = body.split("token=")[1].split()[0].strip()
    return uid, token


def test_a_reset_link_sets_a_new_password(api, person):
    mail.outbox.clear()
    _request_reset(api, person.email)
    uid, token = _tokens_from_mail()

    response = api.post(
        "/api/auth/password/reset/confirm/",
        {"uid": uid, "token": token, "password": "a-completely-different-46"},
        format="json",
    )

    assert response.status_code == 200, response.content
    person.refresh_from_db()
    assert person.check_password("a-completely-different-46")


def test_the_link_signs_you_in_so_nobody_has_to_type_it_twice(api, person):
    mail.outbox.clear()
    _request_reset(api, person.email)
    uid, token = _tokens_from_mail()

    body = api.post(
        "/api/auth/password/reset/confirm/",
        {"uid": uid, "token": token, "password": "a-completely-different-46"},
        format="json",
    ).json()

    assert body["tokens"]["access"]


def test_a_link_cannot_be_used_twice(api, person):
    mail.outbox.clear()
    _request_reset(api, person.email)
    uid, token = _tokens_from_mail()
    payload = {"uid": uid, "token": token, "password": "a-completely-different-46"}
    api.post("/api/auth/password/reset/confirm/", payload, format="json")

    second = api.post("/api/auth/password/reset/confirm/", payload, format="json")

    assert second.status_code == 400
    assert "already been used" in second.content.decode()


def test_a_forged_token_is_refused(api, person):
    mail.outbox.clear()
    _request_reset(api, person.email)
    uid, _ = _tokens_from_mail()

    response = api.post(
        "/api/auth/password/reset/confirm/",
        {"uid": uid, "token": "made-up-token", "password": STRONG + "x"},
        format="json",
    )

    assert response.status_code == 400
    person.refresh_from_db()
    assert person.check_password(STRONG), "a forged token changed a password"


def test_a_malformed_uid_is_refused_without_a_stack_trace(api):
    response = api.post(
        "/api/auth/password/reset/confirm/",
        {"uid": "!!!not-base64!!!", "token": "x", "password": STRONG + "x"},
        format="json",
    )

    assert response.status_code == 400
    assert "not valid" in response.content.decode()


def test_a_reset_cannot_set_a_weak_password(api, person):
    mail.outbox.clear()
    _request_reset(api, person.email)
    uid, token = _tokens_from_mail()

    response = api.post(
        "/api/auth/password/reset/confirm/",
        {"uid": uid, "token": token, "password": "password1234"},
        format="json",
    )

    assert response.status_code == 400


def test_changing_a_password_requires_the_current_one(api, person):
    api.force_authenticate(user=person)

    response = api.post(
        "/api/auth/password/change/",
        {"current_password": "not-it", "password": "a-completely-different-46"},
        format="json",
    )

    assert response.status_code == 400
    person.refresh_from_db()
    assert person.check_password(STRONG)


def test_a_password_can_be_changed_while_signed_in(api, person):
    api.force_authenticate(user=person)

    response = api.post(
        "/api/auth/password/change/",
        {"current_password": STRONG, "password": "a-completely-different-46"},
        format="json",
    )

    assert response.status_code == 200, response.content
    person.refresh_from_db()
    assert person.check_password("a-completely-different-46")


def test_changing_a_password_is_not_something_a_stranger_can_do(api):
    assert (
        api.post(
            "/api/auth/password/change/",
            {"current_password": "x", "password": "y" * 20},
            format="json",
        ).status_code
        == 401
    )


def test_an_invited_new_user_can_activate_and_sign_in(api):
    result = _sign_up(api).json()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {result['tokens']['access']}")
    email = "new-marker@example.edu"
    member = api.post("/api/v1/members/", {"role": "grader", "email": email}, format="json")
    assert member.status_code == 201
    api.credentials()
    assert _request_reset(api, email).status_code == 200
    uid, token = _tokens_from_mail()
    result = api.post(
        "/api/auth/password/reset/confirm/",
        {
            "uid": uid,
            "token": token,
            "password": STRONG,
        },
        format="json",
    )
    assert result.status_code == 200
    login = api.post("/api/auth/token/", {"username": email, "password": STRONG}, format="json")
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {login.json()['access']}")
    assert api.get("/api/v1/me/").json()["tenants"][0]["role"] == "grader"


def test_joining_another_workspace_preserves_external_account_authentication(api):
    external = get_user_model().objects.create_user(
        username="external", email="sso@example.edu", password=None
    )
    session = _sign_up(api).json()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {session['tokens']['access']}")
    response = api.post(
        "/api/v1/members/", {"role": "viewer", "email": external.email}, format="json"
    )
    assert response.status_code == 201
    api.credentials()
    mail.outbox.clear()
    assert _request_reset(api, external.email).status_code == 200
    assert not mail.outbox


def test_changing_a_password_revokes_previous_jwt_tokens(api, person):
    from rest_framework_simplejwt.tokens import RefreshToken

    refresh = RefreshToken.for_user(person)
    old_access = str(refresh.access_token)
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {old_access}")
    assert api.get("/api/v1/me/").status_code == 200

    new_password = "a-completely-different-46"
    response = api.post(
        "/api/auth/password/change/",
        {"current_password": STRONG, "password": new_password},
        format="json",
    )
    assert response.status_code == 200
    assert api.get("/api/v1/me/").status_code == 401
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {response.json()['tokens']['access']}")
    assert api.get("/api/v1/me/").status_code == 200

    api.credentials()
    assert api.post("/api/auth/token/refresh/", {"refresh": str(refresh)}).status_code == 401
    login = api.post(
        "/api/auth/token/", {"username": person.username, "password": new_password}
    )
    assert login.status_code == 200
    rotated = api.post("/api/auth/token/refresh/", {"refresh": login.json()["refresh"]})
    assert rotated.status_code == 200
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {rotated.json()['access']}")
    assert api.get("/api/v1/me/").status_code == 200
