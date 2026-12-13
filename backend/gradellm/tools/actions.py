from __future__ import annotations

from dataclasses import dataclass, field

import structlog

from gradellm.core.enums import EvidenceKind

logger = structlog.get_logger(__name__)

MAX_ASSETS_LISTED = 200
MAX_EVIDENCE_ROWS = 60
MAX_FINDINGS = 40
UNAVAILABLE = "not available in this session"


@dataclass(slots=True)
class ToolContext:
    run_id: str = ""
    tenant_slug: str = ""
    criterion_key: str = ""
    assets: tuple = ()
    criterion: object = None
    session: object = None
    extra: dict = field(default_factory=dict)

    @classmethod
    def from_worker(cls, ctx, *, session=None) -> ToolContext:
        criterion = getattr(ctx, "criterion", None)
        return cls(
            run_id=str(getattr(ctx, "run_id", "") or ""),
            tenant_slug=str(getattr(ctx, "tenant_slug", "") or ""),
            criterion_key=str(getattr(criterion, "key", "") or ""),
            assets=tuple(getattr(ctx, "assets", ()) or ()),
            criterion=criterion,
            session=session,
        )


def list_assets(context: ToolContext) -> str:
    if not context.assets:
        return f"list_assets: {UNAVAILABLE} - this session was given no asset inventory."

    rows = []
    for asset in context.assets[:MAX_ASSETS_LISTED]:
        language = f" [{asset.language}]" if getattr(asset, "language", "") else ""
        rows.append(f"{asset.path}  ({asset.kind}{language}, {asset.size_bytes:,} bytes)")

    header = f"{len(context.assets)} file(s) in this submission"
    if len(context.assets) > MAX_ASSETS_LISTED:
        header += f", first {MAX_ASSETS_LISTED} shown"
    return f"{header}:\n" + "\n".join(rows)


def inspect_asset(context: ToolContext, path: str) -> str:
    from gradellm.workers.base import WorkerContext, workers_for_kind

    asset = _asset_for(context, path)
    if asset is None:
        known = ", ".join(a.path for a in context.assets[:20]) or "(none)"
        return f"inspect_asset: no file at {path!r}. This submission holds: {known}"

    ctx = WorkerContext(
        run_id=context.run_id,
        tenant_slug=context.tenant_slug,
        assets=list(context.assets),
        criteria=[],
        asset=asset,
    )

    lines = [f"{asset.path} is a {asset.kind} of {asset.size_bytes:,} bytes."]
    findings: list[str] = []
    ran: list[str] = []

    for worker in workers_for_kind(asset.kind):
        if worker.scope != "asset" or worker.costs_money or worker.requires_binaries:
            continue
        if not worker.matches(asset):
            continue

        evidence = worker.builder(ctx)
        try:
            worker.run(ctx, evidence)
        except Exception as exc:
            logger.warning(
                "tool.inspect_failed",
                worker=worker.name,
                path=asset.path,
                error=f"{type(exc).__name__}: {exc}",
            )
            findings.append(f"  [{worker.name}] could not read it: {type(exc).__name__}")
            continue

        ran.append(worker.name)
        for draft in evidence.drafts:
            summary = (draft.summary or "").strip()
            if not summary:
                continue
            marker = "!" if draft.kind == EvidenceKind.VIOLATION else "-"
            findings.append(f"  {marker} [{draft.key}] {summary}")

    if not ran:
        lines.append(
            "No worker reads this kind without a model or a missing binary, so "
            "nothing was established about it here."
        )
        return "\n".join(lines)

    lines.append(f"Read by: {', '.join(ran)}")
    if findings:
        lines.append("")
        lines.extend(findings[:MAX_FINDINGS])
        if len(findings) > MAX_FINDINGS:
            lines.append(f"  ... {len(findings) - MAX_FINDINGS} more")
    else:
        lines.append("Those workers found nothing worth reporting.")
    return "\n".join(lines)


def read_evidence(context: ToolContext, prefix: str = "") -> str:
    if not context.run_id:
        return (
            f"read_evidence: {UNAVAILABLE} - this session is not attached to a run, "
            "so there is no evidence table to read."
        )

    from gradellm.evidence.models import Evidence

    query = Evidence.objects.filter(run_id=context.run_id).with_suite_facts(
        context.criterion_key
    )
    if context.criterion_key:
        query = query.filter(criterion__key=context.criterion_key)
    if prefix:
        query = query.filter(key__startswith=prefix)

    rows = list(
        query.order_by("modality", "key").values(
            "key", "kind", "modality", "summary", "severity"
        )[: MAX_EVIDENCE_ROWS + 1]
    )
    if not rows:
        scope = f" starting with {prefix!r}" if prefix else ""
        return f"No evidence has been recorded yet{scope} for this criterion."

    truncated = len(rows) > MAX_EVIDENCE_ROWS
    lines = [
        "What has already been established. These are facts other steps produced;"
        " argue from them rather than re-deriving them."
    ]
    for row in rows[:MAX_EVIDENCE_ROWS]:
        marker = "!" if row["kind"] == EvidenceKind.VIOLATION else "-"
        severity = f" ({row['severity']})" if row["kind"] == EvidenceKind.VIOLATION else ""
        lines.append(f"{marker} [{row['modality']}] {row['key']}{severity}: {row['summary']}")
    if truncated:
        lines.append(f"... more than {MAX_EVIDENCE_ROWS} rows; narrow it with a prefix.")
    return "\n".join(lines)


def read_criterion(context: ToolContext) -> str:
    criterion = context.criterion
    if criterion is None:
        return f"read_criterion: {UNAVAILABLE} - this session is not scoped to a criterion."

    lines = [
        f"{criterion.title} ({criterion.key}), worth {criterion.weight} point(s).",
        "",
        criterion.description or "(no description)",
    ]

    if getattr(criterion, "judge_prompt", ""):
        lines += ["", "Guidance for a judge:", criterion.judge_prompt]

    anchors = getattr(criterion, "score_anchors", None) or []
    if anchors:
        lines += ["", "Score anchors:"]
        for anchor in anchors:
            if isinstance(anchor, dict):
                score = anchor.get("score", anchor.get("points", "?"))
                lines.append(f"  {score}: {anchor.get('description', anchor.get('label', ''))}")
            else:
                lines.append(f"  {anchor}")

    if getattr(criterion, "is_critical", False):
        lines += ["", "This criterion is critical: failing it fails the submission."]
    return "\n".join(lines)


def run_tests(context: ToolContext, suite: str = "") -> str:
    session = context.session
    if session is None:
        return f"run_tests: {UNAVAILABLE} - no sandbox is open in this session."

    from gradellm.testing.runner import run_suite
    from gradellm.testing.selection import suites_for_run

    selected = suites_for_run(context.run_id)
    if selected is None:
        return "run_tests: a selected test suite changed after the request. No suites ran."

    available = [definition for definition in selected if definition.weight > 0]
    suites = [definition for definition in available if not suite or definition.slug == suite]
    if not suites:
        named = f" named {suite!r}" if suite else ""
        names = ", ".join(definition.slug for definition in available[:10])
        return (
            f"run_tests: no active suite{named} applies to this submission."
            + (f" Available for this run: {names}." if names else "")
            + " Use run_command to run the submission's own tests instead."
        )

    blocks: list[str] = []
    for definition in suites:
        outcome = run_suite(definition, session)
        lines = [
            f"{definition.title} ({definition.slug}): "
            f"{outcome.awarded:g} of {outcome.points:g} point(s), "
            f"{len(outcome.passed)} passed, {len(outcome.failed)} failed"
            + (f", {len(outcome.skipped)} not run" if outcome.skipped else "")
        ]
        if outcome.setup_failed:
            lines.append(f"  setup failed: {outcome.setup_detail}")
        for case in outcome.outcomes:
            marker = "PASS" if case.passed else ("SKIP" if case.skipped else "FAIL")
            blocking = " [blocking]" if case.blocking and not case.passed else ""
            if case.hidden:
                lines.append(f"  {marker} Hidden test{blocking}")
            else:
                lines.append(f"  {marker} {case.label}{blocking}: {case.detail}")
        blocks.append("\n".join(lines))

    return "\n\n".join(blocks)


def _asset_for(context: ToolContext, path: str):
    wanted = str(path or "").strip().lstrip("./")
    for asset in context.assets:
        if asset.path == wanted:
            return asset
    for asset in context.assets:
        if asset.path.endswith(f"/{wanted}") or asset.path.rsplit("/", 1)[-1] == wanted:
            return asset
    return None


__all__ = [
    "ToolContext",
    "inspect_asset",
    "list_assets",
    "read_criterion",
    "read_evidence",
    "run_tests",
]
