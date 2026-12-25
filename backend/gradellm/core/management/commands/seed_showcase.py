from __future__ import annotations

import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction
from django.utils import timezone

from gradellm.actions import review
from gradellm.boards.models import (
    Naming,
    ParticipantLink,
    RegradeRequest,
    Scoreboard,
    Visibility,
)
from gradellm.configuration.services import save_configuration
from gradellm.core.enums import JudgeMode, RunStatus, VotingStrategy
from gradellm.core.showcase import BRIEFS, LEARNERS, REGRADES, STAFF, WORKSPACE, slug
from gradellm.evaluation.models import EvaluationRun
from gradellm.evaluation.orchestrator import run_evaluation
from gradellm.evaluation.services import create_run
from gradellm.evidence.models import Evidence
from gradellm.graders.models import GraderProfile, JudgeProfile
from gradellm.rubrics.models import Check, Criterion, Rubric
from gradellm.rules.models import RuleSet
from gradellm.scoring.models import Grade
from gradellm.submissions.models import Assignment, Learner, Submission
from gradellm.submissions.services import IncomingFile, ingest_submission, resolve_learner
from gradellm.tenancy.models import Membership, Role, Tenant
from gradellm.testing.models import Expectation, TestCase, TestSuite

PROGRAMS = ("Computer Engineering", "Software Engineering", "Data Science")

CODE_RULES = """\
- id: readme_present
  criterion: documentation
  severity: high
  assert:
    - {fact: submission.filenames, contains: README.md}
  message: "The submission has no README."
  success_message: "A README is present."

- id: readme_has_substance
  criterion: documentation
  severity: medium
  when:
    - {fact: asset.name, matches: "(?i)^readme"}
  assert:
    - {fact: text.word_count, gte: 40}
  message: "The README is too short to explain the design."
"""

JUDGE_PROFILES = [
    (
        "strict-reviewer",
        "Strict reviewer",
        "strict",
        "Review as an examiner. Quote the line behind every deduction. Do not give credit "
        "for behaviour that the README promises but the code does not implement.",
    ),
    (
        "friendly-mentor",
        "Friendly mentor",
        "educational",
        "Write for a second-year student. Name one thing that works well, then the single "
        "change that would improve the work most, with a short example.",
    ),
    (
        "edge-case-hunter",
        "Edge case hunter",
        "balanced",
        "Look for empty input, boundary values, unexpected types and changed arguments. "
        "Give a concrete input for every failure that you report.",
    ),
]


class Command(BaseCommand):
    help = (
        "Create a realistic workspace and grade it with the configured judges. "
        "Safe to run again: it continues where the last run stopped."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument("--judges", default="", help="Comma-separated judge names.")
        parser.add_argument(
            "--pause", type=float, default=0, help="Seconds that each run takes at least."
        )
        parser.add_argument(
            "--parallel", type=int, default=1, help="Submissions to grade at the same time."
        )
        parser.add_argument(
            "--budget-minutes", type=float, default=50, help="Stop grading after this long."
        )
        parser.add_argument("--min-verdicts", type=int, default=2)
        parser.add_argument("--no-evaluate", action="store_true")

    def handle(self, *args, **options) -> None:
        self.judges = [n.strip() for n in options["judges"].split(",") if n.strip()] or list(
            settings.GRADELLM["DEFAULT_JUDGES"]
        )
        with transaction.atomic():
            tenant, self.staff = self._people()
            if not Assignment.objects.filter(tenant=tenant).exists():
                self._course(tenant)
        self.stdout.write(
            f"Workspace {tenant.slug}: {Learner.objects.filter(tenant=tenant).count()} "
            f"learners, {Submission.objects.filter(tenant=tenant).count()} submissions."
        )
        if options["no_evaluate"]:
            return

        self._configure(tenant, executes=True)
        try:
            remaining = self._grade(tenant, options)
        finally:
            self._configure(tenant, executes=False)
        if remaining:
            self.stdout.write(f"{remaining} submissions still need grading. Run this again.")
            return
        self._review(tenant)
        self.stdout.write(self.style.SUCCESS("The showcase is complete."))

    def _password(self, name: str) -> str:
        password = os.environ.get(name, "")
        try:
            password_validation.validate_password(password)
        except ValidationError as exc:
            raise CommandError(f"{name}: {' '.join(exc.messages)}") from None
        if len(password) < 16:
            raise CommandError(f"{name} must contain at least 16 characters.")
        return password

    def _people(self):
        name = WORKSPACE[1]
        domain = os.environ.get("SHOWCASE_EMAIL_DOMAIN", "alborz.example")
        tenant, created = Tenant.objects.get_or_create(
            slug=WORKSPACE[0], defaults={"name": name}
        )
        users = {}
        if created:
            admin_password = self._password("SHOWCASE_ADMIN_PASSWORD")
            member_password = self._password("SHOWCASE_MEMBER_PASSWORD")
            rows = [("Admin", "admin", Role.OWNER, admin_password)]
            rows += [(n, login, role, member_password) for n, login, role in STAFF]
            rows.append((LEARNERS[1], slug(LEARNERS[1]), Role.STUDENT, member_password))
            for full_name, login, role, password in rows:
                first, _, last = full_name.partition(" ")
                email = f"{login}@{domain}"
                user = get_user_model().objects.create_user(
                    username=email,
                    email=email,
                    password=password,
                    first_name=first,
                    last_name=last,
                )
                Membership.objects.create(tenant=tenant, user=user, role=role)
            for index, full_name in enumerate(LEARNERS):
                learner = resolve_learner(
                    tenant=tenant,
                    display_name=full_name,
                    email=f"{slug(full_name)}@{domain}",
                    external_id=str(40211000 + index * 37),
                    source="student_number",
                )
                learner.metadata = {
                    "program": PROGRAMS[index % 3],
                    "section": "A" if index % 2 else "B",
                    "entry_year": 1402 + index % 3,
                }
                learner.user = get_user_model().objects.filter(username=learner.email).first()
                learner.save()
        for member in Membership.objects.filter(tenant=tenant).select_related("user"):
            users[member.user.username.partition("@")[0]] = member.user
        return tenant, users

    def _course(self, tenant) -> None:
        now = timezone.now()
        rules = RuleSet.objects.create(
            tenant=tenant,
            slug="submission-basics",
            title="Submission basics",
            description="Checks that run before any judge reads the work.",
            source=CODE_RULES,
        )
        for index, brief in enumerate(BRIEFS):
            rubric = self._rubric(tenant, brief, is_default=index == 0)
            if not brief.written:
                rules.rubrics.add(rubric)
            due = now - timedelta(days=5 * (len(BRIEFS) - index))
            assignment = Assignment.objects.create(
                tenant=tenant,
                slug=brief.slug,
                title=brief.title,
                description=brief.summary,
                instructions=brief.instructions,
                default_rubric=rubric,
                due_at=due,
                late_penalty_per_day=0.05,
                metadata={"course": "Programming Fundamentals", "week": index + 2},
            )
            if brief.cases:
                self._suite(tenant, assignment, brief)
            for work in brief.works:
                when = due - timedelta(days=work.days_before_due)
                submission = ingest_submission(
                    tenant=tenant,
                    assignment=assignment,
                    learner=Learner.objects.get(tenant=tenant, display_name=work.learner),
                    files=[
                        IncomingFile(path=path, data=text.encode())
                        for path, text in work.files.items()
                    ],
                    submitted_at=when,
                )
                Submission.objects.filter(pk=submission.pk).update(created_at=when)

        available = [name for name in self.judges if name.startswith("or-")] or self.judges
        for index, (key, title, mode, instructions) in enumerate(JUDGE_PROFILES):
            JudgeProfile.objects.create(
                tenant=tenant,
                slug=key,
                title=title,
                mode=mode,
                instructions=instructions,
                base_judge=available[index % len(available)],
            )
        GraderProfile.objects.create(
            tenant=tenant,
            slug="readme-reviewer",
            title="README reviewer",
            description="Use for submissions whose documentation needs a closer look.",
            brief="Compare every claim in the README with the code and report differences.",
            sandbox_mode="read_only",
        )

    def _rubric(self, tenant, brief, *, is_default: bool) -> Rubric:
        rubric = Rubric.objects.create(
            tenant=tenant,
            slug=brief.slug,
            version=1,
            title=f"{brief.title} rubric",
            description=brief.summary,
            total_points=100,
            pass_threshold=0.6,
            judge_mode=JudgeMode.EDUCATIONAL,
            voting_strategy=VotingStrategy.WEIGHTED,
            is_default=is_default,
        )
        if brief.written:
            rows = [
                ("correctness", "Argument and accuracy", 50, brief.correctness, {"judge": 1.0}),
                (
                    "documentation",
                    "Structure and clarity",
                    50,
                    "Check that each paragraph has one job, that the text is within the word "
                    "limit and that sentences are precise.",
                    {"judge": 0.8, "static": 0.2},
                ),
            ]
        else:
            rows = [
                (
                    "correctness",
                    "Correctness",
                    50,
                    brief.correctness,
                    {"execution": 0.6, "judge": 0.3, "static": 0.1},
                ),
                (
                    "quality",
                    "Code quality",
                    25,
                    "Judge names, structure and unnecessary complexity as a reviewer would.",
                    {"judge": 0.6, "static": 0.4},
                ),
                (
                    "documentation",
                    "Documentation",
                    25,
                    "Judge whether the README explains the design and its trade-offs. A title "
                    "or a list of commands is not enough.",
                    {"judge": 0.6, "rule": 0.25, "static": 0.15},
                ),
            ]
        for order, (key, title, weight, prompt, modalities) in enumerate(rows):
            criterion = Criterion.objects.create(
                tenant=tenant,
                rubric=rubric,
                key=key,
                title=title,
                description=prompt,
                judge_prompt=prompt,
                weight=weight,
                order=order,
                is_critical=key == "correctness",
                modality_weights=modalities,
                score_anchors=[
                    {"score": weight, "rationale": "Meets every requirement."},
                    {"score": weight * 0.6, "rationale": "Mostly right, with a clear gap."},
                    {"score": weight * 0.2, "rationale": "Misses the main requirement."},
                ],
            )
            Check.objects.create(
                tenant=tenant,
                criterion=criterion,
                key="review",
                title="Judge review",
                check_type=Check.CheckType.JUDGE,
            )
        rubric.refresh_fingerprint()
        return rubric

    def _suite(self, tenant, assignment, brief) -> None:
        suite = TestSuite.objects.create(
            tenant=tenant,
            assignment=assignment,
            slug=brief.slug,
            title=f"{brief.title} tests",
            description="Runs the submission and compares its output with the brief.",
            criterion_key="correctness",
            timeout_s=120,
        )
        for order, (key, title, command, expected, points) in enumerate(brief.cases):
            TestCase.objects.create(
                tenant=tenant,
                suite=suite,
                key=key,
                title=title,
                command=command,
                expectation=Expectation.STDOUT_EQUALS,
                expected=expected,
                points=points,
                order=order,
            )

    def _configure(self, tenant, *, executes: bool) -> None:
        provider = settings.GRADELLM["SANDBOX_PROVIDER"] if executes else "none"
        payload = {
            "grading": {"judge_mode": "educational", "step_timeout_s": 600},
            "judges": {
                "panel": self.judges,
                "max_panel_size": max(5, len(self.judges)),
                "parallelism": 2,
            },
            "sandbox": {"provider": provider, "allow_unisolated": provider == "local"},
            "policy": {
                "late": {"grace_hours": 6, "penalty_per_day": 0.05, "max_penalty_ratio": 0.3},
                "resubmission": {"max_attempts": 5, "cooldown_minutes": 10},
                "integrity": {"action": "flag"},
            },
            "console": {"workspace_title": WORKSPACE[1], "accent": "teal"},
        }
        save_configuration(
            tenant,
            payload,
            actor=self.staff["admin"],
            reason=(
                "Run the prepared submissions against their test suites"
                if executes
                else "Course settings for the autumn term"
            ),
        )

    @staticmethod
    def _verdicts(run) -> int:
        """Return the smallest number of judge verdicts on any criterion."""
        judges = {pk: set() for pk in run.rubric.criteria.values_list("pk", flat=True)}
        for criterion, judge in (
            Evidence.objects.filter(run=run)
            .judgments()
            .values_list("criterion", "value__judge")
        ):
            if criterion in judges:
                judges[criterion].add(judge)
        return min(map(len, judges.values()), default=0)

    def _finished(self, submission, wanted: int) -> bool:
        return any(
            self._verdicts(run) >= wanted
            for run in submission.runs.filter(
                status__in=(RunStatus.COMPLETED, RunStatus.NEEDS_REVIEW)
            )
        )

    def _grade(self, tenant, options) -> int:
        deadline = time.monotonic() + options["budget_minutes"] * 60
        wanted = min(options["min_verdicts"], len(self.judges))
        pending = [
            submission
            for submission in Submission.objects.filter(tenant=tenant).order_by("submitted_at")
            if not self._finished(submission, wanted)
        ]

        def grade(submission) -> bool:
            if time.monotonic() > deadline:
                return False
            started = time.monotonic()
            run = run_evaluation(
                create_run(submission=submission, triggered_by=self.staff["shirin.rahmani"])
            )
            verdicts = self._verdicts(run)
            result = Grade.objects.filter(run=run).first()
            points = f"{result.total_points:.1f}" if result else "no grade"
            self.stdout.write(f"{submission}: {run.status}, {points}, {verdicts} judges")
            if verdicts >= wanted:
                submission.runs.exclude(pk=run.pk).delete()
            time.sleep(max(0, options["pause"] - (time.monotonic() - started)))
            return verdicts >= wanted

        def grade_in_thread(submission) -> bool:
            try:
                return grade(submission)
            except Exception as exc:
                self.stderr.write(f"{submission}: {type(exc).__name__}: {exc}")
                return False
            finally:
                connections.close_all()

        if options["parallel"] == 1:
            return len(pending) - sum(map(grade, pending))
        with ThreadPoolExecutor(options["parallel"]) as pool:
            return len(pending) - sum(pool.map(grade_in_thread, pending))

    def _review(self, tenant) -> None:
        if Scoreboard.objects.filter(tenant=tenant).exists():
            return
        instructor = self.staff["shirin.rahmani"]
        grader = self.staff["negar.sadeghi"]
        runs = list(
            EvaluationRun.objects.filter(tenant=tenant, grade__isnull=False)
            .select_related("submission__learner", "submission__assignment", "rubric", "grade")
            .order_by("submission__submitted_at")
        )
        disputed = {(name, assignment) for name, assignment, *_ in REGRADES}
        for run in runs:
            key = (run.submission.learner.display_name, run.submission.assignment.slug)
            if run.submission.assignment.slug == BRIEFS[-1].slug and key not in disputed:
                continue
            if run.grade.released_at is None:
                review.release(
                    run=run,
                    actor=grader if run.grade.needs_human_review else instructor,
                    reason="Read the evidence and the judges' comments. The grade is fair.",
                )

        with transaction.atomic():
            board = Scoreboard.objects.create(
                tenant=tenant,
                slug="programming-fundamentals",
                title="Programming Fundamentals, autumn 1405",
                description="Best released attempt on each assignment.",
                visibility=Visibility.LINK,
                naming=Naming.DISPLAY_NAME,
                include_held=True,
                created_by=instructor,
            )
            board.assignments.set(Assignment.objects.filter(tenant=tenant))
            anonymous = Scoreboard.objects.create(
                tenant=tenant,
                slug="metro-challenge",
                title="Tehran Metro challenge",
                description="Positions only, without names.",
                visibility=Visibility.PARTICIPANTS,
                naming=Naming.ANONYMOUS,
                include_held=True,
                created_by=instructor,
            )
            anonymous.assignments.set(
                Assignment.objects.filter(tenant=tenant, slug="tehran-metro")
            )
            for learner in Learner.objects.filter(tenant=tenant):
                ParticipantLink.objects.create(tenant=tenant, learner=learner, scoreboard=board)
            for name, assignment, criterion, reason, answer in REGRADES:
                run = next(
                    r
                    for r in runs
                    if r.submission.learner.display_name == name
                    and r.submission.assignment.slug == assignment
                )
                request = RegradeRequest(
                    tenant=tenant,
                    learner=run.submission.learner,
                    run=run,
                    criterion_key=criterion,
                    reason=reason,
                )
                if answer:
                    request.status, request.resolution_note = answer
                    request.resolved_at = timezone.now()
                    request.resolved_by = grader
                request.save()
