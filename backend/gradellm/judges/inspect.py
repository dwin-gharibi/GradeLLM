from __future__ import annotations

import base64
import binascii
import io
import json
import struct
import time
from dataclasses import dataclass, field, replace
from pathlib import PurePosixPath

import structlog
from PIL import Image, ImageOps

from gradellm.core.enums import AssetKind, EvidenceKind, Modality
from gradellm.core.exceptions import ConfigurationError, ProviderUnavailable
from gradellm.detection import engine as detection
from gradellm.media.attachments import MEDIA_TYPES
from gradellm.submissions.storage import decode_text, looks_binary
from gradellm.workers.base import AssetView, WorkerContext, workers_for_kind

logger = structlog.get_logger(__name__)

MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_FACTS_PER_FILE = 24
MAX_EXCERPT_BYTES = 60_000
MAX_OCR_PIXELS = 8_000_000
MAX_OCR_TOTAL_PIXELS = 16_000_000
MAX_OCR_SIDE = 8192
OCR_TIMEOUT_S = 20

SKIP_WORKERS = frozenset({"media.ocr", "media.transcribe"})
CONVERSIONS = {
    ".doc": "DOCX or a searchable PDF",
    ".xls": "XLSX or CSV",
    ".ods": "XLSX or CSV",
    ".ppt": "PPTX or a searchable PDF",
    ".odp": "PPTX or a searchable PDF",
    ".key": "PPTX or a searchable PDF",
    ".rtf": "DOCX or plain text",
}


@dataclass(slots=True)
class Inspection:
    path: str
    kind: str
    language: str
    mime_type: str
    size_bytes: int
    workers: list[str] = field(default_factory=list)
    facts: list[dict] = field(default_factory=list)
    excerpt: str = ""
    media_mode: str = ""
    included_facts: int | None = None
    excerpt_truncated: bool = False
    unavailable: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error: str = ""
    image_size: tuple[int, int] = (0, 0)
    ocr_language: str = ""

    def set_excerpt(self, text: str) -> None:
        raw = text.encode("utf-8", errors="replace")
        self.excerpt = raw[:MAX_EXCERPT_BYTES].decode("utf-8", errors="ignore")
        self.excerpt_truncated = len(raw) > MAX_EXCERPT_BYTES

    def fail(self, reason: str) -> Inspection:
        self.error = reason
        return self

    def as_dict(self) -> dict:
        return {
            "path": self.path,
            "kind": self.kind,
            "language": self.language,
            "mime_type": self.mime_type,
            "size_bytes": self.size_bytes,
            "media_mode": self.media_mode,
            **({"ocr_language": self.ocr_language} if self.ocr_language else {}),
            "workers": list(self.workers),
            "facts": len(self.facts),
            "included_facts": self.included_facts,
            "excerpt_bytes": len(self.excerpt.encode("utf-8")),
            "excerpt_truncated": self.excerpt_truncated,
            "unavailable": list(self.unavailable),
            "warnings": list(self.warnings),
            "error": self.error,
        }


def decode_upload(encoded: str, *, path: str) -> bytes:
    if len(encoded) > 4 * ((MAX_FILE_BYTES + 2) // 3):
        raise ConfigurationError(f"{path} exceeds the {MAX_FILE_BYTES:,} byte ceiling.")
    try:
        data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ConfigurationError(f"{path} is not valid base64: {exc}") from exc
    if len(data) > MAX_FILE_BYTES:
        raise ConfigurationError(
            f"{path} is {len(data):,} bytes, above the {MAX_FILE_BYTES:,} byte ceiling "
            "for judging a file directly. Submit it for grading instead."
        )
    if not data:
        raise ConfigurationError(f"{path} is empty")
    return data


def _inspect_image(data: bytes, result: Inspection) -> Inspection:
    try:
        with Image.open(io.BytesIO(data), formats=("PNG", "JPEG", "GIF", "WEBP")) as image:
            width, height = image.size
            image_format = image.format
            if not image_format or Image.MIME.get(image_format) != result.mime_type:
                return result.fail(
                    "The image format does not match its file type. Re-export it as PNG or JPEG."
                )
            image.verify()
    except (
        OSError,
        ValueError,
        SyntaxError,
        EOFError,
        struct.error,
        IndexError,
        Image.DecompressionBombError,
    ):
        return result.fail(
            "This image may be damaged or too large. Re-export it as PNG or JPEG."
        )
    result.workers.append("image.metadata")
    result.image_size = (width, height)
    result.facts.append(
        {
            "key": "image.dimensions",
            "summary": f"{width} × {height} pixels ({image_format})",
            "value": {
                "kind": EvidenceKind.OBSERVATION,
                "modality": Modality.STATIC,
                "width": width,
                "height": height,
            },
        }
    )
    result.warnings.append(
        "Local inspection reads dimensions. Visual review requires a multimedia judge."
    )
    return result


def _ocr_page(data: bytes) -> bytes:
    with Image.open(io.BytesIO(data), formats=("PNG", "JPEG", "GIF", "WEBP")) as image:
        if getattr(image, "is_animated", False):
            raise ConfigurationError("OCR needs a still image. Export a single frame first.")
        ImageOps.exif_transpose(image, in_place=True)
        page = Image.new("L", image.size, 255)
        if "A" in image.getbands() or "transparency" in image.info:
            rgba = image.convert("RGBA")
            page.paste(rgba.convert("L"), mask=rgba.getchannel("A"))
        else:
            page.paste(image.convert("L"))
        output = io.BytesIO()
        page.save(output, format="PNG", compress_level=1)
        return output.getvalue()


def read_image_text(images: list[tuple[Inspection, bytes]], language: str) -> None:
    if not images:
        return
    from gradellm.media.base import ocr_registry
    from gradellm.media.providers.ocr import TesseractOcr

    pixels = 0
    for reading, _ in images:
        width, height = reading.image_size
        if (
            min(width, height) < 1
            or max(width, height) > MAX_OCR_SIDE
            or width * height > MAX_OCR_PIXELS
        ):
            raise ConfigurationError(
                f"{reading.path}: OCR needs a still image up to 8 megapixels and "
                f"{MAX_OCR_SIDE} pixels per side. Crop the image or paste its text."
            )
        pixels += width * height
    if pixels > MAX_OCR_TOTAL_PIXELS:
        raise ConfigurationError(
            "OCR accepts 16 megapixels in total. Send fewer images at a time."
        )

    provider = ocr_registry.try_get("tesseract")
    if not isinstance(provider, TesseractOcr) or not provider.is_available():
        raise ConfigurationError(
            "Local OCR is unavailable. Install Tesseract on the API server or paste the text."
        )
    deadline = time.monotonic() + OCR_TIMEOUT_S
    for reading, data in images:
        try:
            page = _ocr_page(data)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ConfigurationError("Local OCR timed out. Send fewer images at a time.")
            result = provider.recognise(
                page, language=language, text_only=True, timeout_s=remaining
            )
            if time.monotonic() > deadline:
                raise ConfigurationError("Local OCR timed out. Send fewer images at a time.")
        except ConfigurationError as exc:
            raise ConfigurationError(f"{reading.path}: {exc}") from exc
        except (
            OSError,
            ValueError,
            SyntaxError,
            EOFError,
            struct.error,
            IndexError,
            TypeError,
            Image.DecompressionBombError,
            ProviderUnavailable,
            RuntimeError,
        ) as exc:
            raise ConfigurationError(
                f"{reading.path}: local OCR failed. Check Tesseract and the image, "
                "or upload a transcript."
            ) from exc
        if not result.text.strip():
            raise ConfigurationError(
                f"{reading.path}: OCR found no readable text. Check the language, "
                "upload a clearer scan or paste the text."
            )
        reading.set_excerpt(result.text.strip())
        reading.workers.append("media.ocr")
        reading.media_mode = "ocr"
        reading.ocr_language = language
        reading.warnings = [
            f"Tesseract ({language}) extracted printed text only. Check the wording "
            "and numbers. Layout and visual details are excluded."
        ]


def _notebook_source(text: str) -> tuple[str, str, str]:
    cells = json.loads(text)["cells"]
    if not isinstance(cells, list):
        raise ValueError("Invalid notebook cells")
    parts, code, prose = [], [], []
    for index, cell in enumerate(cells, start=1):
        source = cell["source"]
        if isinstance(source, list):
            source = "".join(source)
        kind = cell["cell_type"]
        if not isinstance(source, str) or kind not in {"code", "markdown", "raw"}:
            raise ValueError("Invalid cell source")
        if source.strip():
            parts.append(f"[Cell {index} · {kind}]\n{source}")
            if kind == "code":
                code.append(source.rstrip("\n"))
            else:
                prose.append(source)
    return "\n\n".join(parts), "\n".join(code), "\n\n".join(prose)


def inspect(data: bytes, *, path: str, tenant_slug: str = "") -> Inspection:
    text = None if looks_binary(data) else decode_text(data)
    detected = detection.detect_asset(path=path, data=data, text=text)
    result = Inspection(
        path=path,
        kind=detected.kind,
        language=detected.language,
        mime_type=detected.mime_type,
        size_bytes=len(data),
    )
    suffix = PurePosixPath(path).suffix.lower()
    if detected.kind in {AssetKind.IMAGE, AssetKind.AUDIO, AssetKind.VIDEO}:
        if detected.mime_type not in MEDIA_TYPES:
            target = {
                AssetKind.IMAGE: "PNG or JPEG",
                AssetKind.AUDIO: "MP3 or WAV",
                AssetKind.VIDEO: "MP4 or WebM",
            }[detected.kind]
            return result.fail(f"This media format is unsupported. Export it as {target}.")
        if detected.kind == AssetKind.IMAGE:
            return _inspect_image(data, result)
        return result
    if suffix in CONVERSIONS and detected.kind != AssetKind.PDF:
        return result.fail(f"Export this {suffix.upper()[1:]} file as {CONVERSIONS[suffix]}.")

    if suffix in {".docx", ".odt"} or detected.kind in {
        AssetKind.PDF,
        AssetKind.SLIDES,
        AssetKind.SPREADSHEET,
        AssetKind.ARCHIVE,
        AssetKind.MOBILE_APP,
    }:
        text = None
    view = AssetView(
        id="adhoc",
        path=path,
        kind=detected.kind,
        mime_type=detected.mime_type,
        language=detected.language,
        size_bytes=len(data),
        content_hash="",
        detected=dict(detected.metadata or {}),
        metadata={"content_b64": base64.b64encode(data).decode()},
        text=text or "",
    )

    notebook_inputs = {}
    if detected.kind == AssetKind.NOTEBOOK:
        try:
            source, code, prose = _notebook_source(view.text)
            result.set_excerpt(source)
            notebook_inputs = {"code.metrics": code, "code.risk": code, "i18n.profile": prose}
        except (KeyError, TypeError, ValueError, RecursionError):
            return result.fail(
                "Invalid notebook. Export as a Jupyter notebook or a source file."
            )
        result.warnings.append("Only cell sources are quoted. Code is never executed.")
    else:
        result.set_excerpt(view.text)

    ctx = WorkerContext(
        run_id="",
        tenant_slug=tenant_slug,
        assets=[view],
        criteria=[],
        asset=view,
    )

    workers = workers_for_kind(detected.kind)
    extractor = {
        AssetKind.PDF: "doc.pdf",
        AssetKind.NOTEBOOK: "notebook.analyze",
    }.get(detected.kind, "doc.statistics")
    workers.sort(key=lambda worker: worker.name != extractor)
    for worker in workers:
        if worker.scope != "asset" or worker.name in SKIP_WORKERS:
            continue
        if detected.kind == AssetKind.PDF and worker.name != "doc.pdf" and not view.text:
            continue
        if not worker.matches(view):
            continue
        if worker.pool != "cpu" or worker.costs_money or worker.requires_binaries:
            result.unavailable.append(worker.name)
            continue

        if notebook_inputs:
            source = notebook_inputs.get(worker.name, view.text)
            if not source:
                continue
            ctx.asset = replace(view, text=source)
            ctx.assets = [ctx.asset]
        evidence = worker.builder(ctx)
        try:
            outcome = worker.run(ctx, evidence)
        except Exception as exc:
            logger.warning(
                "adhoc.worker_failed",
                worker=worker.name,
                path=path,
                error=f"{type(exc).__name__}: {exc}",
            )
            result.unavailable.append(worker.name)
            continue

        if any(draft.kind == EvidenceKind.ERROR for draft in evidence.drafts):
            result.unavailable.append(worker.name)
        else:
            result.workers.append(worker.name)
        extracted = outcome.output.get("text")
        if isinstance(extracted, str) and extracted.strip():
            result.set_excerpt(extracted)
            view = replace(view, text=extracted)
            ctx.asset = view
            ctx.assets = [view]
            if worker.name == "doc.pdf":
                skipped = outcome.output.get("per_page_lengths", []).count(0)
                if skipped:
                    result.warnings.append(
                        f"PDF pages without extractable text: {skipped}. Only selectable text is included."
                    )
            if worker.name == "sheet.inspect" and outcome.output.get("populated", 0) > 400:
                result.excerpt_truncated = True
                result.warnings.append("The excerpt covers the first 400 populated cells.")
            if detected.kind == AssetKind.SLIDES and outcome.output.get("images"):
                result.warnings.append(
                    "Slide images are counted. Upload images separately for visual review."
                )
        result.facts.extend(_facts(evidence.drafts))

    result.facts = result.facts[:MAX_FACTS_PER_FILE]
    if not result.excerpt.strip():
        if detected.kind == AssetKind.PDF:
            if "doc.pdf" in result.unavailable:
                return result.fail(
                    "Could not read this PDF. Check for damage or password protection and export a searchable copy."
                )
            return result.fail(
                "No selectable text was found. Run OCR on scanned pages or upload a transcript."
            )
        if suffix in {".docx", ".odt", ".xlsx", ".xlsm", ".pptx"}:
            return result.fail(
                "No readable content was found. Check for damage or password protection, or export as plain text."
            )
        if result.facts and detected.kind in {
            AssetKind.ARCHIVE,
            AssetKind.MOBILE_APP,
            AssetKind.REPOSITORY,
        }:
            result.warnings.append(
                "Only package structure is assessed. Upload individual files to review their contents."
            )
            return result
        return result.fail(
            "No readable text was found. Upload the individual source files or a plain text export."
        )
    return result


def _facts(drafts) -> list[dict]:
    facts: list[dict] = []
    for draft in drafts:
        if draft.kind == EvidenceKind.ERROR:
            continue
        summary = (draft.summary or "").strip()
        if not summary:
            continue
        facts.append(
            {
                "key": draft.key,
                "summary": summary[:400],
                "value": _value(draft),
            }
        )
    return facts


def _value(draft) -> dict:
    body: dict = {"kind": draft.kind, "modality": draft.modality}
    if draft.kind == EvidenceKind.METRIC:
        body["value"] = (draft.value or {}).get("value")
    if draft.kind == EvidenceKind.VIOLATION:
        body["severity"] = draft.severity
    if draft.locator:
        body["locator"] = draft.locator
    return body


__all__ = ["MAX_FILE_BYTES", "Inspection", "decode_upload", "inspect"]
