from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Protocol, runtime_checkable

import structlog

from gradellm.core.registry import Registry

logger = structlog.get_logger(__name__)

ANY_LANGUAGE = "*"


@dataclass(slots=True)
class TextRegion:
    text: str
    confidence: float = 0.0
    bbox: tuple[int, int, int, int] | None = None
    page: int = 1
    line: int = 0
    language: str = ""


@dataclass(slots=True)
class OcrResult:
    text: str = ""
    regions: list[TextRegion] = field(default_factory=list)
    language: str = ""
    confidence: float = 0.0
    page_count: int = 1
    is_handwriting: bool = False
    provider: str = ""
    cost_usd: Decimal = Decimal("0")
    warnings: list[str] = field(default_factory=list)


@dataclass(slots=True)
class TranscriptSegment:
    text: str
    start_s: float
    end_s: float
    confidence: float = 0.0
    speaker: str = ""

    @property
    def duration_s(self) -> float:
        return max(0.0, self.end_s - self.start_s)


@dataclass(slots=True)
class TranscriptResult:
    text: str = ""
    segments: list[TranscriptSegment] = field(default_factory=list)
    language: str = ""
    duration_s: float = 0.0
    confidence: float = 0.0
    provider: str = ""
    cost_usd: Decimal = Decimal("0")
    words: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def word_count(self) -> int:
        return len(self.text.split())

    @property
    def words_per_minute(self) -> float:
        minutes = self.duration_s / 60
        return self.word_count / minutes if minutes > 0 else 0.0


@dataclass(slots=True)
class SpeechResult:
    audio: bytes = b""
    mime_type: str = "audio/mpeg"
    duration_s: float = 0.0
    provider: str = ""
    voice: str = ""
    cost_usd: Decimal = Decimal("0")


class MediaProvider:
    name: str = ""
    version: str = "0.1.0"
    languages: tuple[str, ...] = (ANY_LANGUAGE,)
    requires_binaries: tuple[str, ...] = ()
    requires_packages: tuple[str, ...] = ()
    priority: int = 0
    costs_money: bool = False

    def supports_language(self, language: str) -> bool:
        if ANY_LANGUAGE in self.languages:
            return True
        if not language:
            return True
        base = language.split("-")[0].lower()
        return any(candidate.split("-")[0].lower() == base for candidate in self.languages)

    def is_available(self) -> bool:
        for binary in self.requires_binaries:
            if not shutil.which(binary):
                return False
        for package in self.requires_packages:
            try:
                __import__(package)
            except (ImportError, OSError):
                return False
        return True

    def unavailable_reason(self) -> str:
        missing_bins = [b for b in self.requires_binaries if not shutil.which(b)]
        missing_pkgs = []
        unloadable_pkgs = []
        for package in self.requires_packages:
            try:
                __import__(package)
            except ImportError:
                missing_pkgs.append(package)
            except OSError:
                unloadable_pkgs.append(package)
        parts = []
        if missing_bins:
            parts.append(f"missing binaries: {', '.join(missing_bins)}")
        if missing_pkgs:
            parts.append(f"missing packages: {', '.join(missing_pkgs)}")
        if unloadable_pkgs:
            parts.append(f"could not load packages: {', '.join(unloadable_pkgs)}")
        return "; ".join(parts) or "unavailable"


@runtime_checkable
class OcrProvider(Protocol):
    name: str
    supports_handwriting: bool

    def recognise(
        self, data: bytes, *, language: str = "", handwriting: bool = False
    ) -> OcrResult: ...


@runtime_checkable
class SttProvider(Protocol):
    name: str

    def transcribe(
        self, data: bytes, *, language: str = "", diarize: bool = False
    ) -> TranscriptResult: ...


@runtime_checkable
class TtsProvider(Protocol):
    name: str

    def synthesise(self, text: str, *, language: str = "", voice: str = "") -> SpeechResult: ...


ocr_registry: Registry[MediaProvider] = Registry("ocr provider")
stt_registry: Registry[MediaProvider] = Registry("stt provider")
tts_registry: Registry[MediaProvider] = Registry("tts provider")


def register_ocr(cls: type[MediaProvider]) -> type[MediaProvider]:
    instance = cls()
    ocr_registry.register(instance.name, instance, version=instance.version)
    return cls


def register_stt(cls: type[MediaProvider]) -> type[MediaProvider]:
    instance = cls()
    stt_registry.register(instance.name, instance, version=instance.version)
    return cls


def register_tts(cls: type[MediaProvider]) -> type[MediaProvider]:
    instance = cls()
    tts_registry.register(instance.name, instance, version=instance.version)
    return cls


def resolve_provider(
    registry: Registry[MediaProvider],
    *,
    language: str = "",
    prefer: str = "",
    require_handwriting: bool = False,
) -> MediaProvider | None:
    if prefer:
        candidate = registry.try_get(prefer)
        if candidate and candidate.is_available():
            return candidate
        if candidate:
            logger.warning(
                "media.preferred_unavailable",
                provider=prefer,
                reason=candidate.unavailable_reason(),
            )

    candidates = [
        provider
        for provider in registry.all()
        if provider.is_available() and provider.supports_language(language)
    ]
    if require_handwriting:
        candidates = [
            provider
            for provider in candidates
            if getattr(provider, "supports_handwriting", False)
        ]
    if not candidates:
        return None
    return max(candidates, key=lambda provider: provider.priority)


def provider_report(registry: Registry[MediaProvider]) -> list[dict]:
    return [
        {
            "name": provider.name,
            "version": provider.version,
            "languages": list(provider.languages),
            "available": provider.is_available(),
            "reason": "" if provider.is_available() else provider.unavailable_reason(),
            "handwriting": getattr(provider, "supports_handwriting", False),
            "priority": provider.priority,
            "costs_money": provider.costs_money,
        }
        for provider in sorted(registry.all(), key=lambda p: -p.priority)
    ]
