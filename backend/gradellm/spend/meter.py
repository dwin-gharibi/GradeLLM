from __future__ import annotations

from dataclasses import dataclass

import structlog

from gradellm.observability import metrics
from gradellm.spend import catalog, enforcement, ledger
from gradellm.spend.enforcement import SpendDecision
from gradellm.spend.models import CallOutcome

logger = structlog.get_logger(__name__)


@dataclass(slots=True)
class SpendMeter:
    tenant: object
    run: object | None = None
    virtual_key: object | None = None
    rates: object | None = None

    @classmethod
    def for_run(cls, run) -> SpendMeter:
        from gradellm.spend.models import RunAttribution

        attribution = (
            RunAttribution.objects.select_related("virtual_key__api_key", "virtual_key__tenant")
            .filter(run=run)
            .first()
        )
        return cls(
            tenant=run.tenant,
            run=run,
            virtual_key=attribution.virtual_key if attribution else None,
        )

    @classmethod
    def for_tenant(cls, tenant, *, virtual_key=None) -> SpendMeter:
        return cls(tenant=tenant, run=None, virtual_key=virtual_key)

    @classmethod
    def for_run_id(cls, run_id) -> SpendMeter:
        from gradellm.evaluation.models import EvaluationRun

        run = EvaluationRun.objects.select_related("tenant").get(id=run_id)
        return cls.for_run(run)

    def guard(self, judge_name: str) -> SpendDecision:
        group = catalog.model_group_for(judge_name)
        decision = enforcement.check_call(
            tenant=self.tenant,
            virtual_key=self.virtual_key,
            model_group=group,
            judge_name=judge_name,
            rate_limiter=self.rates,
        )

        share = decision.budget_share
        if share is not None:
            scope = "tenant" if decision.code.startswith("tenant") else "key"
            metrics.budget_utilisation.labels(scope=scope).observe(share)

        if not decision.allowed:
            ledger.record_refusal(
                tenant=self.tenant,
                virtual_key=self.virtual_key,
                decision=decision,
                judge=judge_name,
                model_group=group,
                run=self.run,
            )
            logger.info(
                "spend.refused",
                judge=judge_name,
                model_group=group,
                code=decision.code,
                run_id=str(getattr(self.run, "id", "")) or None,
            )
        elif decision.degraded:
            logger.warning("spend.rate_limits_unenforced", judge=judge_name)

        return decision

    def record(
        self, judge_name: str, *, verdict, latency_s: float = 0.0, outcome: str = CallOutcome.OK
    ):
        return ledger.record_verdict(
            tenant=self.tenant,
            virtual_key=self.virtual_key,
            run=self.run,
            judge_name=judge_name,
            model_group=catalog.model_group_for(judge_name),
            verdict=verdict,
            latency_s=latency_s,
            outcome=outcome,
            rates=self.rates,
        )

    def record_failure(self, judge_name: str, *, latency_s: float = 0.0, outcome: str) -> None:
        ledger.record_call(
            tenant=self.tenant,
            virtual_key=self.virtual_key,
            run=self.run,
            judge=judge_name,
            model_group=catalog.model_group_for(judge_name),
            latency_ms=int(latency_s * 1000),
            outcome=outcome,
        )
