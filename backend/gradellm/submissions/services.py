from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass, field

import structlog
from django.conf import settings
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

import gradellm.detection.engine as detection
from gradellm.core.enums import AssetKind, SourceKind
from gradellm.core.exceptions import ConfigurationError, GradeLLMError
from gradellm.submissions.models import Asset, Assignment, Learner, Submission
from gradellm.submissions.storage import (
    INLINE_TEXT_LIMIT,
    decode_text,
    looks_binary,
    valid_asset_path,
    write_asset_bytes,
)

logger = structlog.get_logger(__name__)

IGNORED_PATTERNS = (
    "__MACOSX/",
    ".git/",
    ".svn/",
    "node_modules/",
    "__pycache__/",
    ".venv/",
    "venv/",
    ".idea/",
    ".vscode/",
    ".DS_Store",
    "Thumbs.db",
)

ARCHIVE_SUFFIXES = (".zip",)


class ResubmissionRefused(GradeLLMError):
    def __init__(self, reason: str, retry_after_s: int = 0):
        super().__init__(reason)
        self.retry_after_s = retry_after_s


@dataclass(slots=True)
class IncomingFile:
    path: str
    data: bytes
    metadata: dict = field(default_factory=dict)


def should_ignore(path: str) -> bool:
    *parents, name = path.replace("\\", "/").split("/")
    return name in IGNORED_PATTERNS or any(f"{part}/" in IGNORED_PATTERNS for part in parents)


def next_attempt(*, tenant, assignment, learner) -> int:
    latest = Submission.objects.filter(
        tenant=tenant, assignment=assignment, learner=learner
    ).aggregate(latest=Max("attempt"))["latest"]
    return (latest or 0) + 1


def _validate_file(item: IncomingFile) -> None:
    if not valid_asset_path(item.path):
        raise ConfigurationError("Each file needs a valid relative path.")
    if len(item.data) > settings.GRADELLM["MAX_ASSET_BYTES"]:
        raise ConfigurationError(f"{item.path} exceeds the per-file size limit.")


def _prepare_files(files: list[IncomingFile]) -> list[IncomingFile]:
    limit = settings.GRADELLM["MAX_ASSETS_PER_SUBMISSION"]
    if len(files) > limit:
        raise ConfigurationError(
            f"{len(files)} files exceeds the per-submission limit of {limit}"
        )
    for item in files:
        _validate_file(item)
    expanded = expand_archives(
        [item for item in files if not should_ignore(item.path)], strict=True
    )
    if not expanded:
        raise ConfigurationError("Provide at least one file outside ignored paths.")
    if len(expanded) > limit:
        raise ConfigurationError(
            f"{len(expanded)} files after unpacking exceeds the per-submission limit of {limit}"
        )
    paths = {item.path for item in expanded}
    if len(paths) != len(expanded):
        raise ConfigurationError("Each submitted file must have a unique path.")
    for item in expanded:
        _validate_file(item)
        if any(item.path[:i] in paths for i, char in enumerate(item.path) if char == "/"):
            raise ConfigurationError(f"{item.path} conflicts with another file path.")
    return expanded


@transaction.atomic
def ingest_submission(
    *,
    tenant,
    assignment: Assignment,
    files: list[IncomingFile],
    learner: Learner | None = None,
    source: str = SourceKind.UPLOAD,
    external_ref: str = "",
    submitted_at=None,
    metadata: dict | None = None,
    enforce_resubmission_policy: bool = False,
) -> Submission:
    if assignment.tenant_id != tenant.pk or (learner and learner.tenant_id != tenant.pk):
        raise ConfigurationError("Choose an assignment and learner in this workspace.")
    expanded = _prepare_files(files)

    if external_ref:
        Assignment.objects.select_for_update().only("id").get(tenant=tenant, pk=assignment.pk)

    if learner is not None:
        Learner.objects.select_for_update().only("id").get(tenant=tenant, pk=learner.pk)
        if enforce_resubmission_policy:
            from gradellm.configuration.policy import resubmission_decision

            decision = resubmission_decision(assignment=assignment, learner=learner)
            if not decision.allowed:
                raise ResubmissionRefused(decision.reason, decision.retry_after_s)

    submission = None
    if external_ref:
        submission = (
            Submission.objects.select_for_update()
            .filter(
                tenant=tenant, assignment=assignment, source=source, external_ref=external_ref
            )
            .order_by("-created_at", "-id")
            .first()
        )
        if submission is not None:
            if submission.learner_id != (learner.pk if learner else None):
                raise ConfigurationError("This reference belongs to a different learner.")
            if submission.runs.exists():
                submission = None

    attempt = next_attempt(tenant=tenant, assignment=assignment, learner=learner)
    if submission is None:
        submission = Submission.objects.create(
            tenant=tenant,
            assignment=assignment,
            learner=learner,
            source=source,
            external_ref=external_ref,
            submitted_at=submitted_at or timezone.now(),
            attempt=attempt,
            metadata=metadata or {},
        )
    else:
        submission.assets.all().delete()
        submission.attempt = attempt
        submission.submitted_at = submitted_at or timezone.now()
        submission.metadata = {**submission.metadata, **(metadata or {})}
        submission.save(update_fields=["attempt", "submitted_at", "metadata", "updated_at"])

    created = [
        create_asset(tenant=tenant, submission=submission, incoming=item) for item in expanded
    ]

    profile = detection.infer_submission_profile([asset.path for asset in created])
    submission.metadata = {**submission.metadata, "profile": profile}
    submission.save(update_fields=["metadata", "updated_at"])

    logger.info(
        "submission.ingested",
        submission=str(submission.id),
        assets=len(created),
        source=source,
        profile=profile,
    )
    from gradellm.integrations.tasks import notify_submission_received

    receipt = (str(tenant.pk), str(submission.pk), submission.attempt)
    transaction.on_commit(lambda: notify_submission_received.delay(*receipt), robust=True)
    return submission


def create_asset(*, tenant, submission: Submission, incoming: IncomingFile) -> Asset:
    _validate_file(incoming)

    text: str | None = None
    if not looks_binary(incoming.data) and len(incoming.data) <= INLINE_TEXT_LIMIT:
        text = decode_text(incoming.data)

    result = detection.detect_asset(path=incoming.path, data=incoming.data, text=text)

    content_hash, storage_key = write_asset_bytes(
        incoming.data,
        tenant_slug=tenant.slug,
        filename=incoming.path.rsplit("/", 1)[-1] or "asset",
    )

    detected = dict(result.metadata)
    detected["detection_confidence"] = result.confidence
    if text:
        from gradellm.i18n.text import profile as text_profile

        language_profile = text_profile(text)
        detected["text_language"] = language_profile.language
        detected["is_rtl"] = language_profile.is_rtl
        detected["scripts"] = language_profile.scripts

    return Asset.objects.create(
        tenant=tenant,
        submission=submission,
        path=incoming.path,
        kind=result.kind,
        mime_type=result.mime_type,
        language=result.language,
        size_bytes=len(incoming.data),
        content_hash=content_hash,
        storage_key=storage_key,
        text_content=text if text and len(text) <= INLINE_TEXT_LIMIT else "",
        detected=detected,
        metadata=incoming.metadata,
    )


def expand_archives(
    files: list[IncomingFile], *, depth: int = 0, budget: dict | None = None, strict=False
) -> list[IncomingFile]:
    if depth > 2:
        return files

    limits = settings.GRADELLM
    if budget is None:
        budget = {
            "files": limits["MAX_ASSETS_PER_SUBMISSION"],
            "bytes": limits["MAX_EXPANDED_BYTES"],
        }

    expanded: list[IncomingFile] = []
    for item in files:
        if not item.path.lower().endswith(ARCHIVE_SUFFIXES):
            expanded.append(item)
            continue

        try:
            archive = zipfile.ZipFile(io.BytesIO(item.data))
        except zipfile.BadZipFile:
            logger.warning("archive.invalid", path=item.path)
            expanded.append(item)
            continue

        prefix = item.path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        entries: list[IncomingFile] = []
        for info in archive.infolist():
            if info.is_dir() or should_ignore(info.filename):
                continue
            if info.file_size > settings.GRADELLM["MAX_ASSET_BYTES"]:
                if strict:
                    raise ConfigurationError(
                        "An archive entry exceeds the per-file size limit."
                    )
                logger.warning("archive.entry_too_large", entry=info.filename)
                continue
            safe_name = info.filename.replace("\\", "/").lstrip("/")
            if ".." in safe_name.split("/"):
                logger.warning("archive.unsafe_path", entry=info.filename)
                continue
            if budget["files"] < 1:
                raise ConfigurationError(
                    f"{item.path} expands past the per-submission limit of {limits['MAX_ASSETS_PER_SUBMISSION']} files."
                )
            if info.file_size > budget["bytes"]:
                raise ConfigurationError(
                    f"{item.path} expands past {limits['MAX_EXPANDED_BYTES']} bytes."
                )

            max_entry_bytes = settings.GRADELLM["MAX_ASSET_BYTES"]
            try:
                chunks: list[bytes] = []
                total_entry = 0
                with archive.open(info) as stream:
                    while True:
                        chunk = stream.read(65536)
                        if not chunk:
                            break
                        chunks.append(chunk)
                        total_entry += len(chunk)
                        if total_entry > max_entry_bytes:
                            raise ValueError("entry exceeds MAX_ASSET_BYTES")
                        if budget["bytes"] - total_entry < 0:
                            raise ConfigurationError(
                                f"{item.path} expands past "
                                f"{limits['MAX_EXPANDED_BYTES']} bytes, which is more than "
                                "a submission is allowed to unpack to."
                            )
                data = b"".join(chunks)
            except ConfigurationError:
                raise
            except ValueError:
                if strict:
                    raise ConfigurationError(
                        "An archive entry exceeds the per-file size limit."
                    ) from None
                logger.warning("archive.entry_too_large", entry=info.filename)
                continue
            except Exception:
                if strict:
                    raise ConfigurationError("An archive entry could not be read.") from None
                logger.warning("archive.entry_unreadable", entry=info.filename)
                continue

            budget["files"] -= 1
            budget["bytes"] -= len(data)
            if budget["files"] < 0:
                raise ConfigurationError(
                    f"{item.path} expands past the per-submission limit of "
                    f"{limits['MAX_ASSETS_PER_SUBMISSION']} files. The limit is "
                    "checked on what an archive contains, not on how many "
                    "archives were uploaded."
                )
            if budget["bytes"] < 0:
                raise ConfigurationError(
                    f"{item.path} expands past "
                    f"{limits['MAX_EXPANDED_BYTES']} bytes, which is more than "
                    "a submission is allowed to unpack to."
                )

            entries.append(
                IncomingFile(
                    path=f"{prefix}/{safe_name}",
                    data=data,
                    metadata={"from_archive": item.path},
                )
            )

        expanded.extend(expand_archives(entries, depth=depth + 1, budget=budget, strict=strict))
        expanded.append(
            IncomingFile(
                path=item.path,
                data=item.data,
                metadata={"archive": True, "entry_count": len(entries)},
            )
        )

    return expanded


def resolve_learner(
    *,
    tenant,
    display_name: str = "",
    email: str = "",
    external_id: str = "",
    source: str = "",
) -> Learner | None:
    if external_id and source:
        existing = Learner.objects.filter(
            tenant=tenant, **{f"external_ids__{source}": external_id}
        ).first()
        if existing:
            return existing

    if email:
        existing = Learner.objects.filter(tenant=tenant, email=email).first()
        if existing:
            if external_id and source and existing.external_ids.get(source) != external_id:
                existing.external_ids[source] = external_id
                existing.save(update_fields=["external_ids", "updated_at"])
            return existing

    if not (display_name or email or external_id):
        return None

    return Learner.objects.create(
        tenant=tenant,
        display_name=display_name or email or f"{source}:{external_id}",
        email=email,
        external_ids={source: external_id} if source and external_id else {},
    )


def files_from_upload(uploaded_files) -> list[IncomingFile]:
    return [IncomingFile(path=upload.name, data=upload.read()) for upload in uploaded_files]


def files_from_payload(payload: list[dict]) -> list[IncomingFile]:
    files: list[IncomingFile] = []
    for index, entry in enumerate(payload, 1):
        path = entry.get("path") or entry.get("name")
        if not valid_asset_path(path):
            raise ConfigurationError(f"File {index} needs a valid relative path.")
        if ("content" in entry) == ("content_base64" in entry):
            raise ConfigurationError(f"{path} needs either content or content_base64.")
        if not isinstance(entry.get("metadata", {}), dict):
            raise ConfigurationError(f"{path} needs a metadata object.")
        if "content" in entry:
            if not isinstance(entry["content"], str):
                raise ConfigurationError(f"{path} must contain text.")
            data = entry["content"].encode("utf-8")
        else:
            import base64

            try:
                data = base64.b64decode(entry["content_base64"], validate=True)
            except (ValueError, TypeError) as exc:
                raise ConfigurationError(f"{path} must contain valid base64.") from exc
        files.append(IncomingFile(path=path, data=data, metadata=entry.get("metadata", {})))
    return files


__all__ = [
    "AssetKind",
    "IncomingFile",
    "create_asset",
    "expand_archives",
    "files_from_payload",
    "files_from_upload",
    "ingest_submission",
    "next_attempt",
    "resolve_learner",
    "should_ignore",
]
