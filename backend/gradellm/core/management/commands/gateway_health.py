from __future__ import annotations

import json

from django.core.management.base import BaseCommand, CommandError

from gradellm import gateway
from gradellm.core.exceptions import ConfigurationError

COLUMNS = (
    ("group", 15),
    ("deployment", 22),
    ("model", 36),
    ("cred", 4),
    ("state", 13),
    ("success", 9),
    ("p95", 7),
)


class Command(BaseCommand):
    help = "Report per-deployment health for the model gateway."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--tenant",
            default="",
            help="Apply this tenant's model-group overrides before reporting.",
        )
        parser.add_argument("--group", default="", help="Only deployments in this group.")
        parser.add_argument(
            "--clear",
            default="",
            metavar="GROUP/DEPLOYMENT",
            help=(
                "Put one deployment back in rotation now, forgetting its cooldown "
                "and its recent history. For after the credential is fixed: an "
                "authentication failure otherwise holds a deployment out for an hour."
            ),
        )
        parser.add_argument(
            "--json",
            action="store_true",
            dest="as_json",
            help="Emit the raw report, for a script rather than a person.",
        )

    def handle(self, *args, **options) -> None:
        tenant = self._tenant(options["tenant"])
        if options["clear"]:
            self._clear(options["clear"])
            return
        try:
            report = gateway.health(tenant=tenant)
        except ConfigurationError as exc:
            raise CommandError(str(exc)) from exc

        rows = report["deployments"]
        if options["group"]:
            rows = [row for row in rows if row["group"] == options["group"]]
            report = {**report, "deployments": rows}

        if options["as_json"]:
            self.stdout.write(json.dumps(report, indent=2, sort_keys=True))
            return

        if not rows:
            self.stdout.write("No model groups are configured, and no judge pins a deployment.")
            return

        self._print_table(rows)
        self._print_aliases(report["aliases"])
        self._print_errors(rows)

    def _clear(self, label: str) -> None:
        known = {
            f"{row['group']}/{row['deployment']}" for row in gateway.health()["deployments"]
        }
        if label not in known:
            raise CommandError(
                f"no deployment {label!r}; expected one of {', '.join(sorted(known))}"
            )
        gateway.default_gateway().store.clear(label)
        self.stdout.write(f"{label} is back in rotation.")

    def _print_table(self, rows: list[dict]) -> None:
        header = "  ".join(name.upper().ljust(width) for name, width in COLUMNS)
        self.stdout.write(header)
        self.stdout.write("-" * len(header))
        for row in rows:
            self.stdout.write(
                "  ".join(_cell(row, name).ljust(width)[:width] for name, width in COLUMNS)
            )

    def _print_aliases(self, aliases: list[dict]) -> None:
        if not aliases:
            return
        self.stdout.write("\nAliases")
        for alias in aliases:
            target = alias["error"] or f"{alias['points_at']} ({alias['model']})"
            self.stdout.write(f"  {alias['alias']} -> {target}")

    def _print_errors(self, rows: list[dict]) -> None:
        failing = [
            row for row in rows if row.get("last_error") or row.get("configuration_error")
        ]
        if not failing:
            return
        self.stdout.write("\nLast error")
        for row in failing:
            error = row["last_error"] or {}
            detail = row["configuration_error"] or (
                f"[{error.get('class', '?')}] {error.get('message', '')} "
                f"({error.get('at', '')})"
            )
            self.stdout.write(f"  {row['group']}/{row['deployment']}: {detail}")

    def _tenant(self, slug: str):
        if not slug:
            return None
        from gradellm.tenancy.models import Tenant

        tenant = Tenant.objects.filter(slug=slug).first()
        if tenant is None:
            raise CommandError(f"no tenant with slug {slug!r}")
        return tenant


def _cell(row: dict, name: str) -> str:
    if name == "cred":
        return "yes" if row["credential_present"] else "NO"
    if name == "state":
        if row["quarantined"]:
            return f"out:{row['quarantine_reason']}"
        if row["in_cooldown"]:
            return f"cooldown {row['cooldown_remaining_s']:.0f}s"
        if not row["credential_present"]:
            return "no credential"
        return "ready"
    if name == "success":
        rate = row["success_rate"]
        return "-" if rate is None else f"{rate:.0%} /{row['samples']}"
    if name == "p95":
        p95 = row["p95_latency_s"]
        return "-" if p95 is None else f"{p95:.2f}s"
    return str(row.get(name) or "-")
