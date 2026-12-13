from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from gradellm.evaluation.harness import run_benchmark


class Command(BaseCommand):
    help = "Run the offline evaluation benchmark suite against golden fixtures."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--judge", default="heuristic")
        parser.add_argument("--fixtures", default="tests/fixtures/benchmarks")
        parser.add_argument("--min-accuracy", type=float, default=0.6)
        parser.add_argument("--max-mae", type=float, default=0.35)

    def handle(self, *args, **options) -> None:
        fixtures_dir = Path(options["fixtures"])
        report = run_benchmark(
            fixtures_dir,
            judge_name=options["judge"],
            min_pass_fail_accuracy=options["min_accuracy"],
            max_mae=options["max_mae"],
        )
        self.stdout.write(json.dumps(report.to_dict(), indent=2))
        if report.regressions:
            raise CommandError("; ".join(report.regressions))
