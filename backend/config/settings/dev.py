import importlib.util
import os

from config.settings.base import *  # noqa: F403
from config.settings.base import DATABASES, INSTALLED_APPS, REST_FRAMEWORK, env_bool

DATABASES = {
    **DATABASES,
    "default": {**DATABASES["default"], "CONN_MAX_AGE": 0},
}

DEBUG = True
ALLOWED_HOSTS = ["*"]
DEVELOPER_TOOLS = [
    app for app in ("django_extensions",) if importlib.util.find_spec(app) is not None
]
INSTALLED_APPS = [*INSTALLED_APPS, *DEVELOPER_TOOLS]
REST_FRAMEWORK = {
    **REST_FRAMEWORK,
    "DEFAULT_RENDERER_CLASSES": (
        "rest_framework.renderers.JSONRenderer",
        "rest_framework.renderers.BrowsableAPIRenderer",
    ),
}
CELERY_TASK_ALWAYS_EAGER = env_bool(
    "DJANGO_CELERY_EAGER", not os.environ.get("CELERY_BROKER_URL")
)
CELERY_TASK_EAGER_PROPAGATES = True
