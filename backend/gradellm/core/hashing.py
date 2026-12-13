from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from typing import Any, BinaryIO

_CHUNK = 1024 * 1024


def _default(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return f"decimal:{obj.normalize():f}"
    if isinstance(obj, set | frozenset):
        return {"__set__": sorted(map(repr, obj))}
    if isinstance(obj, bytes):
        return {"__bytes__": hashlib.sha256(obj).hexdigest()}
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    if hasattr(obj, "__dict__"):
        return {"__obj__": type(obj).__name__, "fields": vars(obj)}
    return repr(obj)


def canonical_json(payload: Any) -> str:
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=_default,
    )


def stable_hash(payload: Any, *, prefix: str = "") -> str:
    digest = hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()
    return f"{prefix}{digest}" if prefix else digest


def hash_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def hash_stream(stream: BinaryIO) -> str:
    digest = hashlib.sha256()
    for chunk in iter(lambda: stream.read(_CHUNK), b""):
        digest.update(chunk)
    return digest.hexdigest()


def short_hash(payload: Any, length: int = 12) -> str:
    return stable_hash(payload)[:length]
