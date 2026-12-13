from __future__ import annotations

import io
import re

import chardet
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

from gradellm.core.exceptions import ConfigurationError
from gradellm.core.hashing import hash_bytes

INLINE_TEXT_LIMIT = 256 * 1024

MAX_DECODE_BYTES = 8 * 1024 * 1024


def valid_asset_path(path: str) -> bool:
    return (
        isinstance(path, str)
        and 0 < len(path) <= 1024
        and not re.search(r"[\\\x00-\x1f\x7f]|^[a-zA-Z]:", path)
        and all(part not in {"", ".", ".."} for part in path.split("/"))
    )


def storage_key_for(content_hash: str, *, tenant_slug: str, filename: str) -> str:
    return (
        f"assets/{tenant_slug}/{content_hash[:2]}/{content_hash[2:4]}/{content_hash}/{filename}"
    )


def write_asset_bytes(data: bytes, *, tenant_slug: str, filename: str) -> tuple[str, str]:
    if (
        not re.fullmatch(r"[-a-zA-Z0-9_]{1,64}", tenant_slug)
        or not valid_asset_path(filename)
        or "/" in filename
    ):
        raise ConfigurationError("Invalid workspace or asset file name.")
    content_hash = hash_bytes(data)
    key = storage_key_for(content_hash, tenant_slug=tenant_slug, filename=filename)
    if len(key.encode()) > 1024:
        raise ConfigurationError("This file name exceeds the storage key limit.")
    try:
        if not default_storage.exists(key):
            saved = default_storage.save(key, ContentFile(data))
            if saved != key and not default_storage.exists(key):
                raise OSError("The storage backend changed the requested object key.")
    except Exception:
        raise ConfigurationError("Submission storage could not save this file.") from None
    return content_hash, key


def read_asset_bytes(asset) -> bytes:
    expected = asset.size_bytes
    digest = asset.content_hash
    if (
        not valid_asset_path(asset.path)
        or not 0 <= expected <= settings.GRADELLM["MAX_ASSET_BYTES"]
    ):
        raise OSError("Invalid asset path or size.")
    if asset.storage_key:
        tenant_slug = getattr(asset, "tenant_slug", "") or getattr(
            getattr(asset, "tenant", None), "slug", ""
        )
        if (
            not re.fullmatch(r"[-a-zA-Z0-9_]{1,64}", tenant_slug)
            or not re.fullmatch(r"[0-9a-f]{64}", digest)
            or asset.storage_key
            != storage_key_for(
                digest, tenant_slug=tenant_slug, filename=asset.path.rsplit("/", 1)[-1]
            )
        ):
            raise OSError("The stored asset does not match this workspace and file.")
        try:
            with default_storage.open(asset.storage_key, "rb") as handle:
                if getattr(handle, "size", expected) != expected:
                    raise OSError("Invalid stored file size.")
                data = handle.read(expected + 1)
        except Exception:
            raise OSError("Submission storage could not deliver the original file.") from None
    else:
        inline = getattr(asset, "text_content", None)
        data = (inline if inline is not None else getattr(asset, "text", "")).encode("utf-8")
    if len(data) != expected or (digest and hash_bytes(data) != digest):
        raise OSError("The file contents do not match the submitted asset.")
    return data


def read_text_asset(asset) -> str:
    return decode_text(read_asset_bytes(asset))


def decode_text(data: bytes) -> str:
    if not data:
        return ""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    guess = chardet.detect(data[:MAX_DECODE_BYTES])
    encoding = guess.get("encoding")
    if encoding and (guess.get("confidence") or 0) >= 0.6:
        try:
            return data.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            pass
    return data.decode("utf-8", errors="replace")


def looks_binary(data: bytes) -> bool:
    return b"\x00" in data[:8192]


def open_asset(asset) -> io.BytesIO:
    return io.BytesIO(read_asset_bytes(asset))
