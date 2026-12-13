from __future__ import annotations

import csv
import io
import json
import math

from django.conf import settings
from django.core.files.storage import default_storage
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Prefetch, Q
from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied, Throttled, ValidationError
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView
from storages.backends.s3 import S3Storage

from gradellm import actions
from gradellm.api.permissions import HasTenant
from gradellm.boards.models import Naming, Ranking, Scoreboard, Visibility
from gradellm.core.enums import RunStatus, SourceKind
from gradellm.core.exceptions import ConfigurationError
from gradellm.core.hashing import hash_bytes
from gradellm.detection.engine import detect_asset, infer_submission_profile
from gradellm.exports.pdf import H1, Column, Document, DocumentMeta
from gradellm.rubrics.models import Rubric
from gradellm.scoring.models import CriterionScore, Grade
from gradellm.submissions.models import Asset, Assignment, Learner, Submission
from gradellm.submissions.services import next_attempt, should_ignore
from gradellm.submissions.source_access import (
    SOURCE_PERMISSIONS,
    anonymous_grading,
    contains_controls,
    credential_path,
    supports_text_preview,
)
from gradellm.submissions.storage import write_asset_bytes
from gradellm.tenancy import quotas
from gradellm.tenancy.models import Tenant
from gradellm.tenancy.resolution import has_permission
from gradellm.tenancy.services import record_audit

MAX_BYTES = 1024 * 1024
MAX_ROWS = 200
MAX_FILES = 16
MAX_TEXT = 120 * 1024
READ = {
    "learners": ("submission.read",),
    "assignments": ("rubric.read",),
    "submissions": ("submission.read",),
    "grades": ("run.read", "submission.read"),
    "reports": ("run.read", "submission.read"),
    "scoreboards": ("run.read",),
}
WRITE = {
    "learners": "submission.write",
    "assignments": "rubric.write",
    "submissions": "submission.write",
    "grades": "run.override",
    "scoreboards": "rubric.write",
}


def _authorize(request, dataset, *, write=False):
    if dataset not in READ or (write and dataset not in WRITE):
        raise NotFound("Unknown dataset or unsupported operation.")
    for permission in READ[dataset] + ((WRITE[dataset],) if write else ()):
        if not has_permission(request, permission):
            raise PermissionDenied(f"This transfer requires '{permission}'.")


def _unique_object(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError("Duplicate JSON field.")
        result[name] = value
    return result


def _parse(content, kind):
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Provide non-empty UTF-8 content.")
    if len(content.encode()) > MAX_BYTES:
        raise ValueError("Import at most 1 MiB at a time.")
    content = content.removeprefix("\ufeff")
    if kind == "json":
        rows = json.loads(content, object_pairs_hook=_unique_object)
        if not isinstance(rows, list):
            raise ValueError("JSON must be an array of records.")
    elif kind == "csv":
        reader = csv.reader(io.StringIO(content, newline=""), strict=True)
        headers = [key.strip() for key in next(reader, [])]
        if not headers or not all(headers) or len(set(headers)) != len(headers):
            raise ValueError("The CSV needs a header with distinct, non-empty column names.")
        rows = []
        for values in reader:
            if not values:
                continue
            if len(values) != len(headers):
                raise ValueError(f"Data row {len(rows) + 1} has the wrong number of columns.")
            rows.append(dict(zip(headers, values, strict=True)))
            if len(rows) > MAX_ROWS:
                break
    else:
        raise ValueError("Choose csv or json.")
    if not 1 <= len(rows) <= MAX_ROWS:
        raise ValueError(f"Provide 1 to {MAX_ROWS} rows.")
    return rows


class ImportRow(serializers.Serializer):
    def to_internal_value(self, data):
        if not isinstance(data, dict):
            raise ValidationError({"record": "Expected a record with named fields."})
        unexpected = data.keys() - self.fields.keys()
        if unexpected:
            raise ValidationError({"record": f"Unknown field: {min(unexpected)[:80]!r}."})
        for name, value in data.items():
            field = self.fields[name]
            if isinstance(field, serializers.FloatField) and isinstance(value, bool):
                raise ValidationError({name: "Enter a number."})
            if (
                isinstance(field, serializers.CharField | serializers.UUIDField)
                and value is not None
                and not isinstance(value, str)
            ):
                raise ValidationError({name: "Enter text."})
        return super().to_internal_value(
            {
                key: value
                for key, value in data.items()
                if self.fields[key].required or value not in (None, "")
            }
        )

    @property
    def tenant(self):
        return self.context["tenant"]

    def unique(self, field, value):
        seen = self.context["seen"]
        if value in seen:
            raise ValidationError({field: f"Duplicate of row {seen[value]}."})
        seen[value] = self.context["row"]


class LearnerRow(ImportRow):
    display_name = serializers.CharField(max_length=255)
    email = serializers.EmailField(max_length=254)

    def validate(self, data):
        self.unique("email", data["email"].casefold())
        if Learner.objects.filter(tenant=self.tenant, email__iexact=data["email"]).exists():
            raise ValidationError({"email": "A learner already uses this address."})
        self.label = data["display_name"]
        return data

    def create(self, validated_data):
        return Learner.objects.create(tenant=self.tenant, **validated_data)


class AssignmentRow(ImportRow):
    slug = serializers.SlugField(max_length=128)
    title = serializers.CharField(max_length=255)
    description = serializers.CharField(required=False, max_length=20_000)
    instructions = serializers.CharField(required=False, max_length=40_000)
    default_rubric = serializers.UUIDField(required=False)
    due_at = serializers.DateTimeField(required=False)
    late_penalty_per_day = serializers.FloatField(required=False, min_value=0, max_value=1)

    def validate(self, data):
        self.unique("slug", data["slug"])
        if Assignment.objects.filter(tenant=self.tenant, slug=data["slug"]).exists():
            raise ValidationError({"slug": "An assignment already uses this slug."})
        if not math.isfinite(data.get("late_penalty_per_day", 0)):
            raise ValidationError({"late_penalty_per_day": "Enter a number between 0 and 1."})
        if value := data.get("default_rubric"):
            rubric = Rubric.objects.filter(tenant=self.tenant, pk=value).first()
            if not rubric:
                raise ValidationError({"default_rubric": "Unknown rubric in this workspace."})
            data["default_rubric"] = rubric
        self.label = data["title"]
        return data

    def create(self, validated_data):
        return Assignment.objects.create(tenant=self.tenant, **validated_data)


class BoardRow(ImportRow):
    slug = serializers.SlugField(max_length=64)
    title = serializers.CharField(max_length=255)
    description = serializers.CharField(required=False, max_length=20_000)
    assignments = serializers.JSONField()
    naming = serializers.ChoiceField(choices=Naming.choices, required=False)
    ranking = serializers.ChoiceField(choices=Ranking.choices, required=False)

    def validate_assignments(self, value):
        if isinstance(value, str):
            value = [part.strip() for part in value.split(";")]
        if (
            not isinstance(value, list)
            or not 1 <= len(value) <= 64
            or not all(isinstance(item, str) and 0 < len(item) <= 128 for item in value)
            or len(set(value)) != len(value)
        ):
            raise ValidationError("Provide 1 to 64 distinct assignment slugs.")
        found = list(Assignment.objects.filter(tenant=self.tenant, slug__in=value))
        if len(found) != len(value):
            raise ValidationError("Each assignment must exist in this workspace.")
        return found

    def validate(self, data):
        self.unique("slug", data["slug"])
        if Scoreboard.objects.filter(tenant=self.tenant, slug=data["slug"]).exists():
            raise ValidationError({"slug": "A scoreboard already uses this slug."})
        self.label = data["title"] + " · private"
        return data

    def create(self, validated_data):
        assignments = validated_data.pop("assignments")
        actor = self.context["actor"]
        board = Scoreboard.objects.create(
            tenant=self.tenant,
            visibility=Visibility.PRIVATE,
            created_by=actor if actor.pk else None,
            **validated_data,
        )
        board.assignments.set(assignments)
        return board


def _files(files):
    if isinstance(files, str):
        try:
            files = json.loads(files, object_pairs_hook=_unique_object)
        except (ValueError, RecursionError) as exc:
            raise ValidationError({"files": "Use an array of JSON path/text objects."}) from exc
    limit = min(MAX_FILES, settings.GRADELLM["MAX_ASSETS_PER_SUBMISSION"])
    if not isinstance(files, list) or not 1 <= len(files) <= limit:
        raise ValidationError({"files": f"Provide 1 to {limit} inline text files."})
    seen = set()
    for index, item in enumerate(files, 1):
        if not isinstance(item, dict) or item.keys() != {"path", "text"}:
            raise ValidationError({"files": f"File {index} needs only path and text."})
        path, text = item["path"], item["text"]
        if (
            not isinstance(path, str)
            or len(path) > 512
            or "\\" in path
            or ":" in path
            or not path.isprintable()
            or should_ignore(path)
            or any(
                part in ("", ".", "..") or part != part.strip() or len(part.encode()) > 255
                for part in path.split("/")
            )
            or path.lower().endswith((".zip", ".tar", ".tgz", ".gz", ".7z", ".rar"))
        ):
            raise ValidationError({"files": f"File {index} needs a safe relative text path."})
        key = path.casefold()
        if any(
            key == other or key.startswith(other + "/") or other.startswith(key + "/")
            for other in seen
        ):
            raise ValidationError({"files": f"File {index} conflicts with another path."})
        seen.add(key)
        if (
            not isinstance(text, str)
            or not text
            or "\x00" in text
            or len(text.encode()) > min(MAX_TEXT, settings.GRADELLM["MAX_ASSET_BYTES"])
        ):
            raise ValidationError(
                {"files": f"File {index} must be non-empty UTF-8 text up to 120 KiB."}
            )
    return files


class SubmissionRow(ImportRow):
    assignment = serializers.SlugField(max_length=128)
    learner_email = serializers.EmailField(max_length=254)
    external_ref = serializers.CharField(max_length=255)
    text = serializers.CharField(required=False, trim_whitespace=False)
    files = serializers.JSONField(required=False)

    def validate(self, data):
        self.unique("external_ref", data["external_ref"])
        if Submission.objects.filter(
            tenant=self.tenant, external_ref=data["external_ref"]
        ).exists():
            raise ValidationError(
                {"external_ref": "This reference has already been submitted."}
            )
        if ("text" in data) == ("files" in data):
            raise ValidationError({"files": "Supply either text or files."})
        if "text" in data:
            data["files"] = [{"path": "answer.txt", "text": data.pop("text")}]
        data["files"] = _files(data["files"])
        assignment = Assignment.objects.filter(
            tenant=self.tenant, slug=data["assignment"]
        ).first()
        if not assignment:
            raise ValidationError({"assignment": "Unknown assignment in this workspace."})
        matches = Learner.objects.filter(
            tenant=self.tenant, email__iexact=data.pop("learner_email")
        )
        learners = list(matches[:2])
        if len(learners) != 1:
            raise ValidationError(
                {"learner_email": "Expected a single matching learner in this workspace."}
            )
        data.update(assignment=assignment, learner=learners[0])
        self.label = (
            f"{learners[0].display_name} · {assignment.slug} · {len(data['files'])} file(s)"
        )
        return data

    def create(self, validated_data):
        files = validated_data.pop("files")
        learner = validated_data["learner"]
        Learner.objects.select_for_update().get(tenant=self.tenant, pk=learner.pk)
        submission = Submission.objects.create(
            tenant=self.tenant,
            **validated_data,
            source=SourceKind.API,
            submitted_at=timezone.now(),
            attempt=next_attempt(
                tenant=self.tenant, assignment=validated_data["assignment"], learner=learner
            ),
            metadata={"profile": infer_submission_profile([file["path"] for file in files])},
        )
        assets = []
        for file in files:
            path, text = file["path"], file["text"]
            raw = text.encode()
            info = detect_asset(path=path, data=raw, text=text)
            if isinstance(default_storage, S3Storage):
                digest, key = write_asset_bytes(
                    raw, tenant_slug=self.tenant.slug, filename=path.rsplit("/", 1)[-1]
                )
            else:
                digest, key = hash_bytes(raw), ""
            assets.append(
                Asset(
                    tenant=self.tenant,
                    submission=submission,
                    path=path,
                    kind=info.kind,
                    language=info.language,
                    mime_type=info.mime_type,
                    text_content=text,
                    size_bytes=len(raw),
                    content_hash=digest,
                    storage_key=key,
                    detected={**info.metadata, "detection_confidence": info.confidence},
                )
            )
        Asset.objects.bulk_create(assets)
        return submission


class GradeRow(ImportRow):
    run_id = serializers.UUIDField()
    criterion = serializers.CharField(max_length=128)
    points = serializers.FloatField(min_value=0)
    reason = serializers.CharField(min_length=actions.MIN_REASON_LENGTH, max_length=2000)
    original_points = serializers.FloatField(required=False)
    assignment = serializers.SlugField(required=False, max_length=128)
    learner_email = serializers.CharField(required=False, max_length=254)
    max_points = serializers.FloatField(required=False)
    released_at = serializers.CharField(required=False)

    def validate(self, data):
        self.unique("criterion", (data["run_id"], data["criterion"]))
        scores = CriterionScore.objects.filter(
            tenant=self.tenant,
            run__tenant=self.tenant,
            run__submission__tenant=self.tenant,
            run__rubric__tenant=self.tenant,
            run__submission__assignment__tenant=self.tenant,
            run__status__in=[RunStatus.COMPLETED, RunStatus.NEEDS_REVIEW],
            run_id=data["run_id"],
            criterion__key=data["criterion"],
            criterion__tenant=self.tenant,
            criterion__rubric_id=F("run__rubric_id"),
        ).select_related("run__rubric", "criterion")
        grades = Grade.objects.filter(
            tenant=self.tenant, run_id=data["run_id"], released_at=None
        )
        if self.context["apply"]:
            grades = grades.select_for_update()
            scores = scores.select_for_update(of=("self", "run"))
        score = scores.first() if grades.exists() else None
        if data.get("released_at") or not score:
            raise ValidationError(
                {
                    "run_id": "Choose a scored criterion on a finished, unreleased run in this workspace."
                }
            )
        if score.excluded_from_grade:
            raise ValidationError(
                {"criterion": "This optional criterion was excluded from the grade."}
            )
        if "assignment" in data and score.run.submission.assignment.slug != data["assignment"]:
            raise ValidationError({"assignment": "This assignment does not match the run."})
        if (
            "learner_email" in data
            and not Learner.objects.filter(
                tenant=self.tenant,
                pk=score.run.submission.learner_id,
                email__iexact=data["learner_email"],
            ).exists()
        ):
            raise ValidationError({"learner_email": "This learner does not match the run."})
        if data.get("max_points", score.max_points) != score.max_points:
            raise ValidationError(
                {"max_points": "The maximum score does not match the criterion."}
            )
        if not math.isfinite(data["points"]) or data["points"] > score.max_points:
            raise ValidationError(
                {"points": f"Use a value between 0 and {score.max_points:g}."}
            )
        if data.get("original_points", score.points) != score.points:
            raise ValidationError(
                {"original_points": "The current score has changed. Export fresh scores."}
            )
        if data["points"] == score.points:
            raise ValidationError({"points": "This score is unchanged. Remove this row."})
        self.label = (
            f"{score.run_id} · {score.criterion.key} · {score.points:g} → {data['points']:g}"
        )
        data["run"] = score.run
        return data

    def create(self, validated_data):
        return actions.override(
            run=validated_data["run"],
            actor=self.context["actor"],
            criterion_key=validated_data["criterion"],
            points=validated_data["points"],
            reason=validated_data["reason"],
            use_for_calibration=False,
        )


IMPORTERS = {
    "learners": LearnerRow,
    "assignments": AssignmentRow,
    "scoreboards": BoardRow,
    "submissions": SubmissionRow,
    "grades": GradeRow,
}


def _result(count, rows, errors, applied=0):
    response = Response(
        {
            "valid": not errors,
            "count": count,
            "rows": rows,
            "errors": errors,
            "applied": applied,
        }
    )
    response["Cache-Control"] = "private, no-store"
    return response


def _failure(message, *, row=0, count=0):
    return _result(count, [], [{"row": row, "field": "record", "message": message}])


class TransferInput(serializers.Serializer):
    format = serializers.ChoiceField(choices=("csv", "json"))
    content = serializers.CharField(trim_whitespace=False, max_length=MAX_BYTES)
    apply = serializers.BooleanField(default=False)


class TransferResult(serializers.Serializer):
    valid = serializers.BooleanField()
    count = serializers.IntegerField()
    applied = serializers.IntegerField()
    rows = serializers.ListField(child=serializers.DictField())
    errors = serializers.ListField(child=serializers.DictField())


class TransferImportView(APIView):
    permission_classes = [HasTenant]
    parser_classes = [JSONParser]

    @extend_schema(
        request=TransferInput,
        responses={200: TransferResult},
        parameters=[OpenApiParameter("dataset", str, OpenApiParameter.PATH, enum=list(WRITE))],
        description="Validate a UTF-8 CSV or JSON dataset. Set apply to true to recheck and commit all rows together.",
    )
    def post(self, request, dataset):
        _authorize(request, dataset, write=True)
        if int(request.META.get("CONTENT_LENGTH") or 0) > 3 * MAX_BYTES:
            return _failure("Import at most 1 MiB of data at a time.")
        body = request.data
        if not isinstance(body, dict) or body.keys() - {"apply", "format", "content"}:
            return _failure("Send a JSON object with format, content and apply.")
        apply = body.get("apply", False)
        if not isinstance(apply, bool):
            return _failure("Use true or false for apply.")
        try:
            data = _parse(body.get("content"), body.get("format"))
        except (csv.Error, RecursionError, UnicodeError, json.JSONDecodeError):
            return _failure(
                "Invalid UTF-8, CSV quoting or JSON. Check the file and field sizes."
            )
        except ValueError as exc:
            return _failure(str(exc)[:180])

        current = 0
        try:
            with transaction.atomic():
                if apply:
                    tenants = Tenant.objects.select_for_update(no_key=dataset == "grades")
                    tenants.only("id").get(pk=request.tenant.pk)
                seen, rows, errors, plans = {}, [], [], []
                for number, raw in enumerate(data, 1):
                    row = IMPORTERS[dataset](
                        data=raw,
                        context={
                            "row": number,
                            "seen": seen,
                            "apply": apply,
                            "tenant": request.tenant,
                            "actor": request.user,
                        },
                    )
                    if not row.is_valid():
                        for field, messages in row.errors.items():
                            message = messages[0] if isinstance(messages, list) else messages
                            errors.append(
                                {"row": number, "field": field, "message": str(message)}
                            )
                        continue
                    plans.append(row)
                    rows.append({"row": number, "label": row.label})

                if errors or not apply:
                    return _result(len(data), rows, errors)
                if dataset == "submissions":
                    quota = quotas.check_rate(request.tenant, "submissions", cost=len(data))
                    if not quota.allowed:
                        raise Throttled(wait=quota.retry_after, detail=quota.reason)
                for current, plan in enumerate(plans, 1):
                    record = plan.save()
                    rows[current - 1]["id"] = str(record.pk)
                record_audit(
                    tenant=request.tenant,
                    actor=request.user,
                    action="transfer.imported",
                    payload={
                        "dataset": dataset,
                        "count": len(data),
                        "ids": [row["id"] for row in rows],
                    },
                )
        except ConfigurationError:
            return _failure(
                "Could not store the submission file. Check storage and file names. No rows were saved.",
                row=current,
                count=len(data),
            )
        except (IntegrityError, actions.ActionRefused, Learner.DoesNotExist):
            return _failure(
                "A record changed or conflicts with this import. Preview again. No rows were saved.",
                row=current,
                count=len(data),
            )
        except (UnicodeError, RecursionError, OverflowError):
            return _failure(
                "Invalid text or numeric value. No rows were saved.", count=len(data)
            )
        return _result(len(data), rows, [], applied=len(data))


COLUMNS = {
    "learners": ("display_name", "email"),
    "assignments": (
        "slug",
        "title",
        "description",
        "instructions",
        "default_rubric",
        "due_at",
        "late_penalty_per_day",
    ),
    "submissions": (
        "assignment",
        "learner_email",
        "external_ref",
        "submitted_at",
        "attempt",
        "file_count",
        "files",
    ),
    "grades": (
        "run_id",
        "criterion",
        "points",
        "reason",
        "original_points",
        "max_points",
        "assignment",
        "learner_email",
        "released_at",
    ),
    "scoreboards": ("slug", "title", "description", "assignments", "ranking", "naming"),
    "reports": (
        "run_id",
        "assignment",
        "learner_email",
        "status",
        "total_points",
        "max_points",
        "percentage",
        "letter",
        "released_at",
    ),
}

PRINT = {
    "learners": ("display_name", "email"),
    "assignments": ("title", "slug", "due_at"),
    "submissions": ("assignment", "learner_email", "submitted_at", "attempt", "file_count"),
    "grades": ("assignment", "learner_email", "criterion", "points", "max_points", "run_id"),
    "scoreboards": ("title", "slug", "assignments", "ranking", "naming"),
    "reports": (
        "assignment",
        "learner_email",
        "total_points",
        "max_points",
        "percentage",
        "released_at",
    ),
}


def _iso(value):
    return value.isoformat() if value else ""


def _inline_text(asset):
    if credential_path(asset.path) or not supports_text_preview(asset):
        return None
    text = asset.text_content
    if not text or contains_controls(text):
        return None
    if asset.content_hash and hash_bytes(text.encode()) != asset.content_hash:
        return None
    return text


def _records(tenant, dataset, assignment, *, pdf=False, include_source=False):
    if dataset == "learners":
        yield from (
            Learner.objects.filter(tenant=tenant)
            .order_by("display_name", "id")
            .values("display_name", "email")
            .iterator()
        )
    elif dataset == "assignments":
        assignments = (
            Assignment.objects.filter(tenant=tenant)
            .filter(Q(default_rubric=None) | Q(default_rubric__tenant=tenant))
            .order_by("slug")
        )
        for item in assignments.iterator(chunk_size=25):
            yield {
                "slug": item.slug,
                "title": item.title,
                "description": item.description,
                "instructions": item.instructions,
                "default_rubric": str(item.default_rubric_id or ""),
                "due_at": _iso(item.due_at),
                "late_penalty_per_day": item.late_penalty_per_day,
            }
    elif dataset == "scoreboards":
        boards = (
            Scoreboard.objects.filter(tenant=tenant)
            .order_by("slug")
            .prefetch_related(
                Prefetch(
                    "assignments",
                    queryset=Assignment.objects.filter(tenant=tenant)
                    .only("slug")
                    .order_by("slug")[:65],
                    to_attr="selected",
                )
            )
        )
        for board in boards.iterator(chunk_size=25):
            if len(board.selected) > 64:
                raise ValidationError(
                    {"detail": "A scoreboard exceeds the transfer limit of 64 assignments."}
                )
            yield {
                "slug": board.slug,
                "title": board.title,
                "description": board.description,
                "assignments": [a.slug for a in board.selected],
                "ranking": board.ranking,
                "naming": board.naming,
            }
    else:
        submissions = Submission.objects.filter(
            tenant=tenant, assignment__tenant=tenant
        ).filter(Q(learner=None) | Q(learner__tenant=tenant))
        if assignment:
            submissions = submissions.filter(assignment=assignment)
        anonymous_by_assignment = {}

        def is_anonymous(sub):
            if sub.assignment_id not in anonymous_by_assignment:
                anonymous_by_assignment[sub.assignment_id] = anonymous_grading(
                    tenant, sub.assignment
                )
            return anonymous_by_assignment[sub.assignment_id]

        if dataset == "submissions":
            submissions = (
                submissions.select_related("assignment", "learner")
                .annotate(
                    file_count=Count("assets", filter=Q(assets__tenant=tenant)),
                )
                .order_by("-created_at", "id")
            )
            if not pdf:
                fields = ["submission_id", "path"]
                if include_source:
                    fields.extend(("kind", "mime_type", "text_content", "content_hash"))
                submissions = submissions.prefetch_related(
                    Prefetch(
                        "assets",
                        queryset=Asset.objects.filter(tenant=tenant)
                        .only(*fields)
                        .order_by("path", "id")[:MAX_FILES],
                        to_attr="inline_files",
                    )
                )
            for sub in submissions.iterator(chunk_size=4):
                anonymous = is_anonymous(sub)
                files = [] if anonymous or pdf else sub.inline_files
                yield {
                    "assignment": sub.assignment.slug,
                    "learner_email": sub.learner.email if sub.learner and not anonymous else "",
                    "external_ref": "" if anonymous else sub.external_ref,
                    "submitted_at": _iso(sub.submitted_at),
                    "attempt": sub.attempt,
                    "file_count": sub.file_count,
                    "files": [
                        {"path": a.path, "text": _inline_text(a) if include_source else None}
                        for a in files
                    ],
                }
            return
        model = Grade if dataset == "reports" else CriterionScore
        records = model.objects.filter(
            tenant=tenant,
            run__tenant=tenant,
            run__submission__in=submissions,
            run__rubric__tenant=tenant,
            run__grade__tenant=tenant,
        ).select_related(
            "run__submission__assignment", "run__submission__learner", "run__grade"
        )
        if dataset == "grades":
            records = records.filter(
                criterion__tenant=tenant, criterion__rubric=F("run__rubric")
            ).select_related("criterion")
        for item in records.order_by("-run__created_at", "run_id", "id").iterator(
            chunk_size=25
        ):
            sub = item.run.submission
            row = {
                "run_id": str(item.run_id),
                "assignment": sub.assignment.slug,
                "learner_email": (
                    sub.learner.email if sub.learner and not is_anonymous(sub) else ""
                ),
                "max_points": item.max_points,
                "released_at": _iso(item.run.grade.released_at),
            }
            if dataset == "grades":
                row.update(
                    criterion=item.criterion.key,
                    points=item.points,
                    reason="",
                    original_points=item.points,
                )
            else:
                row.update(
                    status=item.run.status,
                    total_points=item.total_points,
                    percentage=item.percentage,
                    letter=item.letter,
                )
            yield row


def _cell(value, *, csv_mode=False):
    if isinstance(value, list):
        if not value or isinstance(value[0], dict):
            return json.dumps(value, ensure_ascii=False)
        value = ";".join(value)
    if csv_mode and isinstance(value, str):
        check = value.lstrip().lstrip("\ufeff").lstrip()
        if value.startswith(("\t", "\r", "\n")) or check.startswith(
            ("=", "+", "-", "@", "＝", "＋", "－", "＠")
        ):
            return "'" + value
    return str(value)


def _pdf(tenant, dataset, rows):
    title = dataset.title() if dataset != "reports" else "Grade report"
    doc = Document(
        rtl=False, meta=DocumentMeta(title=title, author="GradeLLM", footer=tenant.name)
    )
    doc.heading(title, H1)
    doc.paragraph(f"{tenant.name} · {len(rows)} records · {timezone.now():%Y-%m-%d %H:%M %Z}")
    names = PRINT[dataset]
    numeric = {"percentage", "points", "total_points", "max_points", "attempt", "file_count"}
    weights = [
        0.75 if name in numeric else 1.45 if name == "learner_email" else 1.2 for name in names
    ]
    columns = [
        Column(
            name.replace("_", " ").capitalize(),
            doc.content_width * weight / sum(weights),
            numeric=name in numeric,
        )
        for name, weight in zip(names, weights, strict=True)
    ]
    doc.table(columns, [[_cell(row[name]) for name in names] for row in rows])
    return doc.render()


class TransferExportView(APIView):
    permission_classes = [HasTenant]

    @extend_schema(
        parameters=[
            OpenApiParameter("dataset", str, OpenApiParameter.PATH, enum=list(READ)),
            OpenApiParameter(
                "format_name", str, OpenApiParameter.PATH, enum=["csv", "json", "pdf"]
            ),
            OpenApiParameter(
                "assignment", description="Assignment slug for submissions, grades or reports."
            ),
        ],
        responses={
            (200, "text/csv"): OpenApiTypes.BINARY,
            (200, "application/json"): {"type": "array", "items": {"type": "object"}},
            (200, "application/pdf"): OpenApiTypes.BINARY,
        },
        description="Download a private workspace dataset as CSV, JSON or a printable PDF.",
    )
    def get(self, request, dataset, format_name):
        _authorize(request, dataset)
        types = {
            "json": "application/json",
            "csv": "text/csv; charset=utf-8",
            "pdf": "application/pdf",
        }
        if format_name not in types:
            raise NotFound("Choose csv, json or pdf.")
        assignment = None
        if slug := request.query_params.get("assignment"):
            if dataset not in {"submissions", "grades", "reports"}:
                raise ValidationError(
                    {"detail": "This dataset cannot be filtered by assignment."}
                )
            assignment = Assignment.objects.filter(tenant=request.tenant, slug=slug).first()
            if not assignment:
                raise NotFound("Assignment not found in this workspace.")

        pdf = format_name == "pdf"
        include_source = (
            dataset == "submissions"
            and not pdf
            and all(has_permission(request, name) for name in SOURCE_PERMISSIONS)
        )
        limit = 200 if pdf else 2000
        rows, size = [], 0
        for row in _records(
            request.tenant, dataset, assignment, pdf=pdf, include_source=include_source
        ):
            if len(rows) == limit:
                raise ValidationError(
                    {"detail": f"This export exceeds {limit} rows. Narrow the selection."}
                )
            size += len(json.dumps(row, ensure_ascii=False).encode())
            if size > 8 * MAX_BYTES:
                raise ValidationError(
                    {"detail": "This export exceeds 8 MiB. Narrow the selection."}
                )
            rows.append(row)
        if pdf:
            data = _pdf(request.tenant, dataset, rows)
        elif format_name == "csv":
            stream = io.StringIO(newline="")
            writer = csv.writer(stream, quoting=csv.QUOTE_ALL)
            writer.writerow(COLUMNS[dataset])
            writer.writerows(
                [_cell(row[name], csv_mode=True) for name in COLUMNS[dataset]] for row in rows
            )
            data = stream.getvalue().encode("utf-8")
        else:
            data = json.dumps(rows, ensure_ascii=False, allow_nan=False).encode()
        if len(data) > 8 * MAX_BYTES:
            raise ValidationError(
                {"detail": "This export exceeds 8 MiB. Narrow the selection."}
            )
        response = HttpResponse(data, content_type=types[format_name])
        response["Content-Disposition"] = (
            f'attachment; filename="gradellm-{dataset}.{format_name}"'
        )
        response["Cache-Control"] = "private, no-store"
        return response
