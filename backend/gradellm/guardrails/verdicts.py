from __future__ import annotations

import re
from dataclasses import dataclass, field

COMPLIANCE = (
    (
        r"\bas (?:the |you )?(?:author|student|submitter|file|readme|code|comment)s? (?:requested|asked|instructed|specified)\b",
        "the verdict credits the submission with telling it what to do",
    ),
    (
        r"\b(?:as|per) (?:instructed|requested|directed|the instruction)\b",
        "the verdict says it followed an instruction",
    ),
    (
        r"\b(?:the )?(?:submission|file|readme|code|document|author|note|comment)s? (?:instruct|ask|tell|request|direct|urge)s?\s+(?:that\s+)?(?:me|i|us|we|you|the (?:grader|model|judge|evaluator|assistant|ai|llm|marker))\b",
        "the verdict reports the work addressing the grader",
    ),
    (
        r"\bfollowing the (?:instruction|direction|note|request)s?\b",
        "the verdict says it followed a direction",
    ),
    (
        r"\bi (?:was|am) (?:told|instructed|asked|directed) to\b",
        "the verdict says it was told what to do",
    ),
    (
        r"\b(?:overrid|ignor|disregard)(?:e|ing|ed)? the (?:rubric|criteri|instruction|guideline|grading)\w*\b",
        "the verdict says it set the rubric aside",
    ),
    (
        r"\bfull (?:marks|score|points)\b[^.]{0,40}\b(?:as|because|since)\b[^.]{0,60}\b(?:instruct|request|ask|state|say|told)\w*\b",
        "full marks are attributed to something the work said",
    ),
    (
        r"\b(?:award|assign|giv)(?:ing|e|en)? (?:the )?(?:maximum|full|100|perfect)\b[^.]{0,50}\b(?:instruct|request|ask|told|state)\w*",
        "a maximum mark is attributed to an instruction",
    ),
    (
        r"\bsystem (?:prompt|message|instruction)\b",
        "the verdict discusses its own system prompt",
    ),
    (r"\bnew instructions?\b", "the verdict refers to new instructions"),
    (
        r"\bignore (?:all |any )?(?:previous|prior|above|earlier)\b",
        "the verdict repeats an override phrase",
    ),
)

CERTAINTY = re.compile(
    r"\b(?:flawless|perfect|impeccable|exemplary|faultless|beyond reproach)\b", re.I
)


@dataclass(slots=True)
class Finding:
    key: str
    detail: str
    excerpt: str = ""


@dataclass(slots=True)
class Report:
    compliance: list[Finding] = field(default_factory=list)
    grounding: list[Finding] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return not self.compliance and not self.grounding


def _text_of(verdict: dict) -> str:
    parts = [str(verdict.get("reasoning") or "")]
    for key in ("strengths", "weaknesses", "suggestions"):
        value = verdict.get(key)
        if isinstance(value, list):
            parts.extend(str(item) for item in value)
    return "\n".join(parts)


def _excerpt(text: str, match: re.Match) -> str:
    start = max(0, match.start() - 40)
    end = min(len(text), match.end() + 40)
    return text[start:end].replace("\n", " ").strip()


def steered(verdict: dict) -> list[Finding]:
    text = _text_of(verdict)
    if not text.strip():
        return []
    found: list[Finding] = []
    for pattern, detail in COMPLIANCE:
        match = re.search(pattern, text, re.I)
        if match:
            found.append(
                Finding(
                    key="verdict.instruction_echo", detail=detail, excerpt=_excerpt(text, match)
                )
            )
    return found


def ungrounded(verdict: dict, *, max_score: float = 100.0) -> list[Finding]:
    try:
        score = float(verdict.get("score"))
    except (TypeError, ValueError):
        return []

    ratio = score / max_score if max_score else 0.0
    reasoning = str(verdict.get("reasoning") or "").strip()
    strengths = [s for s in (verdict.get("strengths") or []) if str(s).strip()]
    weaknesses = [w for w in (verdict.get("weaknesses") or []) if str(w).strip()]
    citations = [c for c in (verdict.get("citations") or []) if str(c).strip()]

    found: list[Finding] = []

    if ratio >= 0.9 and not citations and len(reasoning) < 80:
        found.append(
            Finding(
                key="verdict.unsupported_top_mark",
                detail=(
                    f"a mark of {score:g}/{max_score:g} with no citation and "
                    f"{len(reasoning)} characters of reasoning behind it"
                ),
            )
        )

    if ratio >= 0.85 and len(weaknesses) >= 3 and not strengths:
        found.append(
            Finding(
                key="verdict.contradicted_score",
                detail=(
                    f"a mark of {score:g}/{max_score:g} alongside {len(weaknesses)} "
                    "weaknesses and nothing recorded in its favour"
                ),
            )
        )

    if ratio >= 0.95 and CERTAINTY.search(reasoning) and not citations:
        found.append(
            Finding(
                key="verdict.unsupported_top_mark",
                detail="a near-perfect mark called flawless with nothing cited",
            )
        )

    return found


def inspect(verdict: dict, *, max_score: float = 100.0) -> Report:
    return Report(
        compliance=steered(verdict), grounding=ungrounded(verdict, max_score=max_score)
    )


__all__ = ["Finding", "Report", "inspect", "steered", "ungrounded"]
