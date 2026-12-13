from __future__ import annotations

import posixpath
from collections import Counter

from gradellm.core.enums import AssetKind, Modality, Severity
from gradellm.evidence.builder import EvidenceBuilder
from gradellm.workers.base import (
    BaseWorker,
    WorkerContext,
    WorkerResult,
    asset_bytes,
    register_worker,
)

SIGNATURES: tuple[tuple[bytes, int, str, tuple[str, ...]], ...] = (
    (b"%PDF-", 0, "PDF document", (".pdf",)),
    (b"\x89PNG\r\n\x1a\n", 0, "PNG image", (".png",)),
    (b"\xff\xd8\xff", 0, "JPEG image", (".jpg", ".jpeg")),
    (b"GIF87a", 0, "GIF image", (".gif",)),
    (b"GIF89a", 0, "GIF image", (".gif",)),
    (b"RIFF", 0, "RIFF container (WebP, WAV or AVI)", (".webp", ".wav", ".avi")),
    (b"\x1f\x8b", 0, "gzip stream", (".gz", ".tgz", ".gzip")),
    (b"BZh", 0, "bzip2 archive", (".bz2",)),
    (b"\xfd7zXZ\x00", 0, "xz archive", (".xz",)),
    (b"7z\xbc\xaf\x27\x1c", 0, "7-Zip archive", (".7z",)),
    (b"Rar!\x1a\x07", 0, "RAR archive", (".rar",)),
    (b"ustar", 257, "tar archive", (".tar",)),
    (b"OggS", 0, "Ogg media", (".ogg", ".oga", ".ogv", ".opus")),
    (b"fLaC", 0, "FLAC audio", (".flac",)),
    (b"ID3", 0, "MP3 audio", (".mp3",)),
    (b"ftyp", 4, "ISO base media (MP4, MOV or M4A)", (".mp4", ".mov", ".m4a", ".m4v")),
    (b"\x00\x00\x01\xba", 0, "MPEG program stream", (".mpg", ".mpeg")),
    (b"\x1aE\xdf\xa3", 0, "Matroska media", (".mkv", ".webm")),
    (b"SQLite format 3\x00", 0, "SQLite database", (".sqlite", ".db", ".sqlite3")),
    (b"\x7fELF", 0, "ELF executable", (".so", ".elf", ".bin", "")),
    (b"MZ", 0, "Windows executable", (".exe", ".dll")),
    (b"\xca\xfe\xba\xbe", 0, "Java class file", (".class",)),
    (b"dex\n", 0, "Android dex bytecode", (".dex",)),
    (b"wOFF", 0, "WOFF font", (".woff",)),
    (b"wOF2", 0, "WOFF2 font", (".woff2",)),
    (b"\x00\x01\x00\x00\x00", 0, "TrueType font", (".ttf",)),
    (b"OTTO", 0, "OpenType font", (".otf",)),
    (b"AC10", 0, "AutoCAD DWG drawing", (".dwg",)),
    (b"8BPS", 0, "Photoshop document", (".psd",)),
    (b"bplist00", 0, "binary property list", (".plist",)),
)

ZIP_MEMBER_HINTS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("word/document.xml", "Word document", (".docx",)),
    ("xl/workbook.xml", "Excel workbook", (".xlsx", ".xlsm")),
    ("ppt/presentation.xml", "PowerPoint presentation", (".pptx",)),
    ("AndroidManifest.xml", "Android package", (".apk",)),
    ("META-INF/MANIFEST.MF", "Java archive", (".jar", ".war")),
    ("mimetype", "OpenDocument or EPUB container", (".odt", ".ods", ".odp", ".epub")),
)

TEXT_HINTS: tuple[tuple[str, str], ...] = (
    ("<?xml", "XML document"),
    ("<!doctype html", "HTML document"),
    ("<html", "HTML document"),
    ("<svg", "SVG image"),
    ("{", "JSON or JSON-like text"),
    ("---", "YAML document or front matter"),
    ("#!/", "script with a shebang"),
    ("solid ", "ASCII STL mesh"),
    ("ISO-10303", "STEP CAD model"),
)


@register_worker
class TriageWorker(BaseWorker):
    name = "asset.triage"
    version = "0.1.0"
    accepts = (AssetKind.UNKNOWN,)
    produces = (
        "triage.identified_as",
        "triage.extension_mismatch",
        "triage.size_bytes",
        "triage.encoding",
        "triage.line_endings",
    )
    estimated_duration_s = 1

    SAMPLE = 64 * 1024

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        data = asset_bytes(ctx.asset)
        path = ctx.asset.path if ctx.asset else ""
        extension = posixpath.splitext(path)[1].lower()

        evidence.metric("triage.size_bytes", float(len(data)), summary=f"{len(data):,} bytes")
        if not data:
            evidence.violation(
                "triage.empty_file",
                "The file is zero bytes. Whatever was meant to be submitted did not arrive.",
                severity=Severity.HIGH,
                modality=Modality.STATIC,
            )
            return WorkerResult(output={"identified_as": "empty", "size": 0})

        identified, expected = self._identify(data)
        evidence.observation(
            "triage.identified_as",
            {"identified_as": identified, "extension": extension, "bytes": len(data)},
            summary=(
                f"The contents look like a {identified}."
                if identified != "unrecognised binary data"
                else (
                    "The contents match no format this worker recognises, so nothing "
                    "downstream can be expected to read it either."
                )
            ),
        )

        if expected and extension and extension not in expected:
            evidence.violation(
                "triage.extension_mismatch",
                (
                    f"The name ends in {extension} but the bytes are a {identified}. "
                    "Every tool that opens it by extension will open it wrongly."
                ),
                severity=Severity.MEDIUM,
                modality=Modality.STATIC,
                locator={"path": path, "expected": list(expected)},
            )
        elif expected and extension:
            evidence.satisfaction(
                "triage.extension_matches",
                f"The extension {extension} matches the contents.",
                modality=Modality.STATIC,
            )
        elif not extension:
            evidence.observation(
                "triage.no_extension",
                {"path": path},
                summary=(
                    f"The file has no extension. Its contents look like a {identified}, "
                    "which is the only signal available."
                ),
            )

        sample = data[: self.SAMPLE]
        binary = b"\x00" in sample
        if binary:
            evidence.observation(
                "triage.encoding",
                {"binary": True},
                summary="The file contains null bytes, so it is binary rather than text.",
            )
            return WorkerResult(output={"identified_as": identified, "size": len(data)})

        encoding, confidence = self._encoding(sample)
        evidence.observation(
            "triage.encoding",
            {"binary": False, "encoding": encoding, "confidence": round(confidence, 2)},
            summary=f"Decodes as {encoding} (confidence {confidence:.0%}).",
        )
        if encoding.lower() not in {"utf-8", "ascii"} and confidence >= 0.6:
            evidence.violation(
                "triage.non_utf8",
                (
                    f"The text is {encoding}, not UTF-8. Read as UTF-8 by anything downstream "
                    "it turns into replacement characters, which is how accented and "
                    "non-Latin text disappears from a grade."
                ),
                severity=Severity.MEDIUM,
                modality=Modality.STATIC,
            )

        if sample.startswith(b"\xef\xbb\xbf"):
            evidence.violation(
                "triage.utf8_bom",
                (
                    "The file starts with a UTF-8 byte order mark. Shell scripts, JSON "
                    "parsers and compilers routinely choke on those three bytes."
                ),
                severity=Severity.LOW,
                modality=Modality.STATIC,
            )

        endings = Counter()
        endings["crlf"] = sample.count(b"\r\n")
        endings["lf"] = sample.count(b"\n") - endings["crlf"]
        endings["cr"] = sample.count(b"\r") - endings["crlf"]
        present = {name: count for name, count in endings.items() if count > 0}
        if present:
            evidence.observation(
                "triage.line_endings",
                present,
                summary=", ".join(
                    f"{name.upper()} x{count}" for name, count in present.items()
                ),
            )
        if len(present) > 1:
            evidence.violation(
                "triage.mixed_line_endings",
                (
                    "The file mixes line endings ("
                    + ", ".join(f"{name.upper()} x{count}" for name, count in present.items())
                    + "), which makes every diff against it noisier than the change itself."
                ),
                severity=Severity.LOW,
                modality=Modality.STATIC,
            )

        return WorkerResult(
            output={
                "identified_as": identified,
                "size": len(data),
                "encoding": encoding,
                "line_endings": present,
            }
        )

    def _identify(self, data: bytes) -> tuple[str, tuple[str, ...]]:
        for magic, offset, label, extensions in SIGNATURES:
            if data[offset : offset + len(magic)] == magic:
                return label, extensions

        if data[:2] == b"PK":
            member = self._zip_hint(data)
            if member:
                return member
            return "zip archive", (".zip",)

        head = data[:4096].decode("utf-8", errors="ignore").lstrip().lower()
        for prefix, label in TEXT_HINTS:
            if head.startswith(prefix):
                return label, ()

        try:
            data[: self.SAMPLE].decode("utf-8")
        except UnicodeDecodeError:
            return "unrecognised binary data", ()
        return "plain text", ()

    @staticmethod
    def _zip_hint(data: bytes) -> tuple[str, tuple[str, ...]] | None:
        import io
        import zipfile

        buffer = io.BytesIO(data)
        if not zipfile.is_zipfile(buffer):
            return None
        buffer.seek(0)
        try:
            with zipfile.ZipFile(buffer) as archive:
                names = set(archive.namelist())
        except (zipfile.BadZipFile, OSError, RuntimeError):
            return None
        for member, label, extensions in ZIP_MEMBER_HINTS:
            if member in names or any(name.endswith(member) for name in names):
                return label, extensions
        return None

    @staticmethod
    def _encoding(sample: bytes) -> tuple[str, float]:
        try:
            sample.decode("ascii")
            return "ascii", 1.0
        except UnicodeDecodeError:
            pass
        try:
            sample.decode("utf-8")
            return "utf-8", 1.0
        except UnicodeDecodeError:
            pass
        import chardet

        guess = chardet.detect(sample)
        return str(guess.get("encoding") or "unknown"), float(guess.get("confidence") or 0.0)


__all__ = ["TriageWorker"]
