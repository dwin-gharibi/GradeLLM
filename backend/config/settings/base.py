from __future__ import annotations

import os
from pathlib import Path

import dj_database_url
from celery.schedules import crontab
from dotenv import load_dotenv

from gradellm import __version__ as gradellm_version

BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def env_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "insecure-dev-key-change-me")
DEBUG = env_bool("DJANGO_DEBUG", False)
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")

GRADELLM_ALLOW_REGISTRATION = env_bool("GRADELLM_ALLOW_REGISTRATION", True)
GRADELLM_ALLOW_PASSWORD_LOGIN = env_bool("GRADELLM_ALLOW_PASSWORD_LOGIN", True)
GRADELLM_ALLOW_PASSWORD_RESET = env_bool("GRADELLM_ALLOW_PASSWORD_RESET", True)
GRADELLM_ALLOW_KEY_LOGIN = env_bool("GRADELLM_ALLOW_KEY_LOGIN", True)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "django_filters",
    "corsheaders",
    "drf_spectacular",
    "django_celery_beat",
    "django_celery_results",
    "gradellm.core",
    "gradellm.tenancy",
    "gradellm.submissions",
    "gradellm.rubrics",
    "gradellm.evidence",
    "gradellm.evaluation",
    "gradellm.rules",
    "gradellm.scoring",
    "gradellm.integrity",
    "gradellm.boards",
    "gradellm.feedback",
    "gradellm.integrations",
    "gradellm.analytics",
    "gradellm.exports",
    "gradellm.configuration",
    "gradellm.notifications",
    "gradellm.spend",
    "gradellm.graders",
    "gradellm.testing",
]

MIDDLEWARE = [
    "gradellm.observability.middleware.ObservabilityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "gradellm.observability.middleware.MetricsListenerMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "gradellm.tenancy.middleware.TenantMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

DATABASES = {
    "default": dj_database_url.parse(
        os.environ.get("DATABASE_URL") or f"sqlite:///{BASE_DIR / 'gradellm.sqlite3'}",
        conn_max_age=600,
        conn_health_checks=True,
    )
}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": os.environ.get("REDIS_URL", "redis://localhost:6379/1"),
        "OPTIONS": {
            "socket_connect_timeout": 1,
            "socket_timeout": 2,
        },
        "KEY_PREFIX": "gradellm",
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = os.environ.get("DJANGO_LANGUAGE_CODE", "en-us")
TIME_ZONE = os.environ.get("DJANGO_TIME_ZONE", "UTC")
USE_I18N = True
USE_TZ = True
LOCALE_PATHS = [BASE_DIR / "locale"]

LANGUAGES = [
    ("en", "English"),
    ("fa", "فارسی"),
    ("ar", "العربية"),
    ("fr", "Français"),
    ("de", "Deutsch"),
    ("es", "Español"),
    ("tr", "Türkçe"),
    ("zh-hans", "简体中文"),
]

RTL_LANGUAGES = {"fa", "ar", "he", "ur", "ps", "sd", "yi"}

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "mediafiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
if os.environ.get("AWS_STORAGE_BUCKET_NAME"):
    STORAGES["default"] = {"BACKEND": "storages.backends.s3.S3Storage"}
    AWS_STORAGE_BUCKET_NAME = os.environ["AWS_STORAGE_BUCKET_NAME"]
    AWS_S3_REGION_NAME = os.environ.get("AWS_S3_REGION_NAME", "us-east-1")
    AWS_S3_ENDPOINT_URL = os.environ.get("AWS_S3_ENDPOINT_URL") or None
    AWS_S3_ADDRESSING_STYLE = os.environ.get("AWS_S3_ADDRESSING_STYLE") or None
    AWS_S3_SIGNATURE_VERSION = "s3v4"
    AWS_S3_MAX_MEMORY_SIZE = 4 * 1024 * 1024
    AWS_DEFAULT_ACL = None
    AWS_QUERYSTRING_AUTH = True

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "gradellm.api.auth.ApiKeyAuthentication",
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "DEFAULT_FILTER_BACKENDS": (
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.OrderingFilter",
        "rest_framework.filters.SearchFilter",
    ),
    "DEFAULT_PAGINATION_CLASS": "gradellm.api.pagination.SteerablePagination",
    "PAGE_SIZE": 50,
    "DEFAULT_SCHEMA_CLASS": "gradellm.api.schema.DescribedAutoSchema",
    "DEFAULT_THROTTLE_CLASSES": ("gradellm.tenancy.quotas.TenantRateThrottle",),
    "DEFAULT_THROTTLE_RATES": {
        "submission": os.environ.get("THROTTLE_SUBMISSION", "120/hour"),
        "run": os.environ.get("THROTTLE_RUN", "300/hour"),
        "signup": os.environ.get("THROTTLE_SIGNUP", "10/hour"),
        "login": os.environ.get("THROTTLE_LOGIN", "10/minute"),
        "share": os.environ.get("THROTTLE_SHARE", "120/minute"),
        "regrade": os.environ.get("THROTTLE_REGRADE", "5/hour"),
        "password_reset": os.environ.get("THROTTLE_PASSWORD_RESET", "10/hour"),
        "judge": os.environ.get("THROTTLE_JUDGE", "600/hour"),
        "inspect": os.environ.get("THROTTLE_INSPECT", "1200/hour"),
    },
}

from datetime import timedelta  # noqa: E402

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=30),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "CHECK_REVOKE_TOKEN": True,
    "UPDATE_LAST_LOGIN": True,
}


SPECTACULAR_SETTINGS = {
    "TITLE": "GradeLLM API",
    "DESCRIPTION": "Evidence-based multi-agent evaluation platform.",
    "VERSION": gradellm_version,
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "ENUM_NAME_OVERRIDES": {
        "RegradeStatusEnum": "gradellm.boards.models.RegradeStatus",
        "RegradeResolutionEnum": "gradellm.api.regrade.RESOLUTIONS",
        "RunStatusEnum": "gradellm.evaluation.models.RunStatus.choices",
        "StepStatusEnum": "gradellm.evaluation.models.StepStatus.choices",
        "ExportJobStatusEnum": "gradellm.exports.models.EXPORT_JOB_STATUS_CHOICES",
        "WebhookDeliveryStatusEnum": (
            "gradellm.integrations.webhooks.models.WEBHOOK_DELIVERY_STATUS_CHOICES"
        ),
    },
}

EMAIL_BACKEND = os.environ.get(
    "DJANGO_EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend"
)
EMAIL_HOST = os.environ.get("DJANGO_EMAIL_HOST", "")
EMAIL_PORT = int(os.environ.get("DJANGO_EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.environ.get("DJANGO_EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("DJANGO_EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("DJANGO_EMAIL_USE_TLS", True)
DEFAULT_FROM_EMAIL = os.environ.get("DJANGO_DEFAULT_FROM_EMAIL", "noreply@gradellm.local")

CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS", "http://localhost:3000")
CORS_ALLOW_CREDENTIALS = True

CELERY_BROKER_URL = os.environ.get("CELERY_BROKER_URL", "redis://localhost:6379/0")
CELERY_RESULT_BACKEND = os.environ.get("CELERY_RESULT_BACKEND", "django-db")
CELERY_TASK_SERIALIZER = "json"
CELERY_TASK_ALWAYS_EAGER = False
CELERY_RESULT_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_TIME_LIMIT = int(os.environ.get("CELERY_TASK_TIME_LIMIT", 3600))
CELERY_TASK_SOFT_TIME_LIMIT = int(os.environ.get("CELERY_TASK_SOFT_TIME_LIMIT", 3300))
CELERY_QUEUES_IN_USE = (
    "default",
    "evaluation",
    "runner",
    "grader",
    "agent",
    "integrations",
    "exports",
)

CELERY_TASK_ROUTES = {
    "gradellm.evaluation.tasks.execute_run": {"queue": "evaluation"},
    "gradellm.evaluation.tasks.evaluate_submission": {"queue": "evaluation"},
    "gradellm.integrations.tasks.*": {"queue": "integrations"},
    "gradellm.exports.tasks.*": {"queue": "exports"},
    "gradellm.evaluation.tasks.maybe_release_grade": {"queue": "default"},
    "gradellm.evaluation.tasks.notify_review_needed": {"queue": "default"},
    "gradellm.evaluation.tasks.prune_step_cache": {"queue": "default"},
    "gradellm.notifications.tasks.prune_notifications": {"queue": "default"},
    "gradellm.spend.tasks.reconcile_spend_counters": {"queue": "default"},
    "gradellm.notifications.tasks.push_notification": {"queue": "integrations"},
}
CELERY_TASK_DEFAULT_QUEUE = "default"

CELERY_BEAT_SCHEDULE = {
    "dispatch-pending-runs": {
        "task": "gradellm.evaluation.tasks.dispatch_pending_runs",
        "schedule": crontab(),
    },
    "dispatch-pending-grade-followups": {
        "task": "gradellm.evaluation.tasks.dispatch_pending_followups",
        "schedule": crontab(),
    },
    "prune-notifications": {
        "task": "gradellm.notifications.tasks.prune_notifications",
        "schedule": crontab(hour=3, minute=30),
    },
    "reconcile-spend-counters": {
        "task": "gradellm.spend.tasks.reconcile_spend_counters",
        "schedule": crontab(minute=20),
    },
    "reconcile-lifetime-spend": {
        "task": "gradellm.spend.tasks.reconcile_spend_counters",
        "schedule": crontab(hour=4, minute=10),
        "kwargs": {"include_total": True},
    },
}

GRADELLM = {
    "AGENT_MEDIA_KINDS": os.environ.get("GRADELLM_AGENT_MEDIA_KINDS", ""),
    "AGENT_MODEL": os.environ.get("GRADELLM_AGENT_MODEL", ""),
    "AGENT_CHECKPOINTER": os.environ.get("GRADELLM_AGENT_CHECKPOINTER", "memory"),
    "AGENT_CHECKPOINT_DSN": os.environ.get("GRADELLM_AGENT_CHECKPOINT_DSN", ""),
    "DEFAULT_JUDGES": env_list("GRADELLM_DEFAULT_JUDGES", "claude"),
    "AGENTIC_JUDGES": env_list("GRADELLM_AGENTIC_JUDGES", "claude-agentic"),
    "FREE_JUDGES": env_list(
        "GRADELLM_FREE_JUDGES",
        "or-gemma-free,or-nemotron-super-free,or-flint-free,or-glm-free,or-nemotron-free",
    ),
    "ECONOMY_JUDGES": env_list(
        "GRADELLM_ECONOMY_JUDGES",
        "or-mistral-cheap,or-llama-cheap,or-qwen-cheap,or-gptoss-cheap,or-deepseek-cheap",
    ),
    "RUN_BUDGET_USD": float(os.environ.get("GRADELLM_RUN_BUDGET_USD", "2.0")),
    "STEP_TIMEOUT_S": int(os.environ.get("GRADELLM_STEP_TIMEOUT_S", "180")),
    "ENABLE_STEP_CACHE": env_bool("GRADELLM_ENABLE_STEP_CACHE", True),
    "VISUAL_SANDBOX": env_bool("GRADELLM_VISUAL_SANDBOX", False),
    "SANDBOX_PROVIDER": os.environ.get("GRADELLM_SANDBOX_PROVIDER", "none"),
    "SANDBOX_IMAGE": os.environ.get("GRADELLM_SANDBOX_IMAGE", "gradellm/sandbox:latest"),
    "SANDBOX_WORKDIR_ROOT": os.environ.get("GRADELLM_SANDBOX_WORKDIR_ROOT", ""),
    "SANDBOX_CPU_LIMIT": os.environ.get("GRADELLM_SANDBOX_CPU", "1"),
    "SANDBOX_MEMORY_LIMIT": os.environ.get("GRADELLM_SANDBOX_MEMORY", "1g"),
    "SANDBOX_TIMEOUT_S": int(os.environ.get("GRADELLM_SANDBOX_TIMEOUT_S", "120")),
    "TENANT_DAILY_BUDGET_USD": (
        float(os.environ["GRADELLM_TENANT_DAILY_BUDGET_USD"])
        if os.environ.get("GRADELLM_TENANT_DAILY_BUDGET_USD")
        else None
    ),
    "MAX_ASSET_BYTES": int(os.environ.get("GRADELLM_MAX_ASSET_BYTES", str(256 * 1024 * 1024))),
    "MAX_ASSETS_PER_SUBMISSION": int(os.environ.get("GRADELLM_MAX_ASSETS", "2000")),
    "TRUSTED_PROXIES": env_list("GRADELLM_TRUSTED_PROXIES", ""),
    "METRICS_NETWORKS": env_list("GRADELLM_METRICS_NETWORKS", "127.0.0.0/8,::1"),
    "METRICS_PORT": os.environ.get("GRADELLM_METRICS_PORT", ""),
    "METRICS_TOKEN": os.environ.get("GRADELLM_METRICS_TOKEN", ""),
    "MAX_EXPANDED_BYTES": int(
        os.environ.get("GRADELLM_MAX_EXPANDED_BYTES", str(2 * 1024 * 1024 * 1024))
    ),
    "REGRADE_REQUESTS": env_bool("GRADELLM_ENABLE_REGRADE_REQUESTS", True),
    "AUTO_RELEASE_GRADES": env_bool("GRADELLM_AUTO_RELEASE", False),
    "NOTIFICATION_READ_RETENTION_DAYS": int(
        os.environ.get("GRADELLM_NOTIFICATION_READ_RETENTION_DAYS", "30")
    ),
    "NOTIFICATION_UNREAD_RETENTION_DAYS": int(
        os.environ.get("GRADELLM_NOTIFICATION_UNREAD_RETENTION_DAYS", "180")
    ),
    "SPEND_ALERT_THRESHOLDS": [0.8, 1.0],
    "TENANT_MODEL_RPM": (
        int(os.environ["GRADELLM_TENANT_MODEL_RPM"])
        if os.environ.get("GRADELLM_TENANT_MODEL_RPM")
        else None
    ),
    "TENANT_MODEL_TPM": (
        int(os.environ["GRADELLM_TENANT_MODEL_TPM"])
        if os.environ.get("GRADELLM_TENANT_MODEL_TPM")
        else None
    ),
    "MODEL_GROUP_LIMITS": {},
    "JUDGE_MODEL_GROUPS": {},
    "MODEL_GROUPS": {
        "panel-careful": {
            "strategy": "first-available",
            "deployments": [
                {
                    "name": "opus",
                    "provider": "anthropic",
                    "model": "claude-opus-5",
                    "api_key_env": "ANTHROPIC_API_KEY",
                    "price_per_mtok_in": 5.0,
                    "price_per_mtok_out": 25.0,
                    "context_window": 200_000,
                },
                {
                    "name": "sonnet",
                    "provider": "anthropic",
                    "model": "claude-sonnet-5",
                    "api_key_env": "ANTHROPIC_API_KEY",
                    "price_per_mtok_in": 3.0,
                    "price_per_mtok_out": 15.0,
                    "context_window": 200_000,
                },
            ],
        },
        "panel-fast": {
            "strategy": "first-available",
            "deployments": [
                {
                    "name": "sonnet",
                    "provider": "anthropic",
                    "model": "claude-sonnet-5",
                    "api_key_env": "ANTHROPIC_API_KEY",
                    "price_per_mtok_in": 3.0,
                    "price_per_mtok_out": 15.0,
                    "context_window": 200_000,
                },
                {
                    "name": "haiku",
                    "provider": "anthropic",
                    "model": "claude-haiku-4-5",
                    "api_key_env": "ANTHROPIC_API_KEY",
                    "price_per_mtok_in": 1.0,
                    "price_per_mtok_out": 5.0,
                    "context_window": 200_000,
                },
            ],
        },
        "panel-deep": {
            "strategy": "first-available",
            "deployments": [
                {
                    "name": "fable",
                    "provider": "anthropic",
                    "model": "claude-fable-5",
                    "api_key_env": "ANTHROPIC_API_KEY",
                    "price_per_mtok_in": 10.0,
                    "price_per_mtok_out": 50.0,
                    "context_window": 200_000,
                },
                {
                    "name": "opus",
                    "provider": "anthropic",
                    "model": "claude-opus-5",
                    "api_key_env": "ANTHROPIC_API_KEY",
                    "price_per_mtok_in": 5.0,
                    "price_per_mtok_out": 25.0,
                    "context_window": 200_000,
                },
            ],
        },
    },
    "MODEL_ALIASES": {"claude-latest": "panel-deep/fable"},
    "GATEWAY": {
        "budget_s": float(os.environ.get("GRADELLM_GATEWAY_BUDGET_S", "90")),
        "max_deployments": int(os.environ.get("GRADELLM_GATEWAY_MAX_DEPLOYMENTS", "3")),
        "attempts_per_deployment": int(os.environ.get("GRADELLM_GATEWAY_ATTEMPTS", "2")),
        "cooldown_failures": int(os.environ.get("GRADELLM_GATEWAY_COOLDOWN_FAILURES", "3")),
        "cooldown_s": float(os.environ.get("GRADELLM_GATEWAY_COOLDOWN_S", "60")),
    },
    "JSON_LOGS": env_bool("GRADELLM_JSON_LOGS", not DEBUG),
    "LOG_LEVEL": os.environ.get("GRADELLM_LOG_LEVEL", "INFO"),
    "ENABLE_MODEL_CACHE": env_bool("GRADELLM_ENABLE_MODEL_CACHE", True),
    "MODEL_CACHE_TTL_S": int(os.environ.get("GRADELLM_MODEL_CACHE_TTL_S", str(7 * 24 * 3600))),
    "MODEL_CACHE_MAX_ENTRY_BYTES": int(
        os.environ.get("GRADELLM_MODEL_CACHE_MAX_ENTRY_BYTES", str(128 * 1024))
    ),
    "GUARDRAILS": env_list(
        "GRADELLM_GUARDRAILS", "credentials,pii,prompt_injection,refusal,schema_conformance"
    ),
    "GUARDRAIL_ACTIONS": {
        "pii": os.environ.get("GRADELLM_PII_ACTION", "redact"),
        "prompt_injection": os.environ.get("GRADELLM_PROMPT_INJECTION_ACTION", "redact"),
    },
    "PROMPT_INJECTION_THRESHOLD": float(
        os.environ.get("GRADELLM_PROMPT_INJECTION_THRESHOLD", "1.0")
    ),
    "MODEL_CALL_CALLBACKS": env_list("GRADELLM_MODEL_CALL_CALLBACKS", "structlog,prometheus"),
    "CALLBACK_WEBHOOK_URL": os.environ.get("GRADELLM_CALLBACK_WEBHOOK_URL", ""),
    "CALLBACK_WEBHOOK_TIMEOUT_S": float(
        os.environ.get("GRADELLM_CALLBACK_WEBHOOK_TIMEOUT_S", "3.0")
    ),
    "CALLBACK_INCLUDE_PROMPTS": env_bool("GRADELLM_CALLBACK_INCLUDE_PROMPTS", False),
    "CONSOLE_URL": os.environ.get("GRADELLM_CONSOLE_URL", "http://localhost:3000"),
    "EGRESS": {
        "ALLOW_HOSTS": env_list("GRADELLM_EGRESS_ALLOW_HOSTS", ""),
        "ALLOW_HTTP": env_bool("GRADELLM_EGRESS_ALLOW_HTTP", False),
        "ALLOW_PRIVATE": env_bool("GRADELLM_EGRESS_ALLOW_PRIVATE", False),
    },
}

LOGGING_CONFIG = None
LOGGING: dict = {}
