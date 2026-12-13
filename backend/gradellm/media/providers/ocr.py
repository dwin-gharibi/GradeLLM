from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import tempfile
from decimal import Decimal

import structlog

from gradellm.core.exceptions import ConfigurationError, ProviderUnavailable
from gradellm.media.base import MediaProvider, OcrResult, TextRegion, register_ocr

logger = structlog.get_logger(__name__)

LOCAL_OCR_LANGUAGES = ("eng", "fas", "ara", "eng+fas", "eng+ara")

TESSERACT_LANGUAGES: dict[str, str] = {
    "fa": "fas",
    "ar": "ara",
    "en": "eng",
    "fr": "fra",
    "de": "deu",
    "es": "spa",
    "it": "ita",
    "pt": "por",
    "ru": "rus",
    "tr": "tur",
    "ur": "urd",
    "hi": "hin",
    "zh": "chi_sim",
    "ja": "jpn",
    "ko": "kor",
    "he": "heb",
    "nl": "nld",
    "pl": "pol",
    "sv": "swe",
    "uk": "ukr",
}


@register_ocr
class TesseractOcr(MediaProvider):
    name = "tesseract"
    version = "0.2.0"
    languages = tuple(TESSERACT_LANGUAGES)
    requires_binaries = ("tesseract",)
    priority = 50
    supports_handwriting = False

    psm = "3"

    def recognise(
        self,
        data: bytes,
        *,
        language: str = "",
        handwriting: bool = False,
        text_only: bool = False,
        timeout_s: float = 180,
    ) -> OcrResult:
        if handwriting:
            return OcrResult(
                provider=self.name,
                warnings=[
                    "Tesseract is not trained on handwriting; use a vision "
                    "model provider for handwritten input."
                ],
            )

        if text_only and language not in LOCAL_OCR_LANGUAGES:
            raise ConfigurationError("Choose a supported OCR language.")
        langs = language if text_only else self._tesseract_langs(language)
        with tempfile.TemporaryDirectory() as tmpdir:
            image_path = os.path.join(tmpdir, "page")
            with open(image_path, "wb") as handle:
                handle.write(data)

            try:
                completed = subprocess.run(
                    [
                        "tesseract",
                        image_path,
                        "stdout",
                        "-l",
                        langs,
                        "--psm",
                        self.psm,
                        *([] if text_only else ["tsv"]),
                    ],
                    capture_output=True,
                    timeout=timeout_s,
                    env={**os.environ, "OMP_THREAD_LIMIT": "1"} if text_only else None,
                    check=False,
                )
            except FileNotFoundError as exc:
                raise ProviderUnavailable("tesseract is not installed") from exc
            except subprocess.TimeoutExpired:
                if text_only:
                    raise ConfigurationError(
                        "Local OCR timed out. Crop the image or upload a transcript."
                    ) from None
                return OcrResult(provider=self.name, warnings=["OCR timed out."])

        if text_only:
            errors = completed.stderr.lower()
            if b"failed loading language" in errors or b"error opening data file" in errors:
                raise ConfigurationError(
                    f"Install the Tesseract language data for {language} or choose another language."
                )
            if completed.returncode != 0:
                raise ConfigurationError(
                    "Tesseract could not read the image. Try a clearer scan or paste the text."
                )
            return OcrResult(
                text=completed.stdout.decode("utf-8", errors="replace").strip(),
                provider=self.name,
                language=language,
            )

        if completed.returncode != 0:
            stderr = completed.stderr.decode("utf-8", errors="replace")[:500]
            return OcrResult(provider=self.name, warnings=[f"tesseract failed: {stderr}"])

        regions = self._parse_tsv(completed.stdout.decode("utf-8", errors="replace"))
        text = self._reflow(regions, language=language)
        confidences = [r.confidence for r in regions if r.confidence > 0]

        return OcrResult(
            text=text,
            regions=regions,
            language=language or "",
            confidence=round(sum(confidences) / len(confidences), 4) if confidences else 0.0,
            provider=self.name,
        )

    def _tesseract_langs(self, language: str) -> str:
        base = (language or "").split("-")[0].lower()
        primary = TESSERACT_LANGUAGES.get(base)
        if not primary:
            return "eng"
        return primary if primary == "eng" else f"{primary}+eng"

    @staticmethod
    def _parse_tsv(payload: str) -> list[TextRegion]:
        regions: list[TextRegion] = []
        lines = payload.splitlines()
        if not lines:
            return regions
        header = lines[0].split("\t")
        try:
            index = {name: position for position, name in enumerate(header)}
            required = (
                "text",
                "conf",
                "left",
                "top",
                "width",
                "height",
                "line_num",
                "page_num",
            )
            if not all(name in index for name in required):
                return regions
        except Exception:
            return regions

        for row in lines[1:]:
            columns = row.split("\t")
            if len(columns) <= index["text"]:
                continue
            text = columns[index["text"]].strip()
            if not text:
                continue
            try:
                confidence = float(columns[index["conf"]])
            except ValueError:
                confidence = -1.0
            if confidence < 0:
                continue
            regions.append(
                TextRegion(
                    text=text,
                    confidence=confidence / 100.0,
                    bbox=(
                        int(columns[index["left"]]),
                        int(columns[index["top"]]),
                        int(columns[index["width"]]),
                        int(columns[index["height"]]),
                    ),
                    page=int(columns[index["page_num"]] or 1),
                    line=int(columns[index["line_num"]] or 0),
                )
            )
        return regions

    @staticmethod
    def _reflow(regions: list[TextRegion], *, language: str) -> str:
        from gradellm.i18n.text import is_rtl

        if not regions:
            return ""

        by_line: dict[tuple[int, int], list[TextRegion]] = {}
        for region in regions:
            by_line.setdefault((region.page, region.line), []).append(region)

        sample = " ".join(region.text for region in regions[:80])
        rtl = (language or "").split("-")[0] in ("fa", "ar", "he", "ur") or is_rtl(sample)

        output: list[str] = []
        for key in sorted(by_line):
            words_in_line = by_line[key]
            words_in_line.sort(
                key=lambda region: region.bbox[0] if region.bbox else 0, reverse=rtl
            )
            output.append(" ".join(region.text for region in words_in_line))
        return "\n".join(output)


@register_ocr
class VisionModelOcr(MediaProvider):
    name = "vision"
    version = "0.2.0"
    languages = ("*",)
    requires_packages = ("anthropic",)
    priority = 80
    supports_handwriting = True
    costs_money = True

    model = "claude-opus-5"
    max_tokens = 8000
    price_per_mtok_in = 5.0
    price_per_mtok_out = 25.0

    _SUPPORTED_MEDIA = {
        b"\x89PNG": "image/png",
        b"\xff\xd8\xff": "image/jpeg",
        b"GIF8": "image/gif",
        b"RIFF": "image/webp",
    }

    def __init__(self) -> None:
        self._client = None

    def is_available(self) -> bool:
        if not super().is_available():
            return False
        return bool(
            os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
        )

    def unavailable_reason(self) -> str:
        base = super().unavailable_reason()
        if base != "unavailable":
            return base
        return "no ANTHROPIC_API_KEY / ANTHROPIC_AUTH_TOKEN in the environment"

    @property
    def client(self):
        if self._client is None:
            import anthropic

            self._client = anthropic.Anthropic()
        return self._client

    def recognise(
        self, data: bytes, *, language: str = "", handwriting: bool = False
    ) -> OcrResult:
        import anthropic

        media_type = self._detect_media_type(data)
        if media_type is None:
            return OcrResult(
                provider=self.name,
                warnings=["Unsupported image format for vision OCR (need PNG/JPEG/GIF/WebP)."],
            )

        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                system=[
                    {
                        "type": "text",
                        "text": self._system_prompt(),
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": media_type,
                                    "data": base64.standard_b64encode(data).decode(),
                                },
                            },
                            {"type": "text", "text": self._user_prompt(language, handwriting)},
                        ],
                    }
                ],
                thinking={"type": "adaptive"},
                output_config={
                    "effort": "high",
                    "format": {"type": "json_schema", "schema": _OCR_SCHEMA},
                },
            )
        except anthropic.APIStatusError as exc:
            if exc.status_code >= 500:
                raise ProviderUnavailable(f"vision OCR: {exc.status_code}") from exc
            return OcrResult(provider=self.name, warnings=[f"vision OCR failed: {exc.message}"])
        except anthropic.APIConnectionError as exc:
            raise ProviderUnavailable("vision OCR: connection failed") from exc

        if response.stop_reason == "refusal":
            return OcrResult(
                provider=self.name,
                warnings=["The vision model declined to transcribe this image."],
            )

        raw = "".join(block.text for block in response.content if block.type == "text")
        payload = _safe_json(raw)
        if payload is None:
            return OcrResult(
                text=raw.strip(),
                provider=self.name,
                confidence=0.4,
                warnings=["Vision OCR returned unstructured output."],
            )

        text = str(payload.get("text", "")).strip()
        usage = response.usage
        cost = Decimal(
            str(
                round(
                    (
                        usage.input_tokens * self.price_per_mtok_in
                        + usage.output_tokens * self.price_per_mtok_out
                    )
                    / 1_000_000,
                    6,
                )
            )
        )

        return OcrResult(
            text=text,
            regions=[
                TextRegion(
                    text=line, confidence=float(payload.get("confidence", 0.7)), line=index
                )
                for index, line in enumerate(text.splitlines())
                if line.strip()
            ],
            language=str(payload.get("language", language or "")),
            confidence=max(0.0, min(1.0, float(payload.get("confidence", 0.7)))),
            is_handwriting=bool(payload.get("is_handwriting", handwriting)),
            provider=self.name,
            cost_usd=cost,
            warnings=[str(note) for note in (payload.get("warnings") or [])],
        )

    def _detect_media_type(self, data: bytes) -> str | None:
        head = data[:4]
        for signature, media_type in self._SUPPORTED_MEDIA.items():
            if head.startswith(signature):
                return media_type
        return None

    @staticmethod
    def _system_prompt() -> str:
        return (
            "You transcribe images of documents for an academic grading system. "
            "Transcribe exactly what is written - do not correct spelling, "
            "grammar, arithmetic, or factual errors, because those errors are "
            "often the very thing being graded. Preserve line breaks, list "
            "structure, and the reading order of the original.\n\n"
            "For right-to-left scripts (Persian, Arabic, Hebrew, Urdu), output "
            "the text in logical order - the order a reader would read it - not "
            "in visual order.\n\n"
            "For Persian specifically: use the Persian letter forms ی and ک "
            "(not the Arabic ي and ك), and use the zero-width non-joiner where "
            "the writer intended one, as in می‌رود.\n\n"
            "Mark anything genuinely illegible as [illegible] rather than "
            "guessing. Report your confidence honestly; a low confidence score "
            "is far more useful to us than a confident wrong transcription."
        )

    @staticmethod
    def _user_prompt(language: str, handwriting: bool) -> str:
        hints = []
        if language:
            hints.append(f"The expected language is '{language}'.")
        if handwriting:
            hints.append(
                "This is handwriting. Expect inconsistent letter forms, "
                "corrections, and crossed-out text; transcribe crossed-out "
                "content as [struck: ...] where it is still legible."
            )
        hint_text = (" " + " ".join(hints)) if hints else ""
        return f"Transcribe all text in this image.{hint_text}"


_OCR_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "text": {"type": "string"},
        "language": {"type": "string"},
        "confidence": {"type": "number"},
        "is_handwriting": {"type": "boolean"},
        "warnings": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["text", "language", "confidence", "is_handwriting", "warnings"],
    "additionalProperties": False,
}


def _safe_json(text: str) -> dict | None:
    try:
        parsed = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            return None
        try:
            parsed = json.loads(match.group(0))
        except (json.JSONDecodeError, ValueError):
            return None
    return parsed if isinstance(parsed, dict) else None
