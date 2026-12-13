from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


def _dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


@dataclass(slots=True)
class Grade:
    total_points: float
    max_points: float
    percentage: float
    letter: str
    passed: bool
    confidence: float
    interval_low: float
    interval_high: float
    needs_human_review: bool
    review_reasons: list[str] = field(default_factory=list)
    released_at: datetime | None = None
    raw: dict = field(default_factory=dict)

    @classmethod
    def from_api(cls, data: dict) -> Grade:
        return cls(
            total_points=float(data.get("total_points", 0)),
            max_points=float(data.get("max_points", 0)),
            percentage=float(data.get("percentage", 0)),
            letter=data.get("letter", ""),
            passed=bool(data.get("passed", False)),
            confidence=float(data.get("confidence", 0)),
            interval_low=float(data.get("interval_low", 0)),
            interval_high=float(data.get("interval_high", 0)),
            needs_human_review=bool(data.get("needs_human_review", False)),
            review_reasons=list(data.get("review_reasons") or []),
            released_at=_dt(data.get("released_at")),
            raw=data,
        )


@dataclass(slots=True)
class CriterionScore:
    key: str
    title: str
    points: float
    max_points: float
    confidence: float
    disagreement: float
    needs_review: bool
    review_reason: str
    raw: dict = field(default_factory=dict)

    @classmethod
    def from_api(cls, data: dict) -> CriterionScore:
        return cls(
            key=data.get("criterion_key", ""),
            title=data.get("criterion_title", ""),
            points=float(data.get("points", 0)),
            max_points=float(data.get("max_points", 0)),
            confidence=float(data.get("confidence", 0)),
            disagreement=float(data.get("disagreement", 0)),
            needs_review=bool(data.get("needs_review", False)),
            review_reason=data.get("review_reason", ""),
            raw=data,
        )

    @property
    def ratio(self) -> float:
        return self.points / self.max_points if self.max_points else 0.0

    def contribution(self, modality: str) -> float:
        for entry in (self.raw.get("breakdown") or {}).get("modalities", []):
            if entry.get("modality") == modality:
                return float(entry.get("weight", 0))
        return 0.0


@dataclass(slots=True)
class Run:
    id: str
    status: str
    submission: str
    rubric: str
    grade: Grade | None
    criterion_scores: list[CriterionScore] = field(default_factory=list)
    total_cost_usd: float = 0.0
    error: str = ""
    is_summary: bool = False
    raw: dict = field(default_factory=dict)

    @classmethod
    def from_api(cls, data: dict) -> Run:
        grade = data.get("grade")
        return cls(
            id=data["id"],
            status=data.get("status", ""),
            submission=str(data.get("submission", "")),
            rubric=str(data.get("rubric", "")),
            grade=Grade.from_api(grade) if grade else None,
            criterion_scores=[
                CriterionScore.from_api(row) for row in data.get("criterion_scores") or []
            ],
            total_cost_usd=float(data.get("total_cost_usd") or 0),
            error=data.get("error", ""),
            is_summary="criterion_scores" not in data,
            raw=data,
        )

    def require_detail(self) -> None:
        if self.is_summary:
            raise ValueError(
                f"run {self.id} is a list summary and has no criterion "
                "breakdown; call client.run(run_id) for the full object"
            )

    @property
    def is_terminal(self) -> bool:
        return self.status in {"completed", "failed", "cancelled", "needs_review"}

    @property
    def progress(self) -> float:
        return float((self.raw.get("progress") or {}).get("ratio", 0.0))


@dataclass(slots=True)
class Citation:
    id: str
    key: str
    summary: str
    kind: str
    modality: str
    severity: str
    locator: dict = field(default_factory=dict)
    producer: str = ""

    @classmethod
    def from_api(cls, data: dict) -> Citation:
        return cls(
            id=str(data.get("id", "")),
            key=data.get("key", ""),
            summary=data.get("summary", ""),
            kind=data.get("kind", ""),
            modality=data.get("modality", ""),
            severity=data.get("severity", ""),
            locator=data.get("locator") or {},
            producer=data.get("producer", ""),
        )

    DETERMINISTIC_MODALITIES = frozenset({"rule", "static", "execution"})

    @property
    def is_deterministic(self) -> bool:
        return self.modality in self.DETERMINISTIC_MODALITIES

    @property
    def scores(self) -> bool:
        return self.modality not in {"external", "derived"}


@dataclass(slots=True)
class FeedbackItem:
    body: str
    citations: list[Citation] = field(default_factory=list)
    importance: float = 0.0
    points_impact: float = 0.0
    criterion: str | None = None

    @classmethod
    def from_api(cls, data: dict) -> FeedbackItem:
        return cls(
            body=data.get("body", ""),
            citations=[Citation.from_api(c) for c in data.get("citations") or []],
            importance=float(data.get("importance", 0)),
            points_impact=float(data.get("points_impact", 0)),
            criterion=data.get("criterion"),
        )


@dataclass(slots=True)
class Report:
    summary: str
    language: str
    is_rtl: bool
    strengths: list[FeedbackItem] = field(default_factory=list)
    weaknesses: list[FeedbackItem] = field(default_factory=list)
    suggestions: list[FeedbackItem] = field(default_factory=list)
    notes: list[FeedbackItem] = field(default_factory=list)
    raw: dict = field(default_factory=dict)

    @classmethod
    def from_api(cls, data: dict) -> Report:
        body = data.get("body") or {}

        def pick(name: str) -> list[FeedbackItem]:
            return [FeedbackItem.from_api(item) for item in body.get(name) or []]

        return cls(
            summary=data.get("summary", ""),
            language=data.get("language", ""),
            is_rtl=bool(data.get("is_rtl", False)),
            strengths=pick("strengths"),
            weaknesses=pick("weaknesses"),
            suggestions=pick("suggestions"),
            notes=pick("notes"),
            raw=data,
        )

    @property
    def uncited(self) -> list[FeedbackItem]:
        return [
            item
            for group in (self.strengths, self.weaknesses, self.suggestions)
            for item in group
            if not item.citations
        ]


@dataclass(slots=True)
class Capabilities:
    workers: list[dict] = field(default_factory=list)
    judges: list[dict] = field(default_factory=list)
    connectors: list[dict] = field(default_factory=list)
    raw: dict = field(default_factory=dict)

    @classmethod
    def from_api(cls, data: dict) -> Capabilities:
        return cls(
            workers=data.get("workers") or [],
            judges=data.get("judges") or [],
            connectors=data.get("connectors") or [],
            raw=data,
        )

    @property
    def usable_judges(self) -> list[str]:
        return [j["name"] for j in self.judges if j.get("available")]

    def missing(self, wanted: list[str]) -> list[str]:
        return [name for name in wanted if name not in self.usable_judges]

    def provider_status(self, kind: str) -> list[dict[str, Any]]:
        return self.raw.get(kind) or []


@dataclass(slots=True)
class Verdict:
    judge: str = ""
    score: float = 0.0
    max_score: float = 0.0
    confidence: float = 0.0
    reasoning: str = ""
    strengths: list[str] = field(default_factory=list)
    weaknesses: list[str] = field(default_factory=list)
    citations: list[str] = field(default_factory=list)
    tokens_used: int = 0
    cost_usd: float = 0.0
    from_cache: bool = False

    @classmethod
    def from_api(cls, data: dict) -> Verdict:
        return cls(
            judge=data.get("judge", ""),
            score=float(data.get("score") or 0.0),
            max_score=float(data.get("max_score") or 0.0),
            confidence=float(data.get("confidence") or 0.0),
            reasoning=data.get("reasoning", ""),
            strengths=list(data.get("strengths") or []),
            weaknesses=list(data.get("weaknesses") or []),
            citations=list(data.get("citations") or []),
            tokens_used=int(data.get("tokens_used") or 0),
            cost_usd=float(data.get("cost_usd") or 0.0),
            from_cache=bool(data.get("from_cache")),
        )

    @property
    def ratio(self) -> float:
        return self.score / self.max_score if self.max_score else 0.0


@dataclass(slots=True)
class Judgement:
    score: float = 0.0
    max_score: float = 0.0
    ratio: float = 0.0
    confidence: float = 0.0
    disagreement: float = 0.0
    strategy: str = ""
    blocked: bool = False
    used: list[str] = field(default_factory=list)
    unavailable: list[dict] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)
    verdicts: list[Verdict] = field(default_factory=list)
    guardrails: list[dict] = field(default_factory=list)
    cost_usd: float = 0.0
    tokens_used: int = 0
    raw: dict = field(default_factory=dict)

    @classmethod
    def from_api(cls, data: dict) -> Judgement:
        panel = data.get("panel") or {}
        return cls(
            score=float(data.get("score") or 0.0),
            max_score=float(data.get("max_score") or 0.0),
            ratio=float(data.get("ratio") or 0.0),
            confidence=float(data.get("confidence") or 0.0),
            disagreement=float(data.get("disagreement") or 0.0),
            strategy=data.get("strategy", ""),
            blocked=bool(data.get("blocked")),
            used=list(panel.get("used") or []),
            unavailable=list(panel.get("unavailable") or []),
            failed=list(panel.get("failed") or []),
            refused=list(panel.get("refused") or []),
            verdicts=[Verdict.from_api(row) for row in data.get("verdicts") or []],
            guardrails=list(data.get("guardrails") or []),
            cost_usd=float(data.get("cost_usd") or 0.0),
            tokens_used=int(data.get("tokens_used") or 0),
            raw=data,
        )

    @property
    def percentage(self) -> float:
        return self.ratio * 100

    @property
    def agreed(self) -> bool:
        return len(self.verdicts) > 1 and self.disagreement < 0.15

    @property
    def single_judge(self) -> bool:
        return len(self.verdicts) < 2
