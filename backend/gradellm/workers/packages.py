from __future__ import annotations

import io
import plistlib
import posixpath
import re
import tarfile
import zipfile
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

JUNK_PATTERNS = (
    re.compile(r"(^|/)__MACOSX/"),
    re.compile(r"(^|/)\.DS_Store$"),
    re.compile(r"(^|/)Thumbs\.db$"),
    re.compile(r"(^|/)desktop\.ini$"),
)

NESTED_SUFFIXES = (".zip", ".tar", ".tar.gz", ".tgz", ".rar", ".7z", ".jar", ".war")

VENDOR_PATTERN = re.compile(
    r"(^|/)(node_modules|\.venv|venv|__pycache__|vendor|target|dist|build|\.next|\.git)/"
)


class ArchiveEntry:
    __slots__ = ("compressed", "encrypted", "is_dir", "is_link", "name", "size")

    def __init__(
        self,
        name: str,
        size: int,
        compressed: int,
        *,
        is_dir: bool = False,
        is_link: bool = False,
        encrypted: bool = False,
    ) -> None:
        self.name = name
        self.size = size
        self.compressed = compressed
        self.is_dir = is_dir
        self.is_link = is_link
        self.encrypted = encrypted


def escapes_root(name: str) -> bool:
    if name.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:[\\/]", name):
        return True
    normalised = posixpath.normpath(name.replace("\\", "/"))
    return normalised == ".." or normalised.startswith("../")


@register_worker
class ArchiveWorker(BaseWorker):
    name = "archive.inspect"
    version = "0.1.0"
    accepts = (AssetKind.ARCHIVE, AssetKind.REPOSITORY)
    produces = (
        "archive.entries",
        "archive.uncompressed_bytes",
        "archive.compression_ratio",
        "archive.path_escape",
        "archive.nested_archives",
        "archive.junk_entries",
        "archive.top_level_entries",
    )
    estimated_duration_s = 3

    MAX_ENTRIES = 20_000
    RATIO_ALARM = 200.0

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        data = asset_bytes(ctx.asset)
        if not data:
            evidence.observation("archive.empty", {}, summary="The archive had no bytes.")
            return WorkerResult(output={"entries": 0})

        entries, kind, error = self._read(data)
        if error:
            evidence.error("archive.unreadable", error)
            return WorkerResult(output={"entries": 0})

        evidence.observation(
            "archive.format", {"format": kind}, summary=f"Read as a {kind} archive."
        )

        files = [entry for entry in entries if not entry.is_dir]
        uncompressed = sum(entry.size for entry in files)
        compressed = sum(entry.compressed for entry in files) or len(data)

        evidence.metric(
            "archive.entries", float(len(files)), summary=f"{len(files)} file entr(ies)"
        )
        evidence.metric(
            "archive.uncompressed_bytes",
            float(uncompressed),
            summary=f"{uncompressed:,} bytes once expanded",
        )

        ratio = uncompressed / compressed if compressed else 0.0
        evidence.metric(
            "archive.compression_ratio",
            round(ratio, 2),
            summary=f"Expands {ratio:.1f}x on disk",
        )
        if ratio >= self.RATIO_ALARM and uncompressed > 50 * 1024 * 1024:
            evidence.violation(
                "archive.expansion_bomb",
                (
                    f"This archive is {compressed:,} bytes on disk and {uncompressed:,} bytes "
                    f"expanded, a {ratio:.0f}x ratio. Nothing here unpacks it, but anything "
                    "downstream that does should be given a ceiling first."
                ),
                severity=Severity.HIGH,
                modality=Modality.STATIC,
            )

        escaping = [entry.name for entry in entries if escapes_root(entry.name)]
        if escaping:
            evidence.violation(
                "archive.path_escape",
                (
                    f"{len(escaping)} entr(ies) resolve outside the extraction directory "
                    f"(first: {escaping[0]}). Extracted naively, those overwrite files "
                    "elsewhere on the machine."
                ),
                severity=Severity.CRITICAL,
                modality=Modality.STATIC,
                locator={"entries": escaping[:10]},
            )
        else:
            evidence.satisfaction(
                "archive.paths_contained",
                "Every entry stays inside the extraction directory.",
                modality=Modality.STATIC,
            )

        links = [entry.name for entry in entries if entry.is_link]
        if links:
            evidence.violation(
                "archive.symlinks",
                (
                    f"{len(links)} entr(ies) are links (first: {links[0]}). A link in an "
                    "archive is a way to reach a file the archive does not contain."
                ),
                severity=Severity.HIGH,
                modality=Modality.STATIC,
                locator={"entries": links[:10]},
            )

        encrypted = [entry.name for entry in entries if entry.encrypted]
        if encrypted:
            evidence.violation(
                "archive.encrypted_entries",
                (
                    f"{len(encrypted)} entr(ies) are password protected, so their contents "
                    "cannot be read or graded."
                ),
                severity=Severity.HIGH,
                modality=Modality.STATIC,
            )

        nested = [entry.name for entry in files if entry.name.lower().endswith(NESTED_SUFFIXES)]
        evidence.metric(
            "archive.nested_archives",
            float(len(nested)),
            summary=f"{len(nested)} archive(s) inside the archive",
        )
        if nested:
            evidence.observation(
                "archive.nested",
                {"entries": nested[:10]},
                summary=(
                    f"{len(nested)} nested archive(s); the work may be a layer further down "
                    f"than it looks (e.g. {nested[0]})."
                ),
            )

        junk = [
            entry.name
            for entry in entries
            if any(pattern.search(entry.name) for pattern in JUNK_PATTERNS)
        ]
        evidence.metric(
            "archive.junk_entries",
            float(len(junk)),
            normalized=1.0 if not junk else max(0.0, 1 - len(junk) / max(1, len(files))),
            summary=f"{len(junk)} operating-system metadata entr(ies)",
        )

        vendored = [entry.name for entry in files if VENDOR_PATTERN.search(entry.name)]
        if vendored:
            evidence.violation(
                "archive.vendored_directories",
                (
                    f"{len(vendored)} entr(ies) are dependency or build output "
                    f"(e.g. {vendored[0]}), which inflates the archive without adding work "
                    "to read."
                ),
                severity=Severity.LOW,
                modality=Modality.STATIC,
            )

        top_level = Counter(entry.name.replace("\\", "/").split("/")[0] for entry in entries)
        top_level.pop("", None)
        evidence.metric(
            "archive.top_level_entries",
            float(len(top_level)),
            summary=f"{len(top_level)} top-level entr(ies): "
            + ", ".join(name for name, _ in top_level.most_common(6)),
        )
        if len(top_level) > 12:
            evidence.violation(
                "archive.no_root_directory",
                (
                    f"The archive spills {len(top_level)} entries into whatever directory it "
                    "is opened in rather than one folder of its own."
                ),
                severity=Severity.LOW,
                modality=Modality.STATIC,
            )

        extensions = Counter(
            posixpath.splitext(entry.name)[1].lower() for entry in files if "." in entry.name
        )
        if extensions:
            evidence.observation(
                "archive.contents",
                {"extensions": dict(extensions.most_common(15))},
                summary="Most common file types: "
                + ", ".join(
                    f"{ext or 'none'} x{count}" for ext, count in extensions.most_common(6)
                ),
            )

        return WorkerResult(
            output={
                "format": kind,
                "entries": len(files),
                "uncompressed_bytes": uncompressed,
                "compression_ratio": round(ratio, 2),
                "escaping": len(escaping),
                "nested": len(nested),
                "junk": len(junk),
            }
        )

    def _read(self, data: bytes) -> tuple[list[ArchiveEntry], str, str]:
        buffer = io.BytesIO(data)
        if zipfile.is_zipfile(buffer):
            buffer.seek(0)
            try:
                with zipfile.ZipFile(buffer) as archive:
                    entries = [
                        ArchiveEntry(
                            info.filename,
                            info.file_size,
                            info.compress_size,
                            is_dir=info.is_dir(),
                            encrypted=bool(info.flag_bits & 0x1),
                        )
                        for info in archive.infolist()[: self.MAX_ENTRIES]
                    ]
                return entries, "zip", ""
            except (zipfile.BadZipFile, OSError, RuntimeError) as exc:
                return [], "zip", f"The zip could not be read: {type(exc).__name__}: {exc}"

        buffer.seek(0)
        try:
            with tarfile.open(fileobj=buffer, mode="r:*") as archive:
                entries = []
                for member in archive:
                    entries.append(
                        ArchiveEntry(
                            member.name,
                            member.size,
                            member.size,
                            is_dir=member.isdir(),
                            is_link=member.issym() or member.islnk(),
                        )
                    )
                    if len(entries) >= self.MAX_ENTRIES:
                        break
            return entries, "tar", ""
        except (tarfile.TarError, OSError, EOFError) as exc:
            return (
                [],
                "unknown",
                (
                    f"This file is neither a readable zip nor a readable tar: "
                    f"{type(exc).__name__}: {exc}"
                ),
            )


@register_worker
class SlidesWorker(BaseWorker):
    name = "slides.inspect"
    version = "0.2.0"
    accepts = (AssetKind.SLIDES,)
    produces = (
        "slides.count",
        "slides.words",
        "slides.words_per_slide",
        "slides.empty_slides",
        "slides.dense_slides",
        "slides.images",
        "slides.notes_coverage",
        "slides.titled",
    )
    estimated_duration_s = 3

    DENSE_WORDS = 120
    SPARSE_WORDS = 5

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        data = asset_bytes(ctx.asset)
        if not data:
            evidence.observation("slides.empty", {}, summary="The deck had no bytes.")
            return WorkerResult(output={"slides": 0})

        try:
            from pptx import Presentation

            from gradellm.workers.office import check_office_package

            check_office_package(data)
            deck = Presentation(io.BytesIO(data))
        except Exception as exc:
            evidence.error(
                "slides.parse_failed",
                f"This file could not be opened as a presentation: {type(exc).__name__}: {exc}",
            )
            return WorkerResult(output={"slides": 0})

        slides = list(deck.slides)
        evidence.metric("slides.count", float(len(slides)), summary=f"{len(slides)} slide(s)")
        if not slides:
            evidence.violation(
                "slides.no_slides",
                "The presentation opens but contains no slides.",
                severity=Severity.HIGH,
                modality=Modality.STATIC,
            )
            return WorkerResult(output={"slides": 0})

        excerpts = []
        total_words = 0
        images = 0
        empty: list[int] = []
        dense: list[dict] = []
        with_notes = 0
        titled = 0

        for index, slide in enumerate(slides, start=1):
            words = 0
            for shape in slide.shapes:
                if type(shape).__name__ in {"Picture", "Movie"}:
                    images += 1
                if shape.has_text_frame:
                    words += len(shape.text_frame.text.split())
                    if len(excerpts) < 200 and shape.text_frame.text.strip():
                        excerpts.append(f"Slide {index}: {shape.text_frame.text[:1000]}")
            total_words += words

            title = getattr(slide.shapes, "title", None)
            if title is not None and title.has_text_frame and title.text_frame.text.strip():
                titled += 1

            if words <= self.SPARSE_WORDS:
                empty.append(index)
            if words >= self.DENSE_WORDS:
                dense.append({"slide": index, "words": words})

            if slide.has_notes_slide:
                notes = slide.notes_slide.notes_text_frame
                if notes is not None and notes.text.strip():
                    with_notes += 1

        evidence.metric("slides.words", float(total_words), summary=f"{total_words} word(s)")
        per_slide = total_words / len(slides)
        evidence.metric(
            "slides.words_per_slide",
            round(per_slide, 1),
            normalized=1.0
            if 15 <= per_slide <= 90
            else max(0.0, 1 - abs(per_slide - 50) / 120),
            summary=f"{per_slide:.0f} words per slide on average",
        )
        evidence.metric("slides.images", float(images), summary=f"{images} picture(s)")

        if empty:
            evidence.violation(
                "slides.empty_slides",
                (
                    f"{len(empty)} slide(s) carry {self.SPARSE_WORDS} words or fewer "
                    f"(slide {empty[0]} first). A slide with nothing on it is either a "
                    "section break or an unfinished one, and the deck cannot say which."
                ),
                severity=Severity.LOW,
                modality=Modality.STATIC,
                locator={"slides": empty[:15]},
            )

        if dense:
            evidence.violation(
                "slides.dense_slides",
                (
                    f"{len(dense)} slide(s) hold {self.DENSE_WORDS}+ words "
                    f"(slide {dense[0]['slide']} has {dense[0]['words']}). Past that point "
                    "the audience is reading instead of listening."
                ),
                severity=Severity.MEDIUM,
                modality=Modality.STATIC,
                locator={"slides": dense[:15]},
            )

        coverage = with_notes / len(slides)
        evidence.metric(
            "slides.notes_coverage",
            round(coverage, 3),
            normalized=coverage,
            summary=f"{with_notes} of {len(slides)} slide(s) have speaker notes",
        )

        title_ratio = titled / len(slides)
        evidence.metric(
            "slides.titled",
            round(title_ratio, 3),
            normalized=title_ratio,
            summary=f"{titled} of {len(slides)} slide(s) have a title",
        )
        if title_ratio < 0.5:
            evidence.violation(
                "slides.untitled",
                (
                    f"Only {titled} of {len(slides)} slide(s) have a title placeholder filled "
                    "in, so the deck has no outline and no accessible headings."
                ),
                severity=Severity.MEDIUM,
                modality=Modality.STATIC,
            )

        return WorkerResult(
            output={
                "slides": len(slides),
                "words": total_words,
                "text": "\n".join(excerpts)[:60_000],
                "images": images,
                "empty": len(empty),
                "dense": len(dense),
                "notes_coverage": round(coverage, 3),
            }
        )


@register_worker
class MobileBundleWorker(BaseWorker):
    name = "bundle.inspect"
    version = "0.1.0"
    accepts = (AssetKind.MOBILE_APP,)
    produces = (
        "bundle.platform",
        "bundle.entries",
        "bundle.native_libraries",
        "bundle.signed",
        "bundle.identifier",
        "bundle.permissions",
    )
    estimated_duration_s = 3

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        data = asset_bytes(ctx.asset)
        if not data:
            evidence.observation("bundle.empty", {}, summary="The bundle had no bytes.")
            return WorkerResult(output={"entries": 0})

        buffer = io.BytesIO(data)
        if not zipfile.is_zipfile(buffer):
            evidence.error(
                "bundle.unreadable",
                "An APK or IPA is a zip container, and this file is not one.",
            )
            return WorkerResult(output={"entries": 0})

        buffer.seek(0)
        platform = "unknown"
        names: list[str] = []
        try:
            with zipfile.ZipFile(buffer) as archive:
                names = archive.namelist()
                platform = self._platform(names)
                evidence.observation(
                    "bundle.platform",
                    {"platform": platform},
                    summary=f"Recognised as {platform}.",
                )
                evidence.metric(
                    "bundle.entries", float(len(names)), summary=f"{len(names)} entr(ies)"
                )

                natives = [
                    name for name in names if name.endswith(".so") or ".framework/" in name
                ]
                evidence.metric(
                    "bundle.native_libraries",
                    float(len(natives)),
                    summary=f"{len(natives)} native librar(ies)",
                )

                signed = any(
                    name.startswith("META-INF/")
                    and name.endswith((".RSA", ".DSA", ".EC", ".SF"))
                    for name in names
                ) or any("_CodeSignature/" in name for name in names)
                if signed:
                    evidence.satisfaction(
                        "bundle.signed", "The bundle carries a signature block."
                    )
                else:
                    evidence.violation(
                        "bundle.unsigned",
                        (
                            "No signature block is present, so the bundle cannot be installed "
                            "on a device as it stands."
                        ),
                        severity=Severity.MEDIUM,
                        modality=Modality.STATIC,
                    )

                if platform == "ios":
                    self._ios(archive, names, evidence)
                else:
                    self._android(archive, names, evidence)

                dex = [name for name in names if name.endswith(".dex")]
                if dex:
                    evidence.metric(
                        "bundle.dex_files",
                        float(len(dex)),
                        summary=f"{len(dex)} dex file(s)",
                    )
        except (zipfile.BadZipFile, OSError, RuntimeError) as exc:
            evidence.error(
                "bundle.unreadable",
                f"The bundle could not be read: {type(exc).__name__}: {exc}",
            )
            return WorkerResult(output={"entries": 0})

        return WorkerResult(output={"platform": platform, "entries": len(names)})

    @staticmethod
    def _platform(names: list[str]) -> str:
        if any(name.endswith("AndroidManifest.xml") for name in names):
            return "android"
        if any(name.startswith("Payload/") for name in names):
            return "ios"
        return "unknown"

    def _ios(
        self, archive: zipfile.ZipFile, names: list[str], evidence: EvidenceBuilder
    ) -> None:
        plists = [
            name
            for name in names
            if name.startswith("Payload/") and name.endswith(".app/Info.plist")
        ]
        if not plists:
            evidence.violation(
                "bundle.no_info_plist",
                "No Info.plist was found inside Payload/, so the app declares nothing.",
                severity=Severity.HIGH,
                modality=Modality.STATIC,
            )
            return
        try:
            info = plistlib.loads(archive.read(plists[0]))
        except Exception as exc:
            evidence.error(
                "bundle.plist_unreadable",
                f"Info.plist could not be parsed: {type(exc).__name__}: {exc}",
            )
            return

        identifier = str(info.get("CFBundleIdentifier", ""))
        if identifier:
            evidence.observation(
                "bundle.identifier",
                {
                    "identifier": identifier,
                    "version": str(info.get("CFBundleShortVersionString", "")),
                    "build": str(info.get("CFBundleVersion", "")),
                },
                summary=f"{identifier} "
                f"{info.get('CFBundleShortVersionString', '')}".strip(),
            )
        usage = sorted(key for key in info if key.endswith("UsageDescription"))
        if usage:
            evidence.observation(
                "bundle.permissions",
                {"keys": usage},
                summary=f"Declares {len(usage)} privacy usage description(s).",
            )
        if info.get("NSAppTransportSecurity", {}).get("NSAllowsArbitraryLoads"):
            evidence.violation(
                "bundle.cleartext_allowed",
                (
                    "App Transport Security is disabled wholesale, so the app is permitted "
                    "to talk to any server over plain HTTP."
                ),
                severity=Severity.HIGH,
                modality=Modality.STATIC,
            )

    def _android(
        self, archive: zipfile.ZipFile, names: list[str], evidence: EvidenceBuilder
    ) -> None:
        manifest = next((name for name in names if name.endswith("AndroidManifest.xml")), "")
        if not manifest:
            return
        try:
            raw = archive.read(manifest)
        except (KeyError, OSError, RuntimeError):
            return

        text = raw.decode("utf-8", errors="ignore")
        if raw[:4] == b"\x03\x00\x08\x00":
            permissions = sorted(set(re.findall(r"android\.permission\.[A-Z_]+", text)))
            evidence.observation(
                "bundle.manifest_binary",
                {"bytes": len(raw)},
                summary=(
                    "The manifest is Android's binary XML. Permission names are recoverable "
                    "from its string pool; the rest needs aapt."
                ),
            )
        else:
            permissions = sorted(
                set(re.findall(r'android:name="([^"]+\.permission\.[^"]+)"', text))
            )
            package = re.search(r'package="([^"]+)"', text)
            if package:
                evidence.observation(
                    "bundle.identifier",
                    {"identifier": package.group(1)},
                    summary=package.group(1),
                )

        if permissions:
            evidence.observation(
                "bundle.permissions",
                {"permissions": permissions[:40]},
                summary=f"Requests {len(permissions)} permission(s): "
                + ", ".join(p.rsplit(".", 1)[-1] for p in permissions[:8]),
            )
            dangerous = [
                p
                for p in permissions
                if p.rsplit(".", 1)[-1]
                in {
                    "READ_SMS",
                    "RECEIVE_SMS",
                    "READ_CONTACTS",
                    "RECORD_AUDIO",
                    "ACCESS_FINE_LOCATION",
                    "READ_CALL_LOG",
                    "CAMERA",
                }
            ]
            if dangerous:
                evidence.observation(
                    "bundle.sensitive_permissions",
                    {"permissions": dangerous},
                    summary=(
                        f"{len(dangerous)} permission(s) reach personal data: "
                        + ", ".join(p.rsplit(".", 1)[-1] for p in dangerous[:6])
                        + ". Worth checking each is used for something the brief asked for."
                    ),
                )


__all__ = ["ArchiveWorker", "MobileBundleWorker", "SlidesWorker"]
