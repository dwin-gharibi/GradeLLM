from __future__ import annotations

import statistics

from gradellm.judges.base import BaseJudge, JudgeRequest, JudgeVerdict

MAX_CONFIDENCE = 0.35


class HeuristicJudge(BaseJudge):
    name = "heuristic"
    version = "0.1.0"
    model = "heuristic-v1"
    deterministic = True

    def judge(self, request: JudgeRequest) -> JudgeVerdict:
        normalised = [
            float(fact["normalized"])
            for fact in request.facts
            if fact.get("normalized") is not None
        ]
        violations = [f for f in request.facts if f.get("kind") == "violation"]

        if normalised:
            ratio = statistics.fmean(normalised)
            basis = f"the mean of {len(normalised)} measured signal(s)"
        elif request.excerpts:
            ratio = 0.5
            basis = "no measurable signals; a neutral placeholder was used"
        else:
            ratio = 0.0
            basis = "no evidence was available for this criterion"

        ratio = max(0.0, ratio - 0.05 * len(violations))

        return JudgeVerdict(
            score=round(ratio * request.max_score, 2),
            max_score=request.max_score,
            reasoning=(
                f"Deterministic fallback assessment of '{request.criterion_title}', "
                f"derived from {basis}"
                + (f" with {len(violations)} recorded violation(s)." if violations else ".")
                + " No language model was consulted, so this verdict carries low "
                "confidence and should not be treated as a substantive judgment."
            ),
            confidence=MAX_CONFIDENCE if normalised else 0.1,
            strengths=[
                f"{fact['summary']}"
                for fact in request.facts
                if fact.get("kind") == "satisfaction"
            ][:3],
            weaknesses=[fact["summary"] for fact in violations][:5],
            suggestions=[
                "Configure at least one LLM judge to obtain a substantive "
                "assessment of this criterion."
            ],
            citations=[fact["key"] for fact in request.facts][:10],
            model=self.model,
        )
