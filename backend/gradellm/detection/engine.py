from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

import structlog

from gradellm.core.enums import AssetKind
from gradellm.core.registry import Registry

logger = structlog.get_logger(__name__)


@dataclass
class Detection:
    kind: str = AssetKind.UNKNOWN
    language: str = ""
    mime_type: str = ""
    confidence: float = 0.0
    metadata: dict = field(default_factory=dict)


EXTENSION_MAP: dict[str, tuple[str, str, str]] = {
    ".py": (AssetKind.SOURCE_CODE, "python", "text/x-python"),
    ".pyi": (AssetKind.SOURCE_CODE, "python", "text/x-python"),
    ".java": (AssetKind.SOURCE_CODE, "java", "text/x-java-source"),
    ".kt": (AssetKind.SOURCE_CODE, "kotlin", "text/x-kotlin"),
    ".kts": (AssetKind.SOURCE_CODE, "kotlin", "text/x-kotlin"),
    ".js": (AssetKind.SOURCE_CODE, "javascript", "text/javascript"),
    ".mjs": (AssetKind.SOURCE_CODE, "javascript", "text/javascript"),
    ".cjs": (AssetKind.SOURCE_CODE, "javascript", "text/javascript"),
    ".jsx": (AssetKind.SOURCE_CODE, "javascript", "text/javascript"),
    ".ts": (AssetKind.SOURCE_CODE, "typescript", "text/typescript"),
    ".tsx": (AssetKind.SOURCE_CODE, "typescript", "text/typescript"),
    ".c": (AssetKind.SOURCE_CODE, "c", "text/x-c"),
    ".h": (AssetKind.SOURCE_CODE, "c", "text/x-c"),
    ".cpp": (AssetKind.SOURCE_CODE, "cpp", "text/x-c++"),
    ".cc": (AssetKind.SOURCE_CODE, "cpp", "text/x-c++"),
    ".cxx": (AssetKind.SOURCE_CODE, "cpp", "text/x-c++"),
    ".hpp": (AssetKind.SOURCE_CODE, "cpp", "text/x-c++"),
    ".cs": (AssetKind.SOURCE_CODE, "csharp", "text/x-csharp"),
    ".rs": (AssetKind.SOURCE_CODE, "rust", "text/x-rust"),
    ".go": (AssetKind.SOURCE_CODE, "go", "text/x-go"),
    ".swift": (AssetKind.SOURCE_CODE, "swift", "text/x-swift"),
    ".rb": (AssetKind.SOURCE_CODE, "ruby", "text/x-ruby"),
    ".php": (AssetKind.SOURCE_CODE, "php", "text/x-php"),
    ".scala": (AssetKind.SOURCE_CODE, "scala", "text/x-scala"),
    ".sh": (AssetKind.SOURCE_CODE, "shell", "text/x-shellscript"),
    ".sql": (AssetKind.SOURCE_CODE, "sql", "text/x-sql"),
    ".r": (AssetKind.SOURCE_CODE, "r", "text/x-r"),
    ".m": (AssetKind.SOURCE_CODE, "matlab", "text/x-matlab"),
    ".dart": (AssetKind.SOURCE_CODE, "dart", "text/x-dart"),
    ".lua": (AssetKind.SOURCE_CODE, "lua", "text/x-lua"),
    ".html": (AssetKind.SOURCE_CODE, "html", "text/html"),
    ".htm": (AssetKind.SOURCE_CODE, "html", "text/html"),
    ".css": (AssetKind.SOURCE_CODE, "css", "text/css"),
    ".scss": (AssetKind.SOURCE_CODE, "scss", "text/x-scss"),
    ".vue": (AssetKind.SOURCE_CODE, "vue", "text/x-vue"),
    ".svelte": (AssetKind.SOURCE_CODE, "svelte", "text/x-svelte"),
    ".pdf": (AssetKind.PDF, "", "application/pdf"),
    ".md": (AssetKind.MARKDOWN, "markdown", "text/markdown"),
    ".markdown": (AssetKind.MARKDOWN, "markdown", "text/markdown"),
    ".rst": (AssetKind.MARKDOWN, "rst", "text/x-rst"),
    ".txt": (AssetKind.DOCUMENT, "", "text/plain"),
    ".docx": (
        AssetKind.DOCUMENT,
        "",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ),
    ".doc": (AssetKind.DOCUMENT, "", "application/msword"),
    ".odt": (AssetKind.DOCUMENT, "", "application/vnd.oasis.opendocument.text"),
    ".tex": (AssetKind.DOCUMENT, "latex", "application/x-tex"),
    ".pptx": (
        AssetKind.SLIDES,
        "",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ),
    ".key": (AssetKind.SLIDES, "", "application/x-iwork-keynote-sffkey"),
    ".odp": (
        AssetKind.SLIDES,
        "",
        "application/vnd.oasis.opendocument.presentation",
    ),
    ".xlsx": (
        AssetKind.SPREADSHEET,
        "",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ),
    ".csv": (AssetKind.DATASET, "", "text/csv"),
    ".tsv": (AssetKind.DATASET, "", "text/tab-separated-values"),
    ".parquet": (AssetKind.DATASET, "", "application/vnd.apache.parquet"),
    ".jsonl": (AssetKind.DATASET, "json", "application/x-ndjson"),
    ".ndjson": (AssetKind.DATASET, "json", "application/x-ndjson"),
    ".ods": (
        AssetKind.SPREADSHEET,
        "",
        "application/vnd.oasis.opendocument.spreadsheet",
    ),
    ".xlsm": (
        AssetKind.SPREADSHEET,
        "",
        "application/vnd.ms-excel.sheet.macroEnabled.12",
    ),
    ".ipynb": (AssetKind.NOTEBOOK, "python", "application/x-ipynb+json"),
    ".png": (AssetKind.IMAGE, "", "image/png"),
    ".jpg": (AssetKind.IMAGE, "", "image/jpeg"),
    ".jpeg": (AssetKind.IMAGE, "", "image/jpeg"),
    ".gif": (AssetKind.IMAGE, "", "image/gif"),
    ".webp": (AssetKind.IMAGE, "", "image/webp"),
    ".svg": (AssetKind.IMAGE, "", "image/svg+xml"),
    ".mp4": (AssetKind.VIDEO, "", "video/mp4"),
    ".mov": (AssetKind.VIDEO, "", "video/quicktime"),
    ".webm": (AssetKind.VIDEO, "", "video/webm"),
    ".mp3": (AssetKind.AUDIO, "", "audio/mpeg"),
    ".wav": (AssetKind.AUDIO, "", "audio/wav"),
    ".m4a": (AssetKind.AUDIO, "", "audio/mp4"),
    ".obj": (AssetKind.MODEL_3D, "", "model/obj"),
    ".fbx": (AssetKind.MODEL_3D, "", "application/octet-stream"),
    ".gltf": (AssetKind.MODEL_3D, "", "model/gltf+json"),
    ".glb": (AssetKind.MODEL_3D, "", "model/gltf-binary"),
    ".blend": (AssetKind.MODEL_3D, "", "application/x-blender"),
    ".stl": (AssetKind.MODEL_3D, "", "model/stl"),
    ".ply": (AssetKind.MODEL_3D, "", "model/mesh"),
    ".3mf": (AssetKind.MODEL_3D, "", "model/3mf"),
    ".dae": (AssetKind.MODEL_3D, "", "model/vnd.collada+xml"),
    ".usdz": (AssetKind.MODEL_3D, "", "model/vnd.usdz+zip"),
    ".step": (AssetKind.CAD, "", "model/step"),
    ".stp": (AssetKind.CAD, "", "model/step"),
    ".dxf": (AssetKind.CAD, "", "image/vnd.dxf"),
    ".iges": (AssetKind.CAD, "", "model/iges"),
    ".igs": (AssetKind.CAD, "", "model/iges"),
    ".dwg": (AssetKind.CAD, "", "image/vnd.dwg"),
    ".f3d": (AssetKind.CAD, "", "application/octet-stream"),
    ".fig": (AssetKind.FIGMA, "", "application/octet-stream"),
    ".apk": (AssetKind.MOBILE_APP, "", "application/vnd.android.package-archive"),
    ".ipa": (AssetKind.MOBILE_APP, "", "application/octet-stream"),
    ".zip": (AssetKind.ARCHIVE, "", "application/zip"),
    ".tar": (AssetKind.ARCHIVE, "", "application/x-tar"),
    ".gz": (AssetKind.ARCHIVE, "", "application/gzip"),
    ".tgz": (AssetKind.ARCHIVE, "", "application/gzip"),
    ".bz2": (AssetKind.ARCHIVE, "", "application/x-bzip2"),
    ".xz": (AssetKind.ARCHIVE, "", "application/x-xz"),
    ".7z": (AssetKind.ARCHIVE, "", "application/x-7z-compressed"),
    ".rar": (AssetKind.ARCHIVE, "", "application/vnd.rar"),
    ".json": (AssetKind.CONFIG, "json", "application/json"),
    ".yaml": (AssetKind.CONFIG, "yaml", "application/yaml"),
    ".yml": (AssetKind.CONFIG, "yaml", "application/yaml"),
    ".toml": (AssetKind.CONFIG, "toml", "application/toml"),
    ".xml": (AssetKind.CONFIG, "xml", "application/xml"),
    ".ini": (AssetKind.CONFIG, "ini", "text/plain"),
    ".env": (AssetKind.CONFIG, "", "text/plain"),
}

FILENAME_MAP: dict[str, tuple[str, str, str]] = {
    "Dockerfile": (AssetKind.CONFIG, "dockerfile", "text/x-dockerfile"),
    "Makefile": (AssetKind.CONFIG, "make", "text/x-makefile"),
    "Jenkinsfile": (AssetKind.CONFIG, "groovy", "text/x-groovy"),
    "Gemfile": (AssetKind.CONFIG, "ruby", "text/x-ruby"),
    "Procfile": (AssetKind.CONFIG, "", "text/plain"),
    "README": (AssetKind.MARKDOWN, "markdown", "text/markdown"),
    "LICENSE": (AssetKind.DOCUMENT, "", "text/plain"),
}

MAGIC_SIGNATURES: list[tuple[bytes, str, str]] = [
    (b"%PDF-", AssetKind.PDF, "application/pdf"),
    (b"\x89PNG\r\n\x1a\n", AssetKind.IMAGE, "image/png"),
    (b"\xff\xd8\xff", AssetKind.IMAGE, "image/jpeg"),
    (b"GIF87a", AssetKind.IMAGE, "image/gif"),
    (b"GIF89a", AssetKind.IMAGE, "image/gif"),
    (b"ID3", AssetKind.AUDIO, "audio/mpeg"),
    (b"OggS", AssetKind.AUDIO, "audio/ogg"),
    (b"\x1a\x45\xdf\xa3", AssetKind.VIDEO, "video/webm"),
    (b"%!PS", AssetKind.DOCUMENT, "application/postscript"),
]

SHEBANG_LANGUAGES: dict[str, str] = {
    "python": "python",
    "node": "javascript",
    "bash": "shell",
    "sh": "shell",
    "zsh": "shell",
    "ruby": "ruby",
    "perl": "perl",
    "php": "php",
    "deno": "typescript",
}

FRAMEWORK_PATTERNS: dict[str, list[tuple[str, str]]] = {
    "python": [
        (r"\bfrom\s+django\b|\bimport\s+django\b", "django"),
        (r"\bfrom\s+flask\b|\bimport\s+flask\b", "flask"),
        (r"\bfrom\s+fastapi\b|\bimport\s+fastapi\b", "fastapi"),
        (r"\bimport\s+torch\b|\bfrom\s+torch\b", "pytorch"),
        (r"\bimport\s+tensorflow\b", "tensorflow"),
        (r"\bimport\s+pandas\b", "pandas"),
        (r"\bimport\s+pytest\b|\bdef\s+test_", "pytest"),
    ],
    "javascript": [
        (r"\bfrom\s+['\"]react['\"]|\brequire\(['\"]react['\"]\)", "react"),
        (r"\bfrom\s+['\"]vue['\"]", "vue"),
        (r"\bfrom\s+['\"]express['\"]|\brequire\(['\"]express['\"]\)", "express"),
        (r"\bfrom\s+['\"]next\b", "nextjs"),
        (r"\bdescribe\(|\bit\(|\btest\(", "jest"),
    ],
    "typescript": [
        (r"\bfrom\s+['\"]react['\"]", "react"),
        (r"\bfrom\s+['\"]next\b", "nextjs"),
        (r"\bfrom\s+['\"]@nestjs\b", "nestjs"),
        (r"\bfrom\s+['\"]@angular\b", "angular"),
    ],
    "java": [
        (r"org\.springframework", "spring"),
        (r"org\.junit", "junit"),
        (r"android\.", "android"),
    ],
}


def _suffix(path: str) -> str:
    filename = path.replace("\\", "/").rsplit("/", 1)[-1]
    if "." not in filename or (filename.startswith(".") and filename.count(".") == 1):
        return f".{filename.lstrip('.').lower()}" if filename.startswith(".") else ""
    return "." + filename.rsplit(".", 1)[-1].lower()


class Detector:
    name: str = ""
    priority: int = 0

    def detect(self, *, path: str, data: bytes, text: str | None) -> Detection | None:
        raise NotImplementedError


detector_registry: Registry[Detector] = Registry("detector")


def register_detector(cls: type[Detector]) -> type[Detector]:
    instance = cls()
    detector_registry.register(instance.name, instance, priority=instance.priority)
    return cls


@register_detector
class MagicByteDetector(Detector):
    name = "magic"
    priority = 100

    def detect(self, *, path: str, data: bytes, text: str | None) -> Detection | None:
        head = data[:32]
        for signature, kind, mime in MAGIC_SIGNATURES:
            if head.startswith(signature):
                return Detection(kind=kind, mime_type=mime, confidence=0.98)

        if head.startswith(b"PK\x03\x04"):
            suffix = _suffix(path)
            zip_kinds = {
                ".docx": AssetKind.DOCUMENT,
                ".pptx": AssetKind.SLIDES,
                ".xlsx": AssetKind.SPREADSHEET,
                ".apk": AssetKind.MOBILE_APP,
                ".jar": AssetKind.ARCHIVE,
                ".ipa": AssetKind.MOBILE_APP,
                ".xlsm": AssetKind.SPREADSHEET,
                ".ods": AssetKind.SPREADSHEET,
                ".odp": AssetKind.SLIDES,
                ".odt": AssetKind.DOCUMENT,
                ".usdz": AssetKind.MODEL_3D,
                ".3mf": AssetKind.MODEL_3D,
            }
            kind = zip_kinds.get(suffix, AssetKind.ARCHIVE)
            mime = EXTENSION_MAP.get(suffix, (kind, "", "application/zip"))[2]
            return Detection(kind=kind, mime_type=mime, confidence=0.9)
        return None


@register_detector
class ExtensionDetector(Detector):
    name = "extension"
    priority = 50

    def detect(self, *, path: str, data: bytes, text: str | None) -> Detection | None:
        filename = path.rsplit("/", 1)[-1]
        if filename in FILENAME_MAP:
            kind, language, mime = FILENAME_MAP[filename]
            return Detection(kind=kind, language=language, mime_type=mime, confidence=0.85)

        suffix = _suffix(path)
        if suffix in EXTENSION_MAP:
            kind, language, mime = EXTENSION_MAP[suffix]
            return Detection(kind=kind, language=language, mime_type=mime, confidence=0.8)
        return None


@register_detector
class ContentDetector(Detector):
    name = "content"
    priority = 30

    def detect(self, *, path: str, data: bytes, text: str | None) -> Detection | None:
        if not text:
            return None
        stripped = text.lstrip()

        if stripped.startswith("#!"):
            shebang = stripped.splitlines()[0].lower()
            for token, language in SHEBANG_LANGUAGES.items():
                if token in shebang:
                    return Detection(
                        kind=AssetKind.SOURCE_CODE,
                        language=language,
                        mime_type="text/plain",
                        confidence=0.75,
                        metadata={"shebang": shebang[:120]},
                    )

        if stripped.startswith("{"):
            try:
                parsed = json.loads(text)
            except (json.JSONDecodeError, ValueError):
                parsed = None
            if isinstance(parsed, dict):
                if "cells" in parsed and "nbformat" in parsed:
                    language = (
                        parsed.get("metadata", {})
                        .get("kernelspec", {})
                        .get("language", "python")
                    )
                    return Detection(
                        kind=AssetKind.NOTEBOOK,
                        language=language,
                        mime_type="application/x-ipynb+json",
                        confidence=0.95,
                        metadata={"cell_count": len(parsed.get("cells", []))},
                    )
                return Detection(
                    kind=AssetKind.CONFIG,
                    language="json",
                    mime_type="application/json",
                    confidence=0.6,
                )

        if re.match(r"^\s*<(!doctype html|html)\b", stripped, re.I):
            return Detection(
                kind=AssetKind.SOURCE_CODE,
                language="html",
                mime_type="text/html",
                confidence=0.8,
            )
        if stripped.startswith("<?xml"):
            return Detection(
                kind=AssetKind.CONFIG,
                language="xml",
                mime_type="application/xml",
                confidence=0.7,
            )
        if re.match(r"^\s*#\s+\S", stripped) and text.count("\n") > 2:
            return Detection(
                kind=AssetKind.MARKDOWN,
                language="markdown",
                mime_type="text/markdown",
                confidence=0.4,
            )
        return None


def detect_asset(*, path: str, data: bytes, text: str | None = None) -> Detection:
    detectors = sorted(detector_registry.all(), key=lambda d: -d.priority)
    results: list[Detection] = []

    for detector in detectors:
        try:
            result = detector.detect(path=path, data=data, text=text)
        except Exception:
            logger.exception("detector.failed", detector=detector.name, path=path)
            continue
        if result is not None:
            results.append(result)

    if not results:
        return Detection(kind=AssetKind.UNKNOWN, confidence=0.0)

    best = max(results, key=lambda r: r.confidence)
    if not best.language:
        for result in results:
            if result.language:
                best.language = result.language
                break
    for result in results:
        best.metadata.update(result.metadata)

    if best.kind == AssetKind.SOURCE_CODE and text:
        frameworks = detect_frameworks(best.language, text)
        if frameworks:
            best.metadata["frameworks"] = frameworks
    return best


def detect_frameworks(language: str, text: str) -> list[str]:
    found: list[str] = []
    for pattern, framework in FRAMEWORK_PATTERNS.get(language, []):
        if re.search(pattern, text):
            found.append(framework)
    return sorted(set(found))


BUNDLE_MARKERS: dict[str, str] = {
    "package.json": "node",
    "requirements.txt": "python",
    "pyproject.toml": "python",
    "Pipfile": "python",
    "pom.xml": "maven",
    "build.gradle": "gradle",
    "build.gradle.kts": "gradle",
    "Cargo.toml": "rust",
    "go.mod": "go",
    "Gemfile": "ruby",
    "composer.json": "php",
    "manage.py": "django",
    "next.config.js": "nextjs",
    "next.config.ts": "nextjs",
    "Dockerfile": "docker",
    "docker-compose.yml": "docker",
    ".git": "git",
    "index.html": "web",
    "AndroidManifest.xml": "android",
    "Info.plist": "ios",
}


def infer_submission_profile(paths: list[str]) -> dict:
    filenames = {path.rsplit("/", 1)[-1] for path in paths}
    markers = sorted({marker for name, marker in BUNDLE_MARKERS.items() if name in filenames})

    has_tests = any(
        re.search(
            r"(^|/)(tests?|spec|__tests__)/|(^|/)test_[^/]+$|[^/]+\.(test|spec)\.[jt]sx?$", p
        )
        for p in paths
    )
    profile = {
        "markers": markers,
        "is_repository": "git" in markers or len(paths) > 5,
        "is_web_app": bool({"web", "nextjs", "node"} & set(markers)),
        "is_mobile_app": bool({"android", "ios"} & set(markers)),
        "is_containerised": "docker" in markers,
        "has_tests": has_tests,
        "has_readme": any(f.lower().startswith("readme") for f in filenames),
        "has_license": any(f.lower().startswith("license") for f in filenames),
        "has_ci": any(".github/workflows/" in p or ".gitlab-ci" in p for p in paths),
        "file_count": len(paths),
    }
    return profile
