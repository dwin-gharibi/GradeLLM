from __future__ import annotations

from django.conf import settings
from django.db import connection

APP_NAME = "gradellm.configuration"


def is_installed() -> bool:
    return APP_NAME in getattr(settings, "INSTALLED_APPS", ())


def models() -> list:
    from gradellm.configuration.models import (
        AssignmentConfigOverride,
        ConfigurationVersion,
        FeatureFlag,
        FeatureFlagOverride,
    )

    return [ConfigurationVersion, AssignmentConfigOverride, FeatureFlag, FeatureFlagOverride]


def ensure_schema() -> list[str]:
    if is_installed():
        return []

    existing = set(connection.introspection.table_names())
    created: list[str] = []
    with connection.schema_editor() as editor:
        for model in models():
            table = model._meta.db_table
            if table in existing:
                continue
            editor.create_model(model)
            created.append(table)
    return created
