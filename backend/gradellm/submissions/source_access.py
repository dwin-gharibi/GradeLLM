from __future__ import annotations

import re

from gradellm.configuration.resolution import resolve_config
from gradellm.core.enums import AssetKind

SOURCE_PERMISSIONS = ("submission.read", "run.override")
_TEXT_KINDS = {
    AssetKind.SOURCE_CODE,
    AssetKind.MARKDOWN,
    AssetKind.NOTEBOOK,
    AssetKind.CONFIG,
    AssetKind.DATASET,
}
_CONTROLS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


def anonymous_grading(tenant, assignment) -> bool:
    return resolve_config(tenant, assignment).privacy.anonymise_learner_names


def credential_path(path: str) -> bool:
    name = path.rsplit("/", 1)[-1].lower()
    return (
        name.startswith(".env")
        or name.endswith((".pem", ".key", ".pfx", ".p12"))
        or name in {".netrc", ".npmrc", "id_rsa", "id_ed25519"}
    )


def supports_text_preview(asset) -> bool:
    return asset.kind in _TEXT_KINDS or (
        asset.kind == AssetKind.DOCUMENT
        and asset.mime_type in {"text/plain", "application/x-tex"}
    )


def contains_controls(text: str) -> bool:
    return _CONTROLS.search(text) is not None
