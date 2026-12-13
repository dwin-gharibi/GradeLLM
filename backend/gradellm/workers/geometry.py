from __future__ import annotations

import json
import re
import struct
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

GLB_MAGIC = b"glTF"

STEP_ENTITY_RE = re.compile(r"=\s*([A-Z_0-9]+)\s*\(")


class Mesh:
    __slots__ = (
        "bounds",
        "degenerate",
        "faces",
        "format",
        "non_triangles",
        "notes",
        "vertices",
    )

    def __init__(self, fmt: str) -> None:
        self.format = fmt
        self.vertices = 0
        self.faces = 0
        self.bounds: tuple[float, ...] | None = None
        self.degenerate = 0
        self.non_triangles = 0
        self.notes: dict = {}


def bounding_box(points: list[tuple[float, float, float]]) -> tuple[float, ...] | None:
    if not points:
        return None
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    zs = [p[2] for p in points]
    return (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))


@register_worker
class MeshWorker(BaseWorker):
    name = "mesh.inspect"
    version = "0.1.0"
    accepts = (AssetKind.MODEL_3D,)
    produces = (
        "mesh.format",
        "mesh.vertices",
        "mesh.faces",
        "mesh.bounding_box",
        "mesh.degenerate_faces",
        "mesh.non_triangular_faces",
    )
    estimated_duration_s = 3

    MAX_VERTICES = 2_000_000

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        data = asset_bytes(ctx.asset)
        if not data:
            evidence.observation("mesh.empty", {}, summary="The model had no bytes.")
            return WorkerResult(output={"vertices": 0})

        path = (ctx.asset.path if ctx.asset else "").lower()
        mesh = self._parse(data, path, evidence)
        if mesh is None:
            return WorkerResult(output={"vertices": 0})

        evidence.observation(
            "mesh.format", {"format": mesh.format}, summary=f"Read as {mesh.format}."
        )
        evidence.metric(
            "mesh.vertices", float(mesh.vertices), summary=f"{mesh.vertices:,} vertices"
        )
        evidence.metric("mesh.faces", float(mesh.faces), summary=f"{mesh.faces:,} faces")

        if not mesh.vertices and not mesh.faces:
            evidence.violation(
                "mesh.no_geometry",
                "The file parses but describes no geometry at all.",
                severity=Severity.HIGH,
                modality=Modality.STATIC,
            )

        if mesh.bounds:
            x0, y0, z0, x1, y1, z1 = mesh.bounds
            size = (x1 - x0, y1 - y0, z1 - z0)
            evidence.observation(
                "mesh.bounding_box",
                {
                    "min": [x0, y0, z0],
                    "max": [x1, y1, z1],
                    "size": list(size),
                },
                summary=(
                    f"Bounding box {size[0]:.3g} x {size[1]:.3g} x {size[2]:.3g} "
                    "(file units, which the format does not record)"
                ),
            )
            if max(size) == 0:
                evidence.violation(
                    "mesh.zero_extent",
                    "Every vertex sits at the same point, so the model has no extent.",
                    severity=Severity.HIGH,
                    modality=Modality.STATIC,
                )
            elif min(size) == 0:
                evidence.observation(
                    "mesh.flat",
                    {"size": list(size)},
                    summary="The model is flat in one axis; it is a plane, not a solid.",
                )

        if mesh.degenerate:
            evidence.violation(
                "mesh.degenerate_faces",
                (
                    f"{mesh.degenerate:,} face(s) have zero area because two of their vertices "
                    "are the same point. Renderers skip them; slicers and simulations often "
                    "do not, and fail later without saying why."
                ),
                severity=Severity.MEDIUM,
                modality=Modality.STATIC,
            )

        if mesh.non_triangles:
            evidence.metric(
                "mesh.non_triangular_faces",
                float(mesh.non_triangles),
                summary=f"{mesh.non_triangles:,} face(s) have more than three vertices",
            )

        for key, value in mesh.notes.items():
            evidence.observation(f"mesh.{key}", value, summary=value.get("summary", ""))

        return WorkerResult(
            output={
                "format": mesh.format,
                "vertices": mesh.vertices,
                "faces": mesh.faces,
                "degenerate": mesh.degenerate,
            }
        )

    def _parse(self, data: bytes, path: str, evidence: EvidenceBuilder) -> Mesh | None:
        if data[:4] == GLB_MAGIC or path.endswith(".glb"):
            return self._gltf(self._glb_json(data), "glb", evidence)
        if path.endswith(".gltf") or data.lstrip()[:1] == b"{":
            try:
                return self._gltf(
                    json.loads(data.decode("utf-8", errors="replace")), "gltf", evidence
                )
            except (json.JSONDecodeError, ValueError) as exc:
                evidence.violation(
                    "mesh.invalid_gltf",
                    f"The glTF document is not valid JSON: {exc}",
                    severity=Severity.HIGH,
                    modality=Modality.STATIC,
                )
                return None
        if path.endswith(".obj") or data[:2] in {b"v ", b"# "} or b"\nv " in data[:4096]:
            return self._obj(data)
        if path.endswith(".ply") or data[:3] == b"ply":
            return self._ply(data, evidence)
        if data[:6].lower() == b"solid " and b"facet" in data[:4096].lower():
            return self._stl_ascii(data)
        if path.endswith(".stl") or len(data) > 84:
            return self._stl_binary(data, evidence)
        evidence.error(
            "mesh.unknown_format", "This file matches no 3D format the worker reads."
        )
        return None

    @staticmethod
    def _glb_json(data: bytes) -> dict:
        if len(data) < 20:
            return {}
        offset = 12
        while offset + 8 <= len(data):
            length, kind = struct.unpack_from("<I4s", data, offset)
            offset += 8
            chunk = data[offset : offset + length]
            offset += length
            if kind == b"JSON":
                try:
                    return json.loads(chunk.decode("utf-8", errors="replace"))
                except (json.JSONDecodeError, ValueError):
                    return {}
        return {}

    def _gltf(self, document: dict, fmt: str, evidence: EvidenceBuilder) -> Mesh:
        mesh = Mesh(fmt)
        meshes = document.get("meshes") or []
        accessors = document.get("accessors") or []
        primitives = [p for m in meshes for p in (m.get("primitives") or [])]

        for primitive in primitives:
            position = (primitive.get("attributes") or {}).get("POSITION")
            if isinstance(position, int) and 0 <= position < len(accessors):
                accessor = accessors[position]
                mesh.vertices += int(accessor.get("count") or 0)
                bounds_min = accessor.get("min")
                bounds_max = accessor.get("max")
                if (
                    mesh.bounds is None
                    and isinstance(bounds_min, list)
                    and isinstance(bounds_max, list)
                    and len(bounds_min) == 3
                    and len(bounds_max) == 3
                ):
                    mesh.bounds = (*bounds_min, *bounds_max)
            indices = primitive.get("indices")
            if isinstance(indices, int) and 0 <= indices < len(accessors):
                mesh.faces += int(accessors[indices].get("count") or 0) // 3

        version = ((document.get("asset") or {}).get("version")) or "?"
        mesh.notes["asset"] = {
            "version": version,
            "generator": (document.get("asset") or {}).get("generator", ""),
            "meshes": len(meshes),
            "materials": len(document.get("materials") or []),
            "textures": len(document.get("textures") or []),
            "animations": len(document.get("animations") or []),
            "summary": (
                f"glTF {version}: {len(meshes)} mesh(es), "
                f"{len(document.get('materials') or [])} material(s), "
                f"{len(document.get('animations') or [])} animation(s)"
            ),
        }

        external = [
            buffer.get("uri")
            for buffer in (document.get("buffers") or [])
            if isinstance(buffer.get("uri"), str) and not buffer["uri"].startswith("data:")
        ]
        if external:
            evidence.violation(
                "mesh.external_buffers",
                (
                    f"{len(external)} buffer(s) live in separate files (first: {external[0]}). "
                    "Opened anywhere those files are not alongside it, the model is empty."
                ),
                severity=Severity.MEDIUM,
                modality=Modality.STATIC,
                locator={"uris": external[:10]},
            )
        return mesh

    def _obj(self, data: bytes) -> Mesh:
        mesh = Mesh("obj")
        points: list[tuple[float, float, float]] = []
        materials = 0
        groups = 0
        for line in data.decode("utf-8", errors="replace").splitlines():
            if line.startswith("v "):
                mesh.vertices += 1
                if len(points) < self.MAX_VERTICES:
                    parts = line.split()
                    try:
                        points.append((float(parts[1]), float(parts[2]), float(parts[3])))
                    except (IndexError, ValueError):
                        continue
            elif line.startswith("f "):
                mesh.faces += 1
                corners = line.split()[1:]
                if len(corners) > 3:
                    mesh.non_triangles += 1
                keys = [corner.split("/")[0] for corner in corners]
                if len(set(keys)) < len(keys):
                    mesh.degenerate += 1
            elif line.startswith("usemtl "):
                materials += 1
            elif line.startswith(("g ", "o ")):
                groups += 1
        mesh.bounds = bounding_box(points)
        mesh.notes["objects"] = {
            "groups": groups,
            "material_uses": materials,
            "summary": f"{groups} named group(s), {materials} material assignment(s)",
        }
        return mesh

    def _stl_ascii(self, data: bytes) -> Mesh:
        mesh = Mesh("stl-ascii")
        points: list[tuple[float, float, float]] = []
        for line in data.decode("utf-8", errors="replace").splitlines():
            stripped = line.strip()
            if stripped.startswith("facet"):
                mesh.faces += 1
            elif stripped.startswith("vertex"):
                mesh.vertices += 1
                parts = stripped.split()
                if len(parts) >= 4 and len(points) < self.MAX_VERTICES:
                    try:
                        points.append((float(parts[1]), float(parts[2]), float(parts[3])))
                    except ValueError:
                        continue
        mesh.bounds = bounding_box(points)
        for index in range(0, len(points) - 2, 3):
            triangle = points[index : index + 3]
            if len(set(triangle)) < 3:
                mesh.degenerate += 1
        return mesh

    def _stl_binary(self, data: bytes, evidence: EvidenceBuilder) -> Mesh | None:
        if len(data) < 84:
            evidence.error("mesh.truncated", "The file is too short to be a binary STL.")
            return None
        mesh = Mesh("stl-binary")
        declared = struct.unpack_from("<I", data, 80)[0]
        expected = 84 + declared * 50
        if expected != len(data):
            evidence.violation(
                "mesh.header_mismatch",
                (
                    f"The header declares {declared:,} triangles, which needs {expected:,} "
                    f"bytes, but the file is {len(data):,}. One of the two is wrong and "
                    "readers disagree about which."
                ),
                severity=Severity.HIGH,
                modality=Modality.STATIC,
            )
            declared = max(0, (len(data) - 84) // 50)

        points: list[tuple[float, float, float]] = []
        for index in range(min(declared, self.MAX_VERTICES // 3)):
            offset = 84 + index * 50 + 12
            try:
                corners = struct.unpack_from("<9f", data, offset)
            except struct.error:
                break
            triangle = [corners[0:3], corners[3:6], corners[6:9]]
            points.extend(triangle)
            if len({tuple(corner) for corner in triangle}) < 3:
                mesh.degenerate += 1
        mesh.faces = declared
        mesh.vertices = len(points)
        mesh.bounds = bounding_box(points)
        return mesh

    def _ply(self, data: bytes, evidence: EvidenceBuilder) -> Mesh:
        mesh = Mesh("ply")
        header = data[:8192].decode("utf-8", errors="replace")
        for line in header.splitlines():
            if line.startswith("element vertex"):
                parts = line.split()
                if len(parts) >= 3 and parts[2].isdigit():
                    mesh.vertices = int(parts[2])
            elif line.startswith("element face"):
                parts = line.split()
                if len(parts) >= 3 and parts[2].isdigit():
                    mesh.faces = int(parts[2])
            elif line.startswith("end_header"):
                break
        else:
            evidence.violation(
                "mesh.no_end_header",
                "The PLY header never ends, so no reader can find where the data starts.",
                severity=Severity.HIGH,
                modality=Modality.STATIC,
            )
        return mesh


@register_worker
class CadWorker(BaseWorker):
    name = "cad.inspect"
    version = "0.1.0"
    accepts = (AssetKind.CAD,)
    produces = ("cad.format", "cad.entities", "cad.layers", "cad.entity_mix")
    estimated_duration_s = 3

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        data = asset_bytes(ctx.asset)
        if not data:
            evidence.observation("cad.empty", {}, summary="The drawing had no bytes.")
            return WorkerResult(output={"entities": 0})

        text = data.decode("utf-8", errors="replace")
        if "ISO-10303" in text[:4096]:
            return self._step(text, evidence)
        if data[:2] == b"AC" and data[2:6].isdigit():
            evidence.observation(
                "cad.format",
                {"format": "dwg", "version": data[:6].decode("ascii", "replace")},
                summary=(
                    "A binary DWG. Its structure is proprietary, so only the version marker "
                    f"is readable here: {data[:6].decode('ascii', 'replace')}."
                ),
            )
            return WorkerResult(output={"format": "dwg", "entities": 0})
        return self._dxf(text, evidence)

    @staticmethod
    def _dxf_pairs(text: str) -> list[tuple[int, str]]:
        lines = text.splitlines()
        while lines and not lines[0].strip():
            lines.pop(0)
        pairs: list[tuple[int, str]] = []
        for index in range(0, len(lines) - 1, 2):
            code = lines[index].strip()
            if not code.lstrip("-").isdigit():
                return []
            pairs.append((int(code), lines[index + 1].strip()))
        return pairs

    def _dxf(self, text: str, evidence: EvidenceBuilder) -> WorkerResult:
        pairs = self._dxf_pairs(text)
        groups = Counter(value for code, value in pairs if code == 0)
        if not groups:
            evidence.error(
                "cad.unreadable",
                "This file is neither a DXF, a STEP file, nor a DWG the worker can identify.",
            )
            return WorkerResult(output={"entities": 0})

        evidence.observation("cad.format", {"format": "dxf"}, summary="Read as a DXF drawing.")

        structural = {"SECTION", "ENDSEC", "EOF", "TABLE", "ENDTAB", "BLOCK", "ENDBLK", "CLASS"}
        entities = {name: count for name, count in groups.items() if name not in structural}
        total = sum(entities.values())
        evidence.metric("cad.entities", float(total), summary=f"{total:,} drawing entit(ies)")

        distinct = sorted({value for code, value in pairs if code == 8 and value})
        evidence.metric(
            "cad.layers",
            float(len(distinct)),
            summary=f"{len(distinct)} layer(s): " + ", ".join(distinct[:8]),
        )
        if distinct == ["0"]:
            evidence.violation(
                "cad.single_default_layer",
                (
                    "Everything is drawn on layer 0. Layers are how a drawing separates "
                    "geometry from dimensions and annotation, and a drawing without them "
                    "cannot be printed selectively."
                ),
                severity=Severity.MEDIUM,
                modality=Modality.STATIC,
            )

        if entities:
            evidence.observation(
                "cad.entity_mix",
                {"entities": dict(Counter(entities).most_common(20))},
                summary="Most common entities: "
                + ", ".join(
                    f"{name} x{count}" for name, count in Counter(entities).most_common(6)
                ),
            )
            if not any(
                name in entities for name in ("DIMENSION", "MTEXT", "TEXT", "LEADER", "MLEADER")
            ):
                evidence.violation(
                    "cad.no_annotation",
                    (
                        "The drawing has geometry but no dimensions or text. Nothing in it "
                        "states a size, so it cannot be manufactured from."
                    ),
                    severity=Severity.HIGH,
                    modality=Modality.STATIC,
                )
        return WorkerResult(
            output={"format": "dxf", "entities": total, "layers": len(distinct)}
        )

    def _step(self, text: str, evidence: EvidenceBuilder) -> WorkerResult:
        evidence.observation(
            "cad.format", {"format": "step"}, summary="Read as an ISO 10303 STEP file."
        )
        entities = Counter(STEP_ENTITY_RE.findall(text))
        total = sum(entities.values())
        evidence.metric("cad.entities", float(total), summary=f"{total:,} STEP entit(ies)")
        if entities:
            evidence.observation(
                "cad.entity_mix",
                {"entities": dict(entities.most_common(20))},
                summary="Most common entities: "
                + ", ".join(f"{name} x{count}" for name, count in entities.most_common(6)),
            )
        description = re.search(r"FILE_DESCRIPTION\s*\(([^;]*)\)", text, re.DOTALL)
        if description:
            evidence.observation(
                "cad.file_description",
                {"raw": description.group(1)[:500]},
                summary="STEP header description recorded.",
            )
        solids = entities.get("MANIFOLD_SOLID_BREP", 0) + entities.get("BREP_WITH_VOIDS", 0)
        if not solids:
            evidence.observation(
                "cad.no_solids",
                {},
                summary=(
                    "No manifold solid is declared, so this is surface or wireframe geometry "
                    "rather than a closed volume."
                ),
            )
        return WorkerResult(output={"format": "step", "entities": total})


__all__ = ["CadWorker", "MeshWorker"]
