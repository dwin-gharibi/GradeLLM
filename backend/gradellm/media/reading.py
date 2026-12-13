from __future__ import annotations

import io
import os
import subprocess
import tempfile
import wave
from pathlib import Path

from gradellm.core.exceptions import ConfigurationError
from gradellm.media.attachments import MediaAttachment

SAMPLE_SECONDS = 30


def read_media(item: MediaAttachment, mode: str) -> tuple[list[MediaAttachment], str]:
    if mode == "native" or item.mime_type.startswith("image/"):
        return [item], ""
    if mode != "sampled":
        raise ConfigurationError("Choose native or sampled media evidence.")
    demuxer = {
        "audio/mpeg": "mp3",
        "audio/wav": "wav",
        "audio/x-wav": "wav",
        "video/mp4": "mov",
        "video/webm": "matroska",
    }[item.mime_type]
    with tempfile.TemporaryDirectory(prefix="gradellm-media-") as directory:
        root = Path(directory)
        source = root / "input"
        source.write_bytes(item.data)
        command = [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-max_alloc",
            "67108864",
            "-threads",
            "1",
            "-filter_threads",
            "1",
            "-protocol_whitelist",
            "file",
            "-f",
            demuxer,
            "-i",
            str(source),
            "-t",
            str(SAMPLE_SECONDS),
        ]
        if item.mime_type.startswith("video/"):
            target = root / "frame-%02d.jpg"
            command += [
                "-an",
                "-vf",
                r"select=isnan(prev_selected_t)+gte(t-prev_selected_t\,4),scale=480:480:force_original_aspect_ratio=decrease",
                "-fps_mode",
                "vfr",
                "-frames:v",
                "8",
                "-threads",
                "1",
                str(target),
            ]
        else:
            target = root / "speech.wav"
            command += ["-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(target)]
        try:
            subprocess.run(
                command,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
                timeout=20,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise ConfigurationError(
                f"Could not sample {item.path}. Verify the file and the FFmpeg installation."
            ) from exc
        if item.mime_type.startswith("video/"):
            frames = [
                MediaAttachment(f"{item.path} frame {index}", "image/jpeg", path.read_bytes())
                for index, path in enumerate(sorted(root.glob("frame-*.jpg")), 1)
            ]
            if not frames:
                raise ConfigurationError(f"No visual frame could be read from {item.path}.")
            return (
                frames,
                f"{len(frames)} visual frames sampled at four-second intervals within the first 30 seconds. Audio and intervening motion were outside this visual sample.",
            )

        from gradellm.media.base import stt_registry

        language = os.environ.get("GRADELLM_TRANSCRIPT_LANGUAGE", "en")
        provider = stt_registry.get("vosk")
        if not provider.is_available() or not provider.supports_language(language):
            raise ConfigurationError(
                f"Sampled speech requires an installed Vosk model for {language}. Choose native media or upload a transcript."
            )
        audio_bytes = target.read_bytes()
        with wave.open(io.BytesIO(audio_bytes), "rb") as audio:
            duration = audio.getnframes() / audio.getframerate()
        try:
            result = provider.transcribe(audio_bytes, language=language)
        except (OSError, RuntimeError, ValueError) as exc:
            raise ConfigurationError(
                f"The speech recognizer could not transcribe {item.path}."
            ) from exc
        if not result.text.strip():
            raise ConfigurationError(f"The speech recognizer found no words in {item.path}.")
        return (
            [],
            f"Vosk speech transcript ({language}, first {duration:.1f} seconds).\n{result.text}",
        )
