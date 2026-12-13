from __future__ import annotations

import os
import re
import subprocess
import tempfile
import wave

import structlog

from gradellm.media.base import (
    MediaProvider,
    SpeechResult,
    TranscriptResult,
    TranscriptSegment,
    register_stt,
    register_tts,
)

logger = structlog.get_logger(__name__)

FILLER_WORDS: dict[str, tuple[str, ...]] = {
    "en": (
        "um",
        "uh",
        "er",
        "ah",
        "like",
        "you know",
        "i mean",
        "basically",
        "actually",
        "sort of",
    ),
    "fa": ("خب", "یعنی", "چیز", "اِ", "آآ", "همون", "اینکه", "دیگه"),
    "ar": ("يعني", "زي", "طيب", "يا عني"),
    "fr": ("euh", "ben", "genre", "voilà"),
    "de": ("ähm", "äh", "halt", "also"),
    "es": ("eh", "este", "o sea", "bueno"),
}


@register_stt
class WhisperStt(MediaProvider):
    name = "whisper"
    version = "0.2.0"
    languages = ("*",)
    requires_packages = ("faster_whisper",)
    priority = 60

    model_size = os.environ.get("GRADELLM_WHISPER_MODEL", "small")

    def __init__(self) -> None:
        self._model = None

    @property
    def model(self):
        if self._model is None:
            from faster_whisper import WhisperModel

            self._model = WhisperModel(
                self.model_size,
                device=os.environ.get("GRADELLM_WHISPER_DEVICE", "cpu"),
                compute_type=os.environ.get("GRADELLM_WHISPER_COMPUTE", "int8"),
            )
        return self._model

    def transcribe(
        self, data: bytes, *, language: str = "", diarize: bool = False
    ) -> TranscriptResult:
        warnings: list[str] = []
        if diarize:
            warnings.append(
                "Speaker diarisation is not supported by the whisper provider; "
                "segments are attributed to a single speaker."
            )

        with tempfile.NamedTemporaryFile(suffix=".media", delete=False) as handle:
            handle.write(data)
            path = handle.name

        try:
            segments_iter, info = self.model.transcribe(
                path,
                language=(language.split("-")[0] if language else None),
                word_timestamps=True,
                vad_filter=True,
            )

            segments: list[TranscriptSegment] = []
            words: list[dict] = []
            for segment in segments_iter:
                segments.append(
                    TranscriptSegment(
                        text=segment.text.strip(),
                        start_s=float(segment.start),
                        end_s=float(segment.end),
                        confidence=_logprob_to_confidence(
                            getattr(segment, "avg_logprob", None)
                        ),
                    )
                )
                for word in getattr(segment, "words", None) or []:
                    words.append(
                        {
                            "word": word.word.strip(),
                            "start": round(float(word.start), 3),
                            "end": round(float(word.end), 3),
                            "probability": round(float(getattr(word, "probability", 0.0)), 4),
                        }
                    )
        finally:
            os.unlink(path)

        text = " ".join(segment.text for segment in segments).strip()
        confidences = [s.confidence for s in segments if s.confidence > 0]
        duration = float(getattr(info, "duration", 0.0)) or (
            segments[-1].end_s if segments else 0.0
        )

        return TranscriptResult(
            text=text,
            segments=segments,
            language=getattr(info, "language", language) or language,
            duration_s=duration,
            confidence=round(sum(confidences) / len(confidences), 4) if confidences else 0.0,
            provider=self.name,
            words=words,
            warnings=warnings,
        )


@register_stt
class VoskStt(MediaProvider):
    name = "vosk"
    version = "0.1.0"
    languages = ("en", "fa", "ar", "fr", "de", "es", "ru", "tr", "hi", "zh")
    requires_packages = ("vosk",)
    priority = 30

    model_root = os.environ.get("GRADELLM_VOSK_MODELS", "/opt/vosk-models")

    def is_available(self) -> bool:
        return super().is_available() and os.path.isdir(self.model_root)

    def unavailable_reason(self) -> str:
        base = super().unavailable_reason()
        if base != "unavailable":
            return base
        return f"no Vosk model directory at {self.model_root}"

    def supports_language(self, language: str) -> bool:
        if not super().supports_language(language):
            return False
        base = (language or "en").split("-")[0]
        return os.path.isdir(os.path.join(self.model_root, base))

    def transcribe(
        self, data: bytes, *, language: str = "", diarize: bool = False
    ) -> TranscriptResult:
        base = (language or "en").split("-")[0]
        model_path = os.path.join(self.model_root, base)
        if not os.path.isdir(model_path):
            return TranscriptResult(
                provider=self.name,
                warnings=[f"No Vosk model installed for language '{base}'."],
            )

        pcm = _to_wav_pcm(data)
        if pcm is None:
            return TranscriptResult(
                provider=self.name,
                warnings=[
                    "Could not convert the audio to 16 kHz mono PCM (is ffmpeg installed?)."
                ],
            )

        try:
            return self._recognize_pcm(pcm, model_path, base)
        finally:
            os.unlink(pcm)

    def _recognize_pcm(self, pcm, model_path, base):
        import json as _json

        from vosk import KaldiRecognizer, Model

        with wave.open(pcm, "rb") as source:
            recogniser = KaldiRecognizer(Model(model_path), source.getframerate())
            recogniser.SetWords(True)
            segments: list[TranscriptSegment] = []
            words: list[dict] = []
            while True:
                frames = source.readframes(4000)
                if not frames:
                    break
                if recogniser.AcceptWaveform(frames):
                    segments.extend(_vosk_segment(_json.loads(recogniser.Result()), words))
            segments.extend(_vosk_segment(_json.loads(recogniser.FinalResult()), words))
            duration = source.getnframes() / source.getframerate()

        text = " ".join(segment.text for segment in segments).strip()
        return TranscriptResult(
            text=text,
            segments=segments,
            language=base,
            duration_s=duration,
            confidence=0.7 if text else 0.0,
            provider=self.name,
            words=words,
        )


@register_tts
class PiperTts(MediaProvider):
    name = "piper"
    version = "0.1.0"
    languages = ("en", "fa", "ar", "fr", "de", "es", "it", "nl", "pl", "pt", "ru", "tr")
    requires_binaries = ("piper",)
    priority = 60

    voice_root = os.environ.get("GRADELLM_PIPER_VOICES", "/opt/piper-voices")

    def synthesise(self, text: str, *, language: str = "", voice: str = "") -> SpeechResult:
        base = (language or "en").split("-")[0]
        model = voice or os.path.join(self.voice_root, f"{base}.onnx")
        if not os.path.exists(model):
            logger.warning("tts.voice_missing", provider=self.name, model=model)
            return SpeechResult(provider=self.name, voice=model)

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as handle:
            output_path = handle.name
        try:
            subprocess.run(
                ["piper", "--model", model, "--output_file", output_path],
                input=text.encode("utf-8"),
                capture_output=True,
                timeout=180,
                check=True,
            )
            with open(output_path, "rb") as handle:
                audio = handle.read()
            with wave.open(output_path, "rb") as source:
                duration = source.getnframes() / source.getframerate()
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, wave.Error) as exc:
            logger.warning("tts.failed", provider=self.name, error=str(exc))
            return SpeechResult(provider=self.name, voice=model)
        finally:
            if os.path.exists(output_path):
                os.unlink(output_path)

        return SpeechResult(
            audio=audio,
            mime_type="audio/wav",
            duration_s=duration,
            provider=self.name,
            voice=os.path.basename(model),
        )


@register_tts
class EspeakTts(MediaProvider):
    name = "espeak"
    version = "0.1.0"
    languages = ("*",)
    requires_binaries = ("espeak-ng",)
    priority = 10

    def synthesise(self, text: str, *, language: str = "", voice: str = "") -> SpeechResult:
        base = voice or (language or "en").split("-")[0]
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as handle:
            output_path = handle.name
        try:
            subprocess.run(
                ["espeak-ng", "-v", base, "-w", output_path, text],
                capture_output=True,
                timeout=120,
                check=True,
            )
            with open(output_path, "rb") as handle:
                audio = handle.read()
            with wave.open(output_path, "rb") as source:
                duration = source.getnframes() / source.getframerate()
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, wave.Error) as exc:
            logger.warning("tts.failed", provider=self.name, error=str(exc))
            return SpeechResult(provider=self.name, voice=base)
        finally:
            if os.path.exists(output_path):
                os.unlink(output_path)

        return SpeechResult(
            audio=audio,
            mime_type="audio/wav",
            duration_s=duration,
            provider=self.name,
            voice=base,
        )


def _logprob_to_confidence(avg_logprob: float | None) -> float:
    if avg_logprob is None:
        return 0.0
    return max(0.0, min(1.0, 1.0 + float(avg_logprob)))


def _vosk_segment(payload: dict, words_out: list[dict]) -> list[TranscriptSegment]:
    text = (payload.get("text") or "").strip()
    if not text:
        return []
    result = payload.get("result") or []
    for word in result:
        words_out.append(
            {
                "word": word.get("word", ""),
                "start": round(float(word.get("start", 0.0)), 3),
                "end": round(float(word.get("end", 0.0)), 3),
                "probability": round(float(word.get("conf", 0.0)), 4),
            }
        )
    start = float(result[0]["start"]) if result else 0.0
    end = float(result[-1]["end"]) if result else 0.0
    confidences = [float(word.get("conf", 0.0)) for word in result]
    return [
        TranscriptSegment(
            text=text,
            start_s=start,
            end_s=end,
            confidence=round(sum(confidences) / len(confidences), 4) if confidences else 0.0,
        )
    ]


def _to_wav_pcm(data: bytes) -> str | None:
    import shutil

    if not shutil.which("ffmpeg"):
        return None
    with tempfile.NamedTemporaryFile(suffix=".in", delete=False) as source:
        source.write(data)
        source_path = source.name
    output_path = source_path + ".wav"
    try:
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                source_path,
                "-ac",
                "1",
                "-ar",
                "16000",
                "-f",
                "wav",
                output_path,
            ],
            capture_output=True,
            timeout=600,
            check=True,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        if os.path.exists(output_path):
            os.unlink(output_path)
        return None
    finally:
        os.unlink(source_path)
    return output_path


def filler_density(text: str, language: str) -> tuple[int, float, list[str]]:
    from gradellm.i18n.text import normalize
    from gradellm.i18n.text import words as tokenise

    fillers = FILLER_WORDS.get((language or "en").split("-")[0], FILLER_WORDS["en"])
    normalised = normalize(text).casefold()
    total_words = max(1, len(tokenise(normalised)))

    found: list[str] = []
    count = 0
    for filler in fillers:
        pattern = rf"(?<!\w){re.escape(filler.casefold())}(?!\w)"
        hits = len(re.findall(pattern, normalised))
        if hits:
            count += hits
            found.append(f"{filler} x{hits}")

    return count, round(count / total_words * 100, 2), found
