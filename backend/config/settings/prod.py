import os

from django.core.exceptions import ImproperlyConfigured

from config.settings.base import *  # noqa: F403
from config.settings.base import DATABASES, REST_FRAMEWORK, env_bool, env_list

DEBUG = False

EMAIL_BACKEND = os.environ.get(
    "DJANGO_EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend"
)

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY or SECRET_KEY.startswith("insecure-"):
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY must be set to a long random value in production. "
        "Generate one with: python -c 'import secrets; print(secrets.token_urlsafe(64))'"
    )
if len(SECRET_KEY) < 50:
    raise ImproperlyConfigured(
        f"DJANGO_SECRET_KEY is {len(SECRET_KEY)} characters; use at least 50."
    )

ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(",")
    if host.strip()
]
if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured(
        "DJANGO_ALLOWED_HOSTS must list the hostnames this deployment serves, "
        "and must not be '*'."
    )

if not os.environ.get("DATABASE_URL"):
    raise ImproperlyConfigured(
        "DATABASE_URL must be set in production. Without it Django falls back to "
        "a SQLite file inside the container, which every replica has its own "
        "copy of and which is lost when the pod restarts."
    )

DATABASES["default"]["CONN_MAX_AGE"] = int(os.environ.get("DJANGO_CONN_MAX_AGE", 60))
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True

CELERY_BROKER_URL = os.environ.get("CELERY_BROKER_URL", "")
if not CELERY_BROKER_URL:
    raise ImproperlyConfigured(
        "CELERY_BROKER_URL must be set in production. The default points at "
        "localhost, so every worker would start, connect to nothing, and no "
        "submission would ever be graded - while the API kept accepting them."
    )

if not os.environ.get("REDIS_URL"):
    raise ImproperlyConfigured(
        "REDIS_URL must be set in production. The cache is the rate-limit and "
        "quota store, and a per-process fallback would multiply every limit by "
        "the number of workers times the number of pods."
    )

ALLOW_LOCAL_STORAGE = env_bool("GRADELLM_ALLOW_LOCAL_STORAGE", False)
if not os.environ.get("AWS_STORAGE_BUCKET_NAME") and not ALLOW_LOCAL_STORAGE:
    raise ImproperlyConfigured(
        "No object storage is configured, so submissions would be written to "
        "the container's own filesystem: unreadable by the worker that grades "
        "them, and lost when the pod restarts. Set AWS_STORAGE_BUCKET_NAME (any "
        "S3-compatible endpoint works, via AWS_S3_ENDPOINT_URL). On a "
        "single-host install with a persistent volume, set "
        "GRADELLM_ALLOW_LOCAL_STORAGE=1 to accept the consequences."
    )

CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS", "")
if not CORS_ALLOWED_ORIGINS:
    raise ImproperlyConfigured(
        "CORS_ALLOWED_ORIGINS must name the origins the console is served from. "
        "The development default is http://localhost:3000, which is both wrong "
        "and trusted."
    )

ADMIN_ENABLED = env_bool("DJANGO_ADMIN_ENABLED", False)

REST_FRAMEWORK = {
    **REST_FRAMEWORK,
    "DEFAULT_RENDERER_CLASSES": ("rest_framework.renderers.JSONRenderer",),
}

DATA_UPLOAD_MAX_MEMORY_SIZE = int(os.environ.get("DJANGO_MAX_MEMORY_UPLOAD", 5 * 1024 * 1024))
DATA_UPLOAD_MAX_NUMBER_FIELDS = 2_000
SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
SECURE_REDIRECT_EXEMPT = [
    r"^api/v1/health/?$",
    r"^api/v1/health/live/?$",
    r"^api/v1/health/ready/?$",
]
if os.environ.get("GRADELLM_METRICS_PORT"):
    SECURE_REDIRECT_EXEMPT.append(r"^api/v1/metrics$")
SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDS", 31536000))
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]

if GRADELLM.get("SANDBOX_PROVIDER") == "local" and not env_bool(  # noqa: F405
    "GRADELLM_ALLOW_UNSAFE_LOCAL_SANDBOX", False
):
    raise ImproperlyConfigured(
        "GRADELLM_SANDBOX_PROVIDER=local runs untrusted submission code directly on the "
        "worker host. Use 'docker' (with gVisor/Kata) or 'none' in production, or set "
        "GRADELLM_ALLOW_UNSAFE_LOCAL_SANDBOX=1 to accept the risk."
    )
