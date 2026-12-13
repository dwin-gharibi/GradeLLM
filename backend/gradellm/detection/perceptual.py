from __future__ import annotations

import io
import math
import re
from dataclasses import dataclass, field
from functools import lru_cache

_GENERATOR_TELLS: tuple[tuple[str, str], ...] = (
    (r"stable\s?diffusion", "Stable Diffusion"),
    (r"midjourney", "Midjourney"),
    (r"dall[·\-\s]?e", "DALL-E"),
    (r"\bsdxl\b|\bcomfyui\b|\bautomatic1111\b|\binvokeai\b", "a Stable Diffusion front-end"),
    (r"firefly", "Adobe Firefly"),
    (r"imagen|\bgemini\b", "Google Imagen"),
    (r"\bflux\.?1?\b|black\s?forest\s?labs", "FLUX"),
    (r"leonardo\.ai|playground\s?ai|nightcafe|craiyon", "a hosted image generator"),
    (r"novelai|waifu\s?diffusion", "an anime diffusion model"),
    (r"openai|anthropic", "a hosted model provider"),
)

_PROMPT_KEYS = frozenset(
    {
        "parameters",
        "prompt",
        "negative_prompt",
        "sd-metadata",
        "workflow",
        "dream",
        "aesthetic_score",
        "sampler",
        "cfg_scale",
        "steps",
        "seed",
    }
)

_CAMERA_KEYS = frozenset(
    {"Make", "Model", "LensModel", "FNumber", "ExposureTime", "ISOSpeedRatings"}
)

_SIZE = 8
_DCT_SIZE = 32


@dataclass(frozen=True, slots=True)
class ImageHashes:
    average: int
    difference: int
    perceptual: int
    width: int = 0
    height: int = 0

    @property
    def as_dict(self) -> dict:
        return {
            "average": f"{self.average:016x}",
            "difference": f"{self.difference:016x}",
            "perceptual": f"{self.perceptual:016x}",
            "width": self.width,
            "height": self.height,
        }


@dataclass
class ProvenanceReport:
    score: float = 0.0
    signals: list[str] = field(default_factory=list)
    generator: str = ""

    @property
    def as_dict(self) -> dict:
        return {
            "score": round(self.score, 3),
            "signals": self.signals[:12],
            "generator": self.generator,
        }


def _grey(data: bytes, size: int):
    from PIL import Image

    with Image.open(io.BytesIO(data)) as image:
        image.draft("L", (size * 4, size * 4))
        return image.convert("L").resize((size, size), Image.Resampling.LANCZOS)


def _bits(values: list[bool]) -> int:
    out = 0
    for bit in values:
        out = (out << 1) | int(bit)
    return out


def average_hash(data: bytes) -> int:
    pixels = list(_grey(data, _SIZE).getdata())
    mean = sum(pixels) / len(pixels)
    return _bits([pixel > mean for pixel in pixels])


def difference_hash(data: bytes) -> int:
    image = _grey(data, _SIZE + 1).crop((0, 0, _SIZE + 1, _SIZE))
    pixels = list(image.getdata())
    bits: list[bool] = []
    for row in range(_SIZE):
        offset = row * (_SIZE + 1)
        for column in range(_SIZE):
            bits.append(pixels[offset + column] < pixels[offset + column + 1])
    return _bits(bits)


@lru_cache(maxsize=1)
def _dct_basis() -> list[list[float]]:
    return [
        [math.cos((2 * x + 1) * u * math.pi / (2 * _DCT_SIZE)) for x in range(_DCT_SIZE)]
        for u in range(_DCT_SIZE)
    ]


def perceptual_hash(data: bytes) -> int:
    pixels = list(_grey(data, _DCT_SIZE).getdata())
    rows = [pixels[row * _DCT_SIZE : (row + 1) * _DCT_SIZE] for row in range(_DCT_SIZE)]
    basis = _dct_basis()

    partial = [
        [sum(row[x] * basis[u][x] for x in range(_DCT_SIZE)) for u in range(_DCT_SIZE)]
        for row in rows
    ]
    low = [
        [sum(partial[y][u] * basis[v][y] for y in range(_DCT_SIZE)) for u in range(_SIZE)]
        for v in range(_SIZE)
    ]

    flat = [value for row in low for value in row]
    median = sorted(flat[1:])[len(flat[1:]) // 2]
    return _bits([value > median for value in flat])


def hashes(data: bytes) -> ImageHashes:
    from PIL import Image

    width = height = 0
    try:
        with Image.open(io.BytesIO(data)) as image:
            width, height = image.size
    except Exception:
        pass
    return ImageHashes(
        average=average_hash(data),
        difference=difference_hash(data),
        perceptual=perceptual_hash(data),
        width=width,
        height=height,
    )


def similarity(left: ImageHashes, right: ImageHashes) -> float:
    pairs = (
        (left.perceptual, right.perceptual, 0.5, 16),
        (left.difference, right.difference, 0.3, 20),
        (left.average, right.average, 0.2, 20),
    )
    total = 0.0
    for mine, theirs, weight, ceiling in pairs:
        distance = bin(mine ^ theirs).count("1")
        total += weight * max(0.0, 1.0 - distance / ceiling)
    return round(total, 4)


def _metadata(data: bytes) -> dict:
    from PIL import ExifTags, Image

    found: dict = {}
    try:
        with Image.open(io.BytesIO(data)) as image:
            found.update({str(k): str(v)[:400] for k, v in (image.info or {}).items()})
            exif = image.getexif()
            for tag, value in (exif or {}).items():
                name = ExifTags.TAGS.get(tag, str(tag))
                found[name] = str(value)[:400]
    except Exception:
        return found
    return found


def provenance(data: bytes) -> ProvenanceReport:
    report = ProvenanceReport()
    found = _metadata(data)
    if not found:
        return report

    blob = " ".join(f"{key} {value}" for key, value in found.items()).lower()

    for pattern, label in _GENERATOR_TELLS:
        if re.search(pattern, blob):
            report.generator = label
            report.score = max(report.score, 0.9)
            report.signals.append(f"the file's own metadata names {label}")
            break

    prompt_keys = _PROMPT_KEYS & {key.lower() for key in found}
    if prompt_keys:
        report.score = max(report.score, 0.85)
        report.signals.append(
            "the file carries generation settings "
            f"({', '.join(sorted(prompt_keys)[:4])}), which cameras do not write"
        )

    if "c2pa" in blob or "contentcredentials" in blob or "content credentials" in blob:
        report.score = max(report.score, 0.8)
        report.signals.append("Content Credentials are attached, declaring how it was made")

    if not (_CAMERA_KEYS & set(found)):
        report.score = max(report.score, 0.2)
        report.signals.append("no camera or lens fields, so nothing vouches for a device")

    return report


__all__ = [
    "ImageHashes",
    "ProvenanceReport",
    "average_hash",
    "difference_hash",
    "hashes",
    "perceptual_hash",
    "provenance",
    "similarity",
]
