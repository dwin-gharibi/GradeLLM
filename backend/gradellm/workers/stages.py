from __future__ import annotations

from dataclasses import replace

from gradellm.evidence.builder import EvidenceBuilder
from gradellm.judges.base import judge_available, judge_registry
from gradellm.judges.consensus import run_judges
from gradellm.spend.meter import SpendMeter
from gradellm.workers.base import BaseWorker, WorkerContext, WorkerResult, register_worker
from gradellm.workers.meta import JudgePanelWorker


@register_worker
class JudgeStageWorker(BaseWorker):
    name = "judge.stage"
    scope = "stage"
    pool = "grader"
    costs_money = True
    produces = ("judge.*",)
    estimated_duration_s = 25

    reuse_step_output = False

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        if ctx.budget_usd is not None and ctx.budget_usd <= 0:
            error = "Run budget exhausted before this stage."
            evidence.error("judge.budget_exhausted", error)
            return WorkerResult(error=error, cacheable=False)
        panel = JudgePanelWorker()
        number = ctx.config["number"]
        criteria = {row.key: row for row in ctx.criteria}
        previous = ctx.upstream.get(self.name, {}).get("scores", [])
        prior_scores = "\n".join(
            f"{item['title']} ({item['key']}): {item['score']} / {item['points']}"
            for item in previous
        )
        calls = []
        branches = []
        for index, branch in enumerate(ctx.config["branches"], start=1):
            criterion = criteria[f"stage-{number}-branch-{index}"]
            judge = judge_registry.try_get(branch["judge"])
            branch_ctx = replace(ctx, criterion=criterion)
            builder = self.builder(branch_ctx)
            if judge is None or not judge_available(judge):
                error = f"{criterion.title} requires an available {branch['judge']} judge."
                builder.error("judge.unavailable", error)
                evidence.extend(builder.drafts)
                return WorkerResult(error=error, cacheable=False)
            request = panel.prepare_request(branch_ctx, [judge], builder)
            evidence.extend(builder.drafts)
            if request is None:
                error = f"Cannot grade {criterion.title}. Check the evidence and guardrail findings."
                return WorkerResult(error=error, cacheable=False)
            if prior_scores and ctx.option("share_previous_scores", True):
                request.guidance = f"Earlier stage scores for context:\n{prior_scores}"
            calls.append((judge, request))
            branches.append((criterion, branch_ctx))

        outcomes = run_judges(
            calls,
            meter=SpendMeter.for_run_id(ctx.run_id),
            parallelism=ctx.option("parallelism", 4),
        )
        scores = []
        failed = []
        cost = 0.0
        tokens = 0
        for (criterion, branch_ctx), outcome in zip(branches, outcomes, strict=True):
            builder = self.builder(branch_ctx)
            verdict = outcome.verdict
            if verdict is None:
                builder.error("judge.no_verdict", outcome.refusal or outcome.failure)
                failed.append(
                    f"{criterion.title} ({outcome.refusal})"
                    if outcome.refusal
                    else criterion.title
                )
            else:
                panel.record_verdict(criterion, verdict, builder)
                scores.append(
                    {
                        "key": criterion.key,
                        "title": criterion.title,
                        "judge": verdict.model,
                        "score": verdict.score,
                        "points": criterion.weight,
                    }
                )
                cost += float(verdict.cost_usd)
                tokens += verdict.tokens_used
            evidence.extend(builder.drafts)
        return WorkerResult(
            output={"scores": scores},
            error=f"No verdict for {', '.join(failed)}." if failed else "",
            cost_usd=cost,
            tokens_used=tokens,
            cacheable=False,
        )
