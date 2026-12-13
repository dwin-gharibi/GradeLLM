from __future__ import annotations

import argparse
import json
import pathlib
import sys
from typing import Any

from gradellm_client.client import GradeLLM, GradeLLMError

EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_REVIEW = 2
EXIT_ERROR = 3


def _client(args: argparse.Namespace) -> GradeLLM:
    return GradeLLM(base_url=args.url, api_key=args.key, tenant=args.tenant)


def _emit(data: Any, as_json: bool) -> None:
    if as_json:
        json.dump(data, sys.stdout, indent=2, default=str)
        sys.stdout.write("\n")


def cmd_capabilities(args: argparse.Namespace) -> int:
    caps = _client(args).capabilities()
    if args.json:
        _emit(caps.raw, True)
        return EXIT_PASS

    usable = caps.usable_judges
    print(f"judges     {len(usable)} of {len(caps.judges)} usable")
    for judge in caps.judges:
        mark = "ok " if judge.get("available") else "-- "
        print(f"  {mark}{judge['name']:<22} {judge.get('model', '')}")
    print(f"workers    {len(caps.workers)}")
    print(f"connectors {len(caps.connectors)}")
    for kind in ("ocr", "stt", "tts"):
        engines = caps.provider_status(kind)
        available = [e["name"] for e in engines if e.get("available")]
        print(f"{kind:<10} {len(available)} of {len(engines)} available")
    return EXIT_PASS


def cmd_grade(args: argparse.Namespace) -> int:
    client = _client(args)

    if args.require_judges:
        missing = client.capabilities().missing(args.require_judges)
        if missing:
            print(f"error: required judges unavailable: {', '.join(missing)}", file=sys.stderr)
            return EXIT_ERROR

    run = client.grade(
        args.path,
        assignment=args.assignment,
        learner_name=args.learner or "",
        learner_email=args.email or "",
        external_ref=args.ref or "",
        wait=args.wait,
        timeout=args.timeout,
    )

    if args.json:
        _emit(run.raw, True)
    else:
        print(f"run    {run.id}")
        print(f"status {run.status}")
        if run.grade:
            g = run.grade
            print(
                f"score  {g.total_points:.1f}/{g.max_points:.0f} "
                f"({g.percentage:.1f}%, {g.letter}) "
                f"{'pass' if g.passed else 'fail'}"
            )
            print(
                f"trust  {g.confidence:.0%} confidence, "
                f"likely {g.interval_low:.1f}-{g.interval_high:.1f}"
            )
            for score in run.criterion_scores:
                flag = "  [review]" if score.needs_review else ""
                print(
                    f"  {score.title:<22} {score.points:5.1f}/{score.max_points:<5.0f} "
                    f"conf {score.confidence:.0%}{flag}"
                )
            for reason in g.review_reasons:
                print(f"  ! {reason}")

    if not run.grade:
        return EXIT_ERROR
    if run.grade.needs_human_review:
        return EXIT_REVIEW
    return EXIT_PASS if run.grade.passed else EXIT_FAIL


def cmd_report(args: argparse.Namespace) -> int:
    report = _client(args).report(args.run_id)
    if args.json:
        _emit(report.raw, True)
        return EXIT_PASS

    print(report.summary)
    for label, items in (
        ("STRENGTHS", report.strengths),
        ("WEAKNESSES", report.weaknesses),
        ("SUGGESTIONS", report.suggestions),
    ):
        if not items:
            continue
        print(f"\n{label}")
        for item in items:
            print(f"  - {item.body}")
            for citation in item.citations[:3]:
                print(f"      [{citation.modality}] {citation.key}: {citation.summary[:70]}")

    if report.uncited:
        print(
            f"\nwarning: {len(report.uncited)} feedback item(s) carry no evidence",
            file=sys.stderr,
        )
    return EXIT_PASS


def cmd_evidence(args: argparse.Namespace) -> int:
    rows = _client(args).evidence(args.run_id)
    if args.deterministic_only:
        rows = [r for r in rows if r.get("is_deterministic")]
    if args.json:
        _emit(rows, True)
        return EXIT_PASS

    for row in rows:
        print(
            f"{row.get('modality', ''):<10} {row.get('kind', ''):<13} "
            f"{row.get('key', ''):<32} {row.get('summary', '')[:60]}"
        )
    print(f"\n{len(rows)} observations", file=sys.stderr)
    return EXIT_PASS


def cmd_inspect(args: argparse.Namespace) -> int:
    readings = _client(args).inspect(*args.path)
    if args.json:
        _emit(readings, True)
        return EXIT_PASS

    for reading in readings:
        print(
            f"{reading['path']}  {reading['kind']}"
            + (f" [{reading['language']}]" if reading.get("language") else "")
            + f"  {reading['size_bytes']:,} bytes"
        )
        workers = reading.get("workers") or []
        print(f"  read by  {', '.join(workers) or 'nothing that reads this kind'}")
        for entry in reading.get("unavailable") or []:
            print(f"  skipped  {entry}", file=sys.stderr)
        for finding in reading.get("findings") or []:
            marker = "!" if (finding.get("value") or {}).get("severity") else "-"
            print(f"  {marker} {finding['key']}: {finding['summary'][:90]}")
        print()

    unreadable = [r for r in readings if not r.get("workers")]
    return EXIT_FAIL if unreadable else EXIT_PASS


def cmd_judges(args: argparse.Namespace) -> int:
    rows = _client(args).judges()
    if args.json:
        _emit(rows, True)
        return EXIT_PASS

    usable = [row for row in rows if row.get("available")]
    print(f"{len(usable)} of {len(rows)} judges usable")
    for row in rows:
        mark = "ok " if row.get("available") else "-- "
        traits = []
        if row.get("deterministic"):
            traits.append("deterministic")
        if not row.get("costs_money"):
            traits.append("free")
        if row.get("supports_structured_output"):
            traits.append("structured")
        suffix = f"  ({', '.join(traits)})" if traits else ""
        print(f"  {mark}{row['name']:<24} {row.get('model', ''):<34}{suffix}")
        if not row.get("available") and row.get("reason"):
            print(f"      {row['reason']}")
    return EXIT_PASS


def _judge_content(
    args: argparse.Namespace,
) -> tuple[str | None, list[dict] | None]:
    import base64

    if args.path:
        files = []
        for name in args.path:
            path = pathlib.Path(name)
            if path.is_dir():
                raise GradeLLMError(f"{name} is a directory; name the files to judge", 0)
            files.append(
                {
                    "path": path.name,
                    "content_base64": base64.b64encode(path.read_bytes()).decode(),
                }
            )
        return None, files
    if args.text:
        return args.text, None
    if sys.stdin.isatty():
        raise GradeLLMError("nothing to judge: pass a file, --text, or pipe stdin", 0)
    return sys.stdin.read(), None


def cmd_judge(args: argparse.Namespace) -> int:
    text, files = _judge_content(args)
    facts = [json.loads(fact) for fact in args.fact or []]

    judgement = _client(args).judge(
        args.criterion,
        text=text,
        files=files,
        facts=facts or None,
        judges=args.judges,
        max_score=args.max_score,
        mode=args.mode,
        strategy=args.strategy,
        guidance=args.guidance or "",
        seed=args.seed,
    )

    if args.json:
        _emit(judgement.raw, True)
    else:
        if judgement.blocked:
            print("blocked by a guardrail before any judge was asked", file=sys.stderr)
            for finding in judgement.guardrails:
                print(
                    f"  {finding.get('rule', '?')}: {finding.get('detail', '')}",
                    file=sys.stderr,
                )
            return EXIT_ERROR

        print(
            f"score      {judgement.score:.1f}/{judgement.max_score:.0f} "
            f"({judgement.percentage:.0f}%)"
        )
        print(f"confidence {judgement.confidence:.0%}")
        if judgement.single_judge:
            print("panel      one judge, so the disagreement figure means nothing")
        else:
            print(
                f"panel      {len(judgement.verdicts)} judges, "
                f"{judgement.disagreement:.2f} disagreement "
                f"({'agreed' if judgement.agreed else 'split'})"
            )
        for verdict in judgement.verdicts:
            print(
                f"\n  {verdict.judge}  {verdict.score:.1f}/{verdict.max_score:.0f} "
                f"conf {verdict.confidence:.0%}" + ("  [cached]" if verdict.from_cache else "")
            )
            if verdict.reasoning:
                print(f"    {verdict.reasoning[:400]}")
            for weakness in verdict.weaknesses[:4]:
                print(f"    - {weakness}")
        for entry in judgement.unavailable:
            print(
                f"\nunavailable: {entry.get('judge', '?')} - {entry.get('reason', '')}",
                file=sys.stderr,
            )
        if judgement.cost_usd:
            print(
                f"\ncost       ${judgement.cost_usd:.4f}, {judgement.tokens_used} tokens",
                file=sys.stderr,
            )

    if judgement.blocked:
        return EXIT_ERROR
    return EXIT_PASS if judgement.ratio >= args.pass_at else EXIT_FAIL


def cmd_tools(args: argparse.Namespace) -> int:
    rows = _client(args).tools()
    if args.json:
        _emit(rows, True)
        return EXIT_PASS
    for row in rows:
        sandbox = "sandbox" if row.get("requires_sandbox") else "-      "
        print(
            f"  {row['name']:<20} {row.get('risk', ''):<8} {sandbox}  {row.get('summary', '')[:60]}"
        )
    print(f"\n{len(rows)} tools", file=sys.stderr)
    return EXIT_PASS


def cmd_queue(args: argparse.Namespace) -> int:
    items = _client(args).review_queue()
    if args.json:
        _emit(items, True)
        return EXIT_PASS

    if not items:
        print("nothing is waiting for a human")
        return EXIT_PASS
    for item in items:
        print(
            f"{item.get('confidence', 0):.0%}  {item.get('points', 0):5.1f}/"
            f"{item.get('max_points', 0):<5.0f}  {item.get('learner', 'unattributed'):<24} "
            f"{(item.get('reasons') or [''])[0][:60]}"
        )
    print(f"\n{len(items)} awaiting review", file=sys.stderr)
    return EXIT_PASS


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gradellm", description="Grade, judge and inspect work through the GradeLLM API"
    )
    parser.add_argument("--url", default=None, help="API base URL (or GRADELLM_URL)")
    parser.add_argument("--key", default=None, help="API key (or GRADELLM_API_KEY)")
    parser.add_argument("--tenant", default=None, help="Tenant slug (or GRADELLM_TENANT)")
    parser.add_argument("--json", action="store_true", help="Machine-readable output")

    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("capabilities", help="What this deployment can do").set_defaults(
        func=cmd_capabilities
    )

    grade = sub.add_parser("grade", help="Submit a path and grade it")
    grade.add_argument("path")
    grade.add_argument("--assignment", required=True)
    grade.add_argument("--learner", default=None)
    grade.add_argument("--email", default=None)
    grade.add_argument(
        "--ref", default=None, help="External reference for this learner and attempt"
    )
    grade.add_argument("--wait", action="store_true")
    grade.add_argument("--timeout", type=float, default=600.0)
    grade.add_argument(
        "--require-judges",
        nargs="*",
        default=None,
        help="Fail before spending anything if these judges are not usable",
    )
    grade.set_defaults(func=cmd_grade)

    report = sub.add_parser("report", help="The learner-facing report for a run")
    report.add_argument("run_id")
    report.set_defaults(func=cmd_report)

    evidence = sub.add_parser("evidence", help="The full evidence trail for a run")
    evidence.add_argument("run_id")
    evidence.add_argument("--deterministic-only", action="store_true")
    evidence.set_defaults(func=cmd_evidence)

    sub.add_parser("queue", help="Grades held for a human").set_defaults(func=cmd_queue)

    sub.add_parser("judges", help="Judges this deployment can use").set_defaults(
        func=cmd_judges
    )

    inspect = sub.add_parser(
        "inspect", help="What GradeLLM makes of a file, with no model involved"
    )
    inspect.add_argument("path", nargs="+")
    inspect.set_defaults(func=cmd_inspect)
    sub.add_parser("tools", help="Tools a grader agent can be given").set_defaults(
        func=cmd_tools
    )

    judge = sub.add_parser("judge", help="Judge anything against a criterion, with no rubric")
    judge.add_argument("criterion", help="What to judge against, in words")
    judge.add_argument("path", nargs="*", help="Files to judge; omit to read stdin")
    judge.add_argument("--text", default=None, help="Judge this string instead of a file")
    judge.add_argument("--judges", nargs="*", default=None, help="Restrict the panel")
    judge.add_argument("--max-score", type=float, default=10.0)
    judge.add_argument(
        "--mode",
        default="balanced",
        choices=["balanced", "strict", "generous", "educational"],
    )
    judge.add_argument(
        "--strategy",
        default="weighted",
        choices=["weighted", "mean", "median", "min", "max"],
    )
    judge.add_argument("--guidance", default=None, help="Extra instruction for the panel")
    judge.add_argument(
        "--fact",
        action="append",
        default=None,
        help='JSON fact already established, e.g. \'{"key":"tests","summary":"18/20 pass"}\'',
    )
    judge.add_argument("--seed", type=int, default=0)
    judge.add_argument(
        "--pass-at",
        type=float,
        default=0.5,
        help="Ratio at or above which the exit code is 0",
    )
    judge.set_defaults(func=cmd_judge)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except GradeLLMError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    except TimeoutError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    except KeyboardInterrupt:
        return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
