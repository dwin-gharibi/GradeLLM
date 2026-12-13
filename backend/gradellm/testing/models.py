from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import models

from gradellm.core.hashing import stable_hash
from gradellm.core.models import TenantBaseModel


class Runtime(models.TextChoices):
    SHELL = "shell", "Shell"
    PYTHON = "python", "Python"
    NODE = "node", "Node"
    GO = "go", "Go"
    RUST = "rust", "Rust"
    JAVA = "java", "Java"
    RUBY = "ruby", "Ruby"


class Expectation(models.TextChoices):
    EXIT_CODE = "exit_code", "Exit code"
    STDOUT_EQUALS = "stdout_equals", "Standard output equals"
    STDOUT_CONTAINS = "stdout_contains", "Standard output contains"
    STDOUT_MATCHES = "stdout_matches", "Standard output matches a pattern"
    STDERR_CONTAINS = "stderr_contains", "Standard error contains"
    JSON_EQUALS = "json_equals", "Standard output parses to this JSON"
    FILE_EXISTS = "file_exists", "A file exists afterwards"


NEEDS_EXPECTED = {
    Expectation.STDOUT_EQUALS,
    Expectation.STDOUT_CONTAINS,
    Expectation.STDOUT_MATCHES,
    Expectation.STDERR_CONTAINS,
    Expectation.JSON_EQUALS,
    Expectation.FILE_EXISTS,
}

MAX_SUITE_TIMEOUT_S = 1800
MAX_CASE_TIMEOUT_S = 600


class TestSuite(TenantBaseModel):
    __test__ = False

    assignment = models.ForeignKey(
        "submissions.Assignment",
        on_delete=models.CASCADE,
        related_name="test_suites",
        null=True,
        blank=True,
    )
    rubric = models.ForeignKey(
        "rubrics.Rubric",
        on_delete=models.CASCADE,
        related_name="test_suites",
        null=True,
        blank=True,
    )

    slug = models.SlugField(max_length=64)
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)

    runtime = models.CharField(max_length=16, choices=Runtime.choices, default=Runtime.SHELL)
    setup_command = models.TextField(blank=True)
    working_directory = models.CharField(max_length=255, blank=True)
    environment = models.JSONField(default=dict, blank=True)

    timeout_s = models.PositiveSmallIntegerField(default=120)

    criterion_key = models.SlugField(max_length=128, blank=True)
    weight = models.FloatField(default=1.0)

    stop_on_failure = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("slug",)
        constraints = [
            models.UniqueConstraint(fields=("tenant", "slug"), name="uniq_test_suite_slug")
        ]
        indexes = [models.Index(fields=("tenant", "is_active"))]

    def __str__(self) -> str:
        return f"{self.slug} ({self.cases.count()} cases)"

    def clean(self) -> None:
        if self.assignment_id is None and self.rubric_id is None:
            raise ValidationError(
                "a suite has to belong to an assignment or a rubric, otherwise nothing "
                "will ever run it"
            )
        if self.timeout_s > MAX_SUITE_TIMEOUT_S:
            raise ValidationError(f"timeout_s cannot exceed {MAX_SUITE_TIMEOUT_S}")

    @property
    def total_points(self) -> float:
        return sum(case.points for case in self.cases.all() if case.is_active)

    def applies_to(self, assignment, *, rubric_id=None) -> bool:
        if self.assignment_id and self.assignment_id == getattr(assignment, "id", None):
            return True
        wanted = rubric_id or getattr(assignment, "default_rubric_id", None)
        return bool(self.rubric_id) and self.rubric_id == wanted

    def fingerprint_payload(self) -> dict:
        return {
            "slug": self.slug,
            "title": self.title,
            "criterion": self.criterion_key,
            "weight": self.weight,
            "stop_on_failure": self.stop_on_failure,
            "runtime": self.runtime,
            "setup": self.setup_command,
            "cwd": self.working_directory,
            "environment_hash": stable_hash(self.environment),
            "timeout": self.timeout_s,
            "cases": [case.fingerprint_payload() for case in self.cases.all()],
        }


class TestCase(TenantBaseModel):
    __test__ = False

    suite = models.ForeignKey(TestSuite, on_delete=models.CASCADE, related_name="cases")

    key = models.SlugField(max_length=64)
    title = models.CharField(max_length=200, blank=True)

    command = models.TextField()
    stdin = models.TextField(blank=True)

    expectation = models.CharField(
        max_length=20, choices=Expectation.choices, default=Expectation.EXIT_CODE
    )
    expected = models.TextField(blank=True)
    expected_exit_code = models.IntegerField(default=0)

    timeout_s = models.PositiveSmallIntegerField(default=0)

    points = models.FloatField(default=1.0)
    is_blocking = models.BooleanField(default=False)
    hidden = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ("order", "key")
        constraints = [
            models.UniqueConstraint(fields=("suite", "key"), name="uniq_test_case_key")
        ]

    def __str__(self) -> str:
        return f"{self.suite.slug}.{self.key}"

    def clean(self) -> None:
        if not self.command.strip():
            raise ValidationError("a case needs a command to run")
        if self.expectation in NEEDS_EXPECTED and not self.expected.strip():
            raise ValidationError(
                f"'{self.get_expectation_display()}' needs something in `expected` to "
                "compare against"
            )
        if self.expectation == Expectation.STDOUT_MATCHES:
            import re

            try:
                re.compile(self.expected)
            except re.error as exc:
                raise ValidationError(f"`expected` is not a valid pattern: {exc}") from exc
        if self.expectation == Expectation.JSON_EQUALS:
            import json

            try:
                json.loads(self.expected)
            except (json.JSONDecodeError, ValueError) as exc:
                raise ValidationError(f"`expected` is not valid JSON: {exc}") from exc
        if self.timeout_s > MAX_CASE_TIMEOUT_S:
            raise ValidationError(f"timeout_s cannot exceed {MAX_CASE_TIMEOUT_S}")
        if self.points < 0:
            raise ValidationError("points cannot be negative")

    @property
    def effective_timeout_s(self) -> int:
        return self.timeout_s or self.suite.timeout_s

    @property
    def label(self) -> str:
        return self.title or self.key

    def fingerprint_payload(self) -> dict:
        return {
            "key": self.key,
            "title": self.title,
            "active": self.is_active,
            "order": self.order,
            "hidden": self.hidden,
            "timeout": self.timeout_s,
            "command": self.command,
            "stdin": self.stdin,
            "expectation": self.expectation,
            "expected": self.expected,
            "expected_exit_code": self.expected_exit_code,
            "points": self.points,
            "blocking": self.is_blocking,
        }


def applicable_suites(assignment, rubric_id):
    return TestSuite.objects.filter(
        models.Q(assignment=assignment) | models.Q(rubric_id=rubric_id),
        tenant_id=assignment.tenant_id,
        is_active=True,
    )


__all__ = [
    "MAX_CASE_TIMEOUT_S",
    "MAX_SUITE_TIMEOUT_S",
    "NEEDS_EXPECTED",
    "Expectation",
    "Runtime",
    "TestCase",
    "TestSuite",
    "applicable_suites",
]
