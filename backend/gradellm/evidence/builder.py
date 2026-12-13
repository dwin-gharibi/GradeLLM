from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from gradellm.core.enums import EvidenceKind, Modality, Severity


@dataclass(slots=True)
class EvidenceDraft:
    key: str
    kind: str
    modality: str
    summary: str = ""
    value: Any = None
    normalized_value: float | None = None
    confidence: float = 1.0
    weight: float = 1.0
    severity: str = Severity.INFO
    criterion_key: str | None = None
    asset_path: str | None = None
    locator: dict = field(default_factory=dict)
    artifacts: dict = field(default_factory=dict)
    duration_ms: int = 0
    cost_usd: Decimal = Decimal("0")
    tokens_used: int = 0
    judge: str = ""
    cache_hit: bool = False
    cites: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.confidence = _clamp(self.confidence)
        if self.normalized_value is not None:
            self.normalized_value = _clamp(self.normalized_value)
        if self.value is None:
            self.value = {}


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, float(value)))


class EvidenceBuilder:
    def __init__(
        self,
        *,
        producer: str,
        producer_version: str = "0.0.0",
        asset_path: str | None = None,
        criterion_key: str | None = None,
    ) -> None:
        self.producer = producer
        self.producer_version = producer_version
        self.default_asset_path = asset_path
        self.default_criterion_key = criterion_key
        self._drafts: list[EvidenceDraft] = []

    def add(self, draft: EvidenceDraft) -> EvidenceDraft:
        if draft.asset_path is None:
            draft.asset_path = self.default_asset_path
        if draft.criterion_key is None:
            draft.criterion_key = self.default_criterion_key
        self._drafts.append(draft)
        return draft

    def metric(
        self,
        key: str,
        value: float,
        *,
        summary: str = "",
        normalized: float | None = None,
        modality: str = Modality.STATIC,
        **kwargs: Any,
    ) -> EvidenceDraft:
        return self.add(
            EvidenceDraft(
                key=key,
                kind=EvidenceKind.METRIC,
                modality=modality,
                summary=summary or f"{key} = {value}",
                value={"value": value},
                normalized_value=normalized,
                **kwargs,
            )
        )

    def observation(
        self,
        key: str,
        value: Any,
        *,
        summary: str = "",
        modality: str = Modality.STATIC,
        **kwargs: Any,
    ) -> EvidenceDraft:
        return self.add(
            EvidenceDraft(
                key=key,
                kind=EvidenceKind.OBSERVATION,
                modality=modality,
                summary=summary,
                value=value if isinstance(value, dict) else {"value": value},
                **kwargs,
            )
        )

    def violation(
        self,
        key: str,
        summary: str,
        *,
        severity: str = Severity.MEDIUM,
        modality: str = Modality.RULE,
        locator: dict | None = None,
        **kwargs: Any,
    ) -> EvidenceDraft:
        return self.add(
            EvidenceDraft(
                key=key,
                kind=EvidenceKind.VIOLATION,
                modality=modality,
                summary=summary,
                severity=severity,
                locator=locator or {},
                normalized_value=0.0,
                **kwargs,
            )
        )

    def satisfaction(
        self,
        key: str,
        summary: str,
        *,
        modality: str = Modality.RULE,
        **kwargs: Any,
    ) -> EvidenceDraft:
        return self.add(
            EvidenceDraft(
                key=key,
                kind=EvidenceKind.SATISFACTION,
                modality=modality,
                summary=summary,
                normalized_value=1.0,
                **kwargs,
            )
        )

    def judgment(
        self,
        key: str,
        *,
        score: float,
        max_score: float,
        reasoning: str,
        confidence: float = 0.7,
        judge: str = "",
        **kwargs: Any,
    ) -> EvidenceDraft:
        normalized = _clamp(score / max_score) if max_score else 0.0
        return self.add(
            EvidenceDraft(
                key=key,
                kind=EvidenceKind.JUDGMENT,
                modality=Modality.JUDGE,
                summary=reasoning[:500],
                value={
                    "score": score,
                    "max_score": max_score,
                    "reasoning": reasoning,
                    "judge": judge,
                },
                judge=judge,
                normalized_value=normalized,
                confidence=confidence,
                **kwargs,
            )
        )

    def artifact(
        self, key: str, *, summary: str, artifacts: dict, **kwargs: Any
    ) -> EvidenceDraft:
        return self.add(
            EvidenceDraft(
                key=key,
                kind=EvidenceKind.ARTIFACT,
                modality=Modality.DERIVED,
                summary=summary,
                artifacts=artifacts,
                **kwargs,
            )
        )

    def error(
        self, key: str, summary: str, *, detail: dict | None = None, **kwargs: Any
    ) -> EvidenceDraft:
        return self.add(
            EvidenceDraft(
                key=key,
                kind=EvidenceKind.ERROR,
                modality=Modality.DERIVED,
                summary=summary,
                value=detail or {},
                severity=Severity.HIGH,
                confidence=1.0,
                weight=0.0,
                **kwargs,
            )
        )

    @property
    def drafts(self) -> list[EvidenceDraft]:
        return list(self._drafts)

    def extend(self, drafts: list[EvidenceDraft]) -> None:
        for draft in drafts:
            self.add(draft)

    def __len__(self) -> int:
        return len(self._drafts)

    def __iter__(self) -> Iterator[EvidenceDraft]:
        return iter(self._drafts)

    def __bool__(self) -> bool:
        return bool(self._drafts)
