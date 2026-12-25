from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field

from django.core.cache import cache
from django.db.models import F, Prefetch, Q, prefetch_related_objects
from django.utils import timezone

from gradellm.boards.models import Naming, ParticipantLink, Ranking, Scoreboard, Visibility
from gradellm.core.enums import RunStatus

CACHE_PREFIX = "gradellm.board"


@dataclass(slots=True)
class Row:
    position: int
    label: str
    learner_id: str
    points: float
    max_points: float
    percentage: float
    letter: str
    attempts: int
    at: str
    run_id: str = ""
    is_you: bool = False

    @property
    def as_dict(self) -> dict:
        return {
            "position": self.position,
            "label": self.label,
            "points": round(self.points, 2),
            "max_points": round(self.max_points, 2),
            "percentage": round(self.percentage, 2),
            "letter": self.letter,
            "attempts": self.attempts,
            "at": self.at,
            "is_you": self.is_you,
        }


@dataclass(slots=True)
class Standings:
    board: dict
    rows: list[Row] = field(default_factory=list)
    entrants: int = 0
    generated_at: str = ""
    frozen: bool = False

    def as_dict(self, *, you: str = "") -> dict:
        return {
            "board": self.board,
            "entrants": self.entrants,
            "generated_at": self.generated_at,
            "frozen": self.frozen,
            "rows": [
                {**row.as_dict, "is_you": bool(you) and row.learner_id == you}
                for row in self.rows
            ],
        }


def _label(board: Scoreboard, learner, link_handles: dict[str, str], position: int) -> str:
    if board.naming == Naming.ANONYMOUS:
        return f"Entrant {position}"
    if board.naming == Naming.HANDLE:
        handle = link_handles.get(str(learner.id))
        if handle:
            return handle
        digest = hashlib.blake2b(str(learner.id).encode(), digest_size=3).hexdigest()
        return f"entrant-{digest}"
    return learner.display_name


def _grades_for(board: Scoreboard, *, shared: bool = False):
    from gradellm.scoring.models import Grade

    grades = Grade.objects.filter(
        tenant_id=board.tenant_id,
        run__tenant_id=board.tenant_id,
        run__submission__tenant_id=board.tenant_id,
        run__submission__assignment__tenant_id=board.tenant_id,
        run__submission__learner__tenant_id=board.tenant_id,
    ).select_related("run__submission__learner", "run__submission__assignment")

    assignments = list(board.assignments.values_list("id", flat=True))
    if assignments:
        grades = grades.filter(run__submission__assignment_id__in=assignments)

    if shared or board.released_only:
        grades = grades.filter(released_at__isnull=False)
    if not board.include_held:
        grades = grades.exclude(run__status=RunStatus.NEEDS_REVIEW)
    if board.hide_flagged:
        from gradellm.integrity.models import FlagState

        grades = grades.exclude(
            run__review_flags__state=FlagState.OPEN, run__review_flags__blocks_release=True
        )

    cutoff = board.cutoff
    if cutoff is not None:
        grades = grades.filter(Q(released_at__lte=cutoff) | Q(run__created_at__lte=cutoff))

    return grades.filter(run__submission__learner__isnull=False).order_by("-created_at")


def compute(board: Scoreboard, *, shared: bool = False) -> Standings:
    from gradellm.boards.models import ParticipantLink

    handles = dict(
        ParticipantLink.objects.filter(
            scoreboard=board,
            tenant_id=board.tenant_id,
            learner__tenant_id=board.tenant_id,
        )
        .exclude(handle="")
        .values_list("learner_id", "handle")
    )
    handles = {str(key): value for key, value in handles.items()}

    best: dict[str, dict] = {}
    for grade in _grades_for(board, shared=shared):
        learner = grade.run.submission.learner
        key = str(learner.id)
        entry = best.setdefault(
            key, {"learner": learner, "attempts": 0, "grade": None, "at": None}
        )
        entry["attempts"] += 1

        current = entry["grade"]
        if current is None:
            take = True
        elif board.ranking == Ranking.LATEST:
            take = grade.run.created_at > entry["at"]
        elif board.ranking == Ranking.PERCENTAGE:
            take = grade.percentage > current.percentage
        else:
            take = grade.total_points > current.total_points
        if take:
            entry["grade"] = grade
            entry["at"] = grade.run.created_at

    def sort_key(entry: dict) -> tuple:
        grade = entry["grade"]
        primary = (
            grade.percentage if board.ranking == Ranking.PERCENTAGE else grade.total_points
        )
        return (-primary, entry["at"])

    ordered = sorted(best.values(), key=sort_key)[: board.limit]

    rows: list[Row] = []
    for index, entry in enumerate(ordered, start=1):
        grade = entry["grade"]
        rows.append(
            Row(
                position=index,
                label=_label(board, entry["learner"], handles, index),
                learner_id=str(entry["learner"].id),
                points=grade.total_points,
                max_points=grade.max_points,
                percentage=grade.percentage,
                letter=grade.letter,
                attempts=entry["attempts"],
                at=entry["at"].isoformat(),
                run_id=str(grade.run_id),
            )
        )

    return Standings(
        board={
            "slug": board.slug,
            "title": board.title,
            "description": board.description,
            "ranking": board.ranking,
            "naming": board.naming,
            "refresh_seconds": board.refresh_seconds,
            "is_open": board.is_open,
            "opens_at": board.opens_at.isoformat() if board.opens_at else None,
            "closes_at": board.closes_at.isoformat() if board.closes_at else None,
            "frozen_at": board.frozen_at.isoformat() if board.frozen_at else None,
        },
        rows=rows,
        entrants=len(best),
        generated_at=timezone.now().isoformat(),
        frozen=board.is_frozen,
    )


def _key(board: Scoreboard, shared: bool) -> str:
    audience = "shared" if shared else "workspace"
    return f"{CACHE_PREFIX}:{board.id}:{board.updated_at.timestamp()}:{audience}"


def _still_visible(board: Scoreboard, cached: dict) -> bool:
    runs = [row["run_id"] for row in cached["rows"]]
    if not runs:
        return True
    return _grades_for(board, shared=True).filter(run_id__in=runs).count() == len(runs)


def standings(board: Scoreboard, *, fresh: bool = False, shared: bool = False) -> Standings:
    key = _key(board, shared)
    if not fresh:
        cached = cache.get(key)
        if cached is not None and (not shared or _still_visible(board, cached)):
            return Standings(
                board=cached["board"],
                rows=[Row(**row) for row in cached["rows"]],
                entrants=cached["entrants"],
                generated_at=cached["generated_at"],
                frozen=cached["frozen"],
            )

    computed = compute(board, shared=shared)
    cache.set(
        key,
        {
            "board": computed.board,
            "rows": [asdict(row) for row in computed.rows],
            "entrants": computed.entrants,
            "generated_at": computed.generated_at,
            "frozen": computed.frozen,
        },
        timeout=max(5, min(board.refresh_seconds, 300)),
    )
    return computed


def invalidate(board: Scoreboard) -> None:
    cache.delete_many([_key(board, True), _key(board, False)])


def usable_link(token: str) -> ParticipantLink | None:
    link = (
        ParticipantLink.objects.select_related("tenant", "learner", "scoreboard")
        .filter(
            Q(scoreboard__isnull=True) | Q(scoreboard__tenant_id=F("tenant_id")),
            token=token,
            tenant__is_active=True,
            learner__tenant_id=F("tenant_id"),
        )
        .first()
    )
    return link if link is not None and link.is_usable else None


def dashboard(link) -> dict:
    from gradellm.analytics.services import learner_portfolio
    from gradellm.evaluation.models import EvaluationRun
    from gradellm.feedback.models import FeedbackItem

    learner = link.learner
    runs = (
        EvaluationRun.objects.filter(
            tenant_id=link.tenant_id, submission__learner=learner, grade__isnull=False
        )
        .select_related("grade", "submission__assignment", "report")
        .order_by("-created_at")[:25]
    )

    visible = [run for run in runs if run.grade.released_at is not None]
    with_reports = [
        run for run in visible if getattr(run, "report", None) and run.report.released_at
    ]
    prefetch_related_objects(
        with_reports,
        Prefetch(
            "feedback",
            queryset=FeedbackItem.objects.filter(tenant_id=link.tenant_id)
            .select_related("criterion")
            .order_by("-importance", "criterion__order", "pk")[:12],
            to_attr="published_feedback",
        ),
    )

    attempts = []
    for run in visible:
        attempts.append(
            {
                "run_id": str(run.id),
                "assignment": run.submission.assignment.title,
                "at": run.created_at.isoformat(),
                "points": run.grade.total_points,
                "max_points": run.grade.max_points,
                "percentage": run.grade.percentage,
                "letter": run.grade.letter,
                "passed": run.grade.passed,
                "summary": run.report.summary if hasattr(run, "published_feedback") else "",
                "feedback": [
                    {
                        "criterion": item.criterion.key if item.criterion else "",
                        "title": item.criterion.title
                        if item.criterion
                        else item.get_sentiment_display(),
                        "body": item.body,
                        "kind": item.sentiment,
                    }
                    for item in getattr(run, "published_feedback", [])
                ],
            }
        )

    portfolio = learner_portfolio(learner, released_only=True)
    payload = {
        "you": {
            "name": link.handle or learner.display_name,
            "handle": link.handle,
        },
        "attempts": attempts,
        "pending": len(runs) - len(visible),
        "skills": portfolio["skills"],
        "improving": portfolio["improving"],
        "weakest": portfolio["weakest"],
        "standing": None,
    }

    if (
        link.scoreboard_id
        and link.scoreboard.visibility in (Visibility.LINK, Visibility.PARTICIPANTS)
        and link.scoreboard.is_open
    ):
        table = standings(link.scoreboard, shared=True)
        mine = next(
            (row for row in table.rows if row.learner_id == str(learner.id)),
            None,
        )
        payload["standing"] = {
            "board": table.board,
            "entrants": table.entrants,
            "frozen": table.frozen,
            "position": mine.position if mine else None,
            "points": round(mine.points, 2) if mine else None,
            "nearby": [
                {**row.as_dict, "is_you": row.learner_id == str(learner.id)}
                for row in table.rows
                if mine and abs(row.position - mine.position) <= 2
            ],
        }

    return payload
