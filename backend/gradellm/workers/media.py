from __future__ import annotations

import structlog

from gradellm.core.enums import AssetKind, Modality, Severity
from gradellm.evidence.builder import EvidenceBuilder
from gradellm.workers.base import (
    BaseWorker,
    WorkerContext,
    WorkerResult,
    asset_bytes,
    register_worker,
)

logger = structlog.get_logger(__name__)


@register_worker
class OcrWorker(BaseWorker):
    name = "media.ocr"
    version = "0.2.0"
    accepts = (AssetKind.IMAGE, AssetKind.PDF)
    depends_on = ("doc.pdf",)
    produces = ("ocr.text", "ocr.confidence", "ocr.language", "ocr.is_handwriting")
    estimated_duration_s = 20

    def cache_fields(self, ctx: WorkerContext) -> dict:
        fields = super().cache_fields(ctx)
        fields["handwriting"] = bool(ctx.option("handwriting", False))
        fields["language"] = ctx.option("language", "")
        return fields

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        from gradellm.media.base import ocr_registry, resolve_provider

        asset = ctx.asset
        if asset is None:
            return WorkerResult()

        if asset.kind == AssetKind.PDF:
            pdf_output = ctx.upstream.get("doc.pdf") or {}
            if pdf_output.get("has_text"):
                evidence.observation(
                    "ocr.skipped",
                    {"reason": "the PDF already has a text layer"},
                    summary="OCR was not needed - the PDF text layer was used.",
                )
                return WorkerResult(output={"skipped": True})

        handwriting = bool(ctx.option("handwriting", asset.detected.get("handwriting", False)))
        language = ctx.option("language") or asset.detected.get("language") or ""

        provider = resolve_provider(
            ocr_registry,
            language=language,
            prefer=ctx.option("ocr_provider", ""),
            require_handwriting=handwriting,
        )
        if provider is None:
            evidence.observation(
                "ocr.unavailable",
                {
                    "handwriting": handwriting,
                    "language": language,
                    "providers": [p.name for p in ocr_registry.all()],
                },
                summary=(
                    "No OCR engine is available for this asset"
                    + (" (handwriting support required)." if handwriting else ".")
                ),
            )
            return WorkerResult(output={"available": False})

        data = asset_bytes(asset)
        result = provider.recognise(data, language=language, handwriting=handwriting)

        for warning in result.warnings:
            evidence.observation("ocr.warning", {"message": warning}, summary=warning)

        if not result.text.strip():
            evidence.violation(
                "ocr.no_text",
                "No text could be recognised in this asset.",
                severity=Severity.MEDIUM,
                modality=Modality.EXTERNAL,
                confidence=0.5,
            )
            return WorkerResult(output={"text": "", "provider": provider.name})

        from gradellm.i18n.text import normalize
        from gradellm.i18n.text import profile as text_profile

        text = normalize(result.text)
        profile = text_profile(text)

        evidence.observation(
            "ocr.text",
            {
                "text": text[:100_000],
                "provider": provider.name,
                "handwriting": result.is_handwriting,
            },
            summary=f"Recognised {profile.word_count} words via {provider.name}.",
            modality=Modality.EXTERNAL,
        )
        evidence.metric(
            "ocr.confidence",
            round(result.confidence, 4),
            normalized=result.confidence,
            summary=f"OCR confidence {result.confidence:.0%}",
            modality=Modality.EXTERNAL,
        )
        evidence.observation(
            "ocr.language",
            {
                "detected": profile.language,
                "reported": result.language,
                "rtl": profile.is_rtl,
                "scripts": profile.scripts,
            },
            summary=f"Detected language '{profile.language}'"
            + (" (right-to-left)" if profile.is_rtl else ""),
        )

        if result.confidence and result.confidence < 0.6:
            evidence.observation(
                "ocr.low_confidence",
                {"confidence": result.confidence},
                summary=(
                    f"OCR confidence is only {result.confidence:.0%}; assessments "
                    "based on this text are correspondingly uncertain."
                ),
            )

        if result.is_handwriting:
            evidence.observation(
                "ocr.is_handwriting",
                {"value": True},
                summary="The asset was recognised as handwriting.",
            )

        return WorkerResult(
            output={
                "text": text[:200_000],
                "word_count": profile.word_count,
                "language": profile.language,
                "confidence": result.confidence,
                "provider": provider.name,
                "handwriting": result.is_handwriting,
            },
            cost_usd=float(result.cost_usd),
        )


@register_worker
class TranscriptionWorker(BaseWorker):
    name = "media.transcribe"
    version = "0.2.0"
    accepts = (AssetKind.AUDIO, AssetKind.VIDEO)
    produces = (
        "speech.transcript",
        "speech.duration_s",
        "speech.words_per_minute",
        "speech.filler_density",
        "speech.pause_ratio",
    )
    estimated_duration_s = 90

    WPM_LOW, WPM_HIGH = 110, 160
    LONG_PAUSE_S = 2.0

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        from gradellm.media.base import resolve_provider, stt_registry

        asset = ctx.asset
        if asset is None:
            return WorkerResult()

        language = ctx.option("language") or asset.detected.get("language") or ""
        provider = resolve_provider(
            stt_registry, language=language, prefer=ctx.option("stt_provider", "")
        )
        if provider is None:
            evidence.observation(
                "speech.unavailable",
                {"providers": [p.name for p in stt_registry.all()]},
                summary="No speech-to-text engine is available; the audio was not analysed.",
            )
            return WorkerResult(output={"available": False})

        data = asset_bytes(asset)
        result = provider.transcribe(
            data, language=language, diarize=bool(ctx.option("diarize", False))
        )

        for warning in result.warnings:
            evidence.observation("speech.warning", {"message": warning}, summary=warning)

        if not result.text.strip():
            evidence.violation(
                "speech.no_speech",
                "No speech was detected in this recording.",
                severity=Severity.HIGH,
                modality=Modality.EXTERNAL,
            )
            return WorkerResult(output={"available": True, "text": ""})

        from gradellm.i18n.text import normalize
        from gradellm.media.providers.speech import filler_density

        text = normalize(result.text)
        detected_language = result.language or language or "en"

        evidence.observation(
            "speech.transcript",
            {
                "text": text[:100_000],
                "language": detected_language,
                "provider": provider.name,
                "segments": [
                    {
                        "start": round(segment.start_s, 2),
                        "end": round(segment.end_s, 2),
                        "text": segment.text,
                    }
                    for segment in result.segments[:400]
                ],
            },
            summary=f"Transcribed {result.word_count} words via {provider.name}.",
            modality=Modality.EXTERNAL,
        )

        evidence.metric(
            "speech.duration_s",
            round(result.duration_s, 2),
            summary=f"Recording length {result.duration_s / 60:.1f} minutes",
            modality=Modality.EXTERNAL,
        )

        wpm = result.words_per_minute
        evidence.metric(
            "speech.words_per_minute",
            round(wpm, 1),
            normalized=_pace_score(wpm, self.WPM_LOW, self.WPM_HIGH),
            summary=f"Speaking pace {wpm:.0f} words per minute",
            modality=Modality.EXTERNAL,
        )
        if wpm and wpm > self.WPM_HIGH * 1.25:
            evidence.violation(
                "speech.too_fast",
                f"Delivery averages {wpm:.0f} words per minute, well above the "
                f"{self.WPM_HIGH} wpm an audience can comfortably follow.",
                severity=Severity.MEDIUM,
                modality=Modality.EXTERNAL,
            )
        elif wpm and wpm < self.WPM_LOW * 0.7:
            evidence.violation(
                "speech.too_slow",
                f"Delivery averages only {wpm:.0f} words per minute, which tends "
                "to lose an audience's attention.",
                severity=Severity.LOW,
                modality=Modality.EXTERNAL,
            )

        count, per_hundred, examples = filler_density(text, detected_language)
        evidence.metric(
            "speech.filler_density",
            per_hundred,
            normalized=max(0.0, min(1.0, 1 - (per_hundred - 2) / 6))
            if per_hundred > 2
            else 1.0,
            summary=f"{count} filler word(s), {per_hundred:.1f} per 100 words",
            modality=Modality.EXTERNAL,
        )
        if examples:
            evidence.observation(
                "speech.fillers",
                {"examples": examples[:10], "language": detected_language},
                summary="Most frequent filler words: " + ", ".join(examples[:5]),
            )

        pause_stats = self._pauses(result)
        if pause_stats:
            evidence.metric(
                "speech.pause_ratio",
                pause_stats["ratio"],
                normalized=max(0.0, min(1.0, 1 - abs(pause_stats["ratio"] - 0.10) / 0.25)),
                summary=(
                    f"{pause_stats['ratio']:.0%} of the recording is silence, "
                    f"including {pause_stats['long_pauses']} pause(s) over "
                    f"{self.LONG_PAUSE_S:.0f}s"
                ),
                modality=Modality.EXTERNAL,
            )
            if pause_stats["long_pauses"] > 5:
                evidence.violation(
                    "speech.frequent_long_pauses",
                    f"{pause_stats['long_pauses']} pauses longer than "
                    f"{self.LONG_PAUSE_S:.0f} seconds interrupt the delivery.",
                    severity=Severity.LOW,
                    modality=Modality.EXTERNAL,
                    locator={"timestamps": pause_stats["examples"][:10]},
                )

        if result.confidence:
            evidence.metric(
                "speech.transcription_confidence",
                round(result.confidence, 4),
                normalized=result.confidence,
                summary=f"Transcription confidence {result.confidence:.0%}",
                modality=Modality.EXTERNAL,
            )

        return WorkerResult(
            output={
                "available": True,
                "text": text[:200_000],
                "language": detected_language,
                "duration_s": result.duration_s,
                "words_per_minute": round(wpm, 1),
                "filler_per_100": per_hundred,
                "provider": provider.name,
            },
            cost_usd=float(result.cost_usd),
        )

    def _pauses(self, result) -> dict | None:
        if len(result.segments) < 2 or result.duration_s <= 0:
            return None
        gaps = []
        for previous, current in zip(result.segments, result.segments[1:], strict=False):
            gap = current.start_s - previous.end_s
            if gap > 0.3:
                gaps.append((previous.end_s, round(gap, 2)))
        silence = sum(gap for _, gap in gaps)
        long_pauses = [(at, gap) for at, gap in gaps if gap >= self.LONG_PAUSE_S]
        return {
            "ratio": round(silence / result.duration_s, 4),
            "long_pauses": len(long_pauses),
            "examples": [{"at_s": round(at, 1), "seconds": gap} for at, gap in long_pauses],
        }


@register_worker
class LanguageProfileWorker(BaseWorker):
    name = "i18n.profile"
    version = "0.2.0"
    accepts = (
        AssetKind.MARKDOWN,
        AssetKind.DOCUMENT,
        AssetKind.PDF,
        AssetKind.NOTEBOOK,
    )
    produces = ("lang.detected", "lang.readability", "lang.orthography")
    estimated_duration_s = 1

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        from gradellm.i18n.text import fix_persian_spacing, profile, readability

        asset = ctx.asset
        text = (asset.text if asset else "") or ""
        if not text.strip():
            return WorkerResult()

        text_profile = profile(text)
        evidence.observation(
            "lang.detected",
            {
                "language": text_profile.language,
                "confidence": text_profile.confidence,
                "rtl": text_profile.is_rtl,
                "rtl_ratio": text_profile.rtl_ratio,
                "scripts": text_profile.scripts,
                "mixed_script": text_profile.is_mixed_script,
            },
            summary=(
                f"Language '{text_profile.language}' "
                f"({'RTL' if text_profile.is_rtl else 'LTR'}, "
                f"scripts: {', '.join(text_profile.scripts) or 'none'})"
            ),
        )

        expected = ctx.option("expected_language")
        if (
            expected
            and text_profile.language not in ("und", "")
            and text_profile.language != expected
        ):
            evidence.violation(
                "lang.wrong_language",
                f"The submission appears to be in '{text_profile.language}', "
                f"but '{expected}' was required.",
                severity=Severity.HIGH,
                modality=Modality.RULE,
            )

        scores = readability(text, language=text_profile.language)
        if scores.get("score") is not None:
            evidence.metric(
                "lang.readability",
                scores["score"],
                normalized=min(1.0, scores["score"] / 70),
                summary=(
                    f"Readability {scores['score']} ({scores['grade']}) via {scores['method']}"
                ),
            )

        if text_profile.language == "fa":
            issues = fix_persian_spacing(text)
            if issues:
                by_type: dict[str, int] = {}
                for issue in issues:
                    by_type[issue["type"]] = by_type.get(issue["type"], 0) + 1
                evidence.violation(
                    "lang.orthography",
                    "Persian orthography problems: "
                    + ", ".join(f"{name} x{count}" for name, count in by_type.items())
                    + ".",
                    severity=Severity.LOW,
                    modality=Modality.STATIC,
                    artifacts={"issues": issues[:40]},
                )
            else:
                evidence.satisfaction(
                    "lang.orthography",
                    "Persian orthography (ZWNJ, letter forms, digits, punctuation) is correct.",
                    modality=Modality.STATIC,
                )

        return WorkerResult(
            output={
                "language": text_profile.language,
                "rtl": text_profile.is_rtl,
                "word_count": text_profile.word_count,
                "readability": scores.get("score"),
            }
        )


def _pace_score(wpm: float, low: int, high: int) -> float:
    if not wpm:
        return 0.0
    if low <= wpm <= high:
        return 1.0
    if wpm < low:
        return max(0.0, wpm / low)
    return max(0.0, 1 - (wpm - high) / high)
