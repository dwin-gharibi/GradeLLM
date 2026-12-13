from __future__ import annotations

from gradellm.core.enums import AssetKind

CODE = "code"
TEXT = "text"
IMAGE = "image"
OPAQUE = "opaque"

_BY_KIND: dict[str, str] = {
    AssetKind.SOURCE_CODE: CODE,
    AssetKind.NOTEBOOK: CODE,
    AssetKind.CONFIG: CODE,
    AssetKind.MARKDOWN: TEXT,
    AssetKind.DOCUMENT: TEXT,
    AssetKind.PDF: TEXT,
    AssetKind.SLIDES: TEXT,
    AssetKind.SPREADSHEET: TEXT,
    AssetKind.DATASET: TEXT,
    AssetKind.IMAGE: IMAGE,
    AssetKind.FIGMA: IMAGE,
    AssetKind.AUDIO: OPAQUE,
    AssetKind.VIDEO: OPAQUE,
    AssetKind.MODEL_3D: OPAQUE,
    AssetKind.CAD: OPAQUE,
    AssetKind.ARCHIVE: OPAQUE,
    AssetKind.MOBILE_APP: OPAQUE,
}


def family(kind: str) -> str:
    return _BY_KIND.get(kind, OPAQUE)


def is_comparable(kind: str) -> bool:
    return family(kind) in (CODE, TEXT, IMAGE)


__all__ = ["CODE", "IMAGE", "OPAQUE", "TEXT", "family", "is_comparable"]
