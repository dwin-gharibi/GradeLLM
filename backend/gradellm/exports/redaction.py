from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass

from django.conf import settings

TOKEN_LENGTH = 8

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


@dataclass(slots=True)
class RedactionPolicy:
    anonymise: bool = False
    key: bytes = b""
    scrub_free_text: bool = True

    @classmethod
    def identifying(cls) -> RedactionPolicy:
        return cls(anonymise=False)

    @classmethod
    def anonymous(cls, tenant=None, *, scrub_free_text: bool = True) -> RedactionPolicy:
        return cls(anonymise=True, key=derive_key(tenant), scrub_free_text=scrub_free_text)

    def pseudonym(self, subject_id: object, *, prefix: str = "L") -> str:
        digest = hmac.new(
            self.key or derive_key(None), str(subject_id).encode("utf-8"), hashlib.sha256
        ).hexdigest()
        return f"{prefix}-{digest[:TOKEN_LENGTH]}"


def derive_key(tenant) -> bytes:
    tenant_id = str(getattr(tenant, "id", "") or "")
    return hashlib.sha256(
        f"gradellm.exports:{settings.SECRET_KEY}:{tenant_id}".encode()
    ).digest()


def scrub(text: str, identifiers: list[str], replacement: str) -> str:
    if not text:
        return text

    for identifier in sorted(
        {i for i in identifiers if i and len(i) > 2}, key=len, reverse=True
    ):
        text = re.sub(re.escape(identifier), replacement, text, flags=re.IGNORECASE)
    return _EMAIL.sub(replacement, text)


def identity_for(learner, policy: RedactionPolicy) -> dict:
    if learner is None:
        return {
            "id": "",
            "display_name": "",
            "email": "",
            "external_ids": {},
            "pseudonym": "",
            "anonymised": policy.anonymise,
        }

    if not policy.anonymise:
        return {
            "id": str(learner.id),
            "display_name": learner.display_name,
            "email": learner.email,
            "external_ids": dict(learner.external_ids or {}),
            "pseudonym": "",
            "anonymised": False,
        }

    token = policy.pseudonym(learner.id)
    return {
        "id": token,
        "display_name": token,
        "email": "",
        "external_ids": {},
        "pseudonym": token,
        "anonymised": True,
    }


def identifiers_of(learner) -> list[str]:
    if learner is None:
        return []
    values = [learner.display_name, learner.email, str(learner.id)]
    values.extend(str(value) for value in (learner.external_ids or {}).values())
    values.extend(part for part in (learner.display_name or "").split() if len(part) > 2)
    return values
