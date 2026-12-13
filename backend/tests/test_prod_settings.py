from __future__ import annotations

import importlib
import sys

import pytest
from django.core.exceptions import ImproperlyConfigured

MODULE = "config.settings.prod"

GOOD_SECRET = "x" * 64
GOOD_HOSTS = "gradellm.example.edu"

WORKING = {
    "DJANGO_SECRET_KEY": GOOD_SECRET,
    "DJANGO_ALLOWED_HOSTS": GOOD_HOSTS,
    "DATABASE_URL": "postgres://gradellm@db:5432/gradellm",
    "CELERY_BROKER_URL": "redis://redis:6379/0",
    "REDIS_URL": "redis://redis:6379/1",
    "CORS_ALLOWED_ORIGINS": "https://gradellm.example.edu",
    "AWS_STORAGE_BUCKET_NAME": "gradellm-submissions",
}


def load(monkeypatch, **environment):
    environment = {**WORKING, **environment}
    for key, value in environment.items():
        if value is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, value)
    sys.modules.pop(MODULE, None)
    return importlib.import_module(MODULE)


@pytest.fixture(autouse=True)
def _restore():
    yield
    sys.modules.pop(MODULE, None)


def test_it_refuses_to_start_without_a_secret(monkeypatch):
    with pytest.raises(ImproperlyConfigured, match="DJANGO_SECRET_KEY"):
        load(monkeypatch, DJANGO_SECRET_KEY=None, DJANGO_ALLOWED_HOSTS=GOOD_HOSTS)


def test_it_refuses_the_development_fallback_key(monkeypatch):
    with pytest.raises(ImproperlyConfigured, match="DJANGO_SECRET_KEY"):
        load(
            monkeypatch,
            DJANGO_SECRET_KEY="insecure-dev-key-change-me",
            DJANGO_ALLOWED_HOSTS=GOOD_HOSTS,
        )


def test_it_refuses_a_short_secret(monkeypatch):
    with pytest.raises(ImproperlyConfigured, match="characters"):
        load(monkeypatch, DJANGO_SECRET_KEY="short", DJANGO_ALLOWED_HOSTS=GOOD_HOSTS)


def test_it_refuses_a_wildcard_host(monkeypatch):
    with pytest.raises(ImproperlyConfigured, match="ALLOWED_HOSTS"):
        load(monkeypatch, DJANGO_SECRET_KEY=GOOD_SECRET, DJANGO_ALLOWED_HOSTS="*")


def test_it_refuses_no_hosts_at_all(monkeypatch):
    with pytest.raises(ImproperlyConfigured, match="ALLOWED_HOSTS"):
        load(monkeypatch, DJANGO_SECRET_KEY=GOOD_SECRET, DJANGO_ALLOWED_HOSTS="")


def test_a_correct_configuration_loads_and_is_hardened(monkeypatch):
    prod = load(
        monkeypatch,
        DJANGO_SECRET_KEY=GOOD_SECRET,
        DJANGO_ALLOWED_HOSTS=f"{GOOD_HOSTS},api.example.edu",
    )

    assert prod.DEBUG is False
    assert prod.ALLOWED_HOSTS == [GOOD_HOSTS, "api.example.edu"]
    assert prod.SESSION_COOKIE_SECURE is True
    assert prod.CSRF_COOKIE_SECURE is True
    assert prod.SESSION_COOKIE_HTTPONLY is True
    assert prod.SECURE_CONTENT_TYPE_NOSNIFF is True
    assert prod.X_FRAME_OPTIONS == "DENY"
    assert prod.SECURE_HSTS_SECONDS >= 31536000
    assert prod.SECURE_HSTS_INCLUDE_SUBDOMAINS is True
    assert prod.SECURE_PROXY_SSL_HEADER == ("HTTP_X_FORWARDED_PROTO", "https")
    assert prod.DATABASES["default"]["CONN_MAX_AGE"] > 0
    assert prod.DATABASES["default"]["CONN_HEALTH_CHECKS"] is True
    assert prod.ADMIN_ENABLED is False
    assert prod.REST_FRAMEWORK["DEFAULT_RENDERER_CLASSES"] == (
        "rest_framework.renderers.JSONRenderer",
    )


def test_the_browsable_api_is_not_served_in_production(monkeypatch):
    renderers = load(monkeypatch).REST_FRAMEWORK["DEFAULT_RENDERER_CLASSES"]

    assert not any("Browsable" in renderer for renderer in renderers), (
        "the browsable API renders a form UI over every endpoint, needs static "
        "files nothing collects, and costs a full HTML render on any request "
        "that happens to say Accept: text/html"
    )


def test_production_keeps_the_rest_of_the_rest_framework_configuration(monkeypatch):
    prod = load(monkeypatch)

    assert prod.REST_FRAMEWORK["DEFAULT_PAGINATION_CLASS"].endswith("SteerablePagination")
    assert "judge" in prod.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]


def test_it_refuses_to_start_with_no_broker(monkeypatch):
    with pytest.raises(ImproperlyConfigured, match="CELERY_BROKER_URL"):
        load(monkeypatch, CELERY_BROKER_URL=None)


def test_it_refuses_to_start_with_no_database(monkeypatch):
    with pytest.raises(ImproperlyConfigured, match="DATABASE_URL"):
        load(monkeypatch, DATABASE_URL=None)


def test_it_refuses_to_start_with_no_shared_cache(monkeypatch):
    with pytest.raises(ImproperlyConfigured, match="REDIS_URL"):
        load(monkeypatch, REDIS_URL=None)


def test_it_refuses_to_write_submissions_to_the_container(monkeypatch):
    with pytest.raises(ImproperlyConfigured, match="object storage"):
        load(monkeypatch, AWS_STORAGE_BUCKET_NAME=None)


def test_local_storage_can_be_accepted_deliberately(monkeypatch):
    prod = load(
        monkeypatch,
        AWS_STORAGE_BUCKET_NAME=None,
        GRADELLM_ALLOW_LOCAL_STORAGE="1",
    )
    assert prod.ALLOW_LOCAL_STORAGE is True


def test_it_refuses_to_keep_trusting_localhost(monkeypatch):
    with pytest.raises(ImproperlyConfigured, match="CORS_ALLOWED_ORIGINS"):
        load(monkeypatch, CORS_ALLOWED_ORIGINS=None)


def test_the_admin_is_off_unless_it_is_asked_for(monkeypatch):
    assert load(monkeypatch).ADMIN_ENABLED is False
    assert load(monkeypatch, DJANGO_ADMIN_ENABLED="1").ADMIN_ENABLED is True


def test_the_admin_is_not_routed_when_it_is_off():
    from django.urls import NoReverseMatch, reverse

    from config import urls

    routed = any(getattr(pattern, "app_name", "") == "admin" for pattern in urls.urlpatterns)
    if not routed:
        with pytest.raises(NoReverseMatch):
            reverse("admin:index")


def test_the_probes_are_answered_rather_than_redirected(monkeypatch):
    import re

    from django.urls import reverse

    module = load(monkeypatch)
    assert module.SECURE_SSL_REDIRECT is True

    exempt = [re.compile(pattern) for pattern in module.SECURE_REDIRECT_EXEMPT]
    probes = [reverse(name).lstrip("/") for name in ("health", "liveness", "readiness")]

    for probe in probes:
        assert any(rule.search(probe) for rule in exempt), (
            f"{probe} is answered with a redirect to https, which the kubelet "
            "and the container healthcheck both read as success - so a pod "
            "with a dead database keeps taking traffic"
        )


def test_nothing_but_the_probes_is_exempt_from_https(monkeypatch):
    module = load(monkeypatch, GRADELLM_METRICS_PORT=None)
    for pattern in module.SECURE_REDIRECT_EXEMPT:
        assert pattern.startswith(
            "^api/v1/health"
        ), f"{pattern} lets traffic that is not a probe stay on plain HTTP"


def test_private_metrics_listener_can_serve_plain_http(monkeypatch):
    module = load(monkeypatch, GRADELLM_METRICS_PORT="9100")
    assert r"^api/v1/metrics$" in module.SECURE_REDIRECT_EXEMPT


def test_the_dev_settings_load_in_an_image_that_has_no_developer_tools(monkeypatch):
    import importlib.util

    real = importlib.util.find_spec

    def missing(name, *arguments, **keywords):
        return None if name == "django_extensions" else real(name, *arguments, **keywords)

    monkeypatch.setattr(importlib.util, "find_spec", missing)
    sys.modules.pop("config.settings.dev", None)
    module = importlib.import_module("config.settings.dev")
    sys.modules.pop("config.settings.dev", None)

    assert "django_extensions" not in module.INSTALLED_APPS, (
        "the backend image installs requirements/base.txt only, so a settings "
        "module that hard-requires a developer tool cannot start in it"
    )


def test_the_dev_settings_send_work_to_the_workers_when_there_is_a_broker(monkeypatch):
    monkeypatch.setenv("CELERY_BROKER_URL", "redis://redis:6379/0")
    monkeypatch.delenv("DJANGO_CELERY_EAGER", raising=False)
    sys.modules.pop("config.settings.dev", None)
    module = importlib.import_module("config.settings.dev")
    sys.modules.pop("config.settings.dev", None)

    assert module.CELERY_TASK_ALWAYS_EAGER is False, (
        "eager mode runs every task inside the request that queued it, so a "
        "stack with a broker and four worker containers would leave them idle "
        "and grade everything in the web process"
    )


def test_the_dev_settings_still_run_tasks_when_there_is_no_broker(monkeypatch):
    monkeypatch.delenv("CELERY_BROKER_URL", raising=False)
    monkeypatch.delenv("DJANGO_CELERY_EAGER", raising=False)
    sys.modules.pop("config.settings.dev", None)
    module = importlib.import_module("config.settings.dev")
    sys.modules.pop("config.settings.dev", None)

    assert module.CELERY_TASK_ALWAYS_EAGER is True


def test_dev_requests_release_their_database_connections():
    sys.modules.pop("config.settings.dev", None)
    module = importlib.import_module("config.settings.dev")
    sys.modules.pop("config.settings.dev", None)
    assert module.DATABASES["default"]["CONN_MAX_AGE"] == 0
