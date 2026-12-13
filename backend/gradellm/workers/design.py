from __future__ import annotations

import json
import re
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

DEFAULT_NAME_RE = re.compile(
    r"^(frame|group|rectangle|ellipse|vector|line|text|component|instance|slice|polygon|star)"
    r"(\s+\d+)?$",
    re.IGNORECASE,
)

CONTAINER_TYPES = {
    "DOCUMENT",
    "CANVAS",
    "FRAME",
    "GROUP",
    "COMPONENT",
    "COMPONENT_SET",
    "INSTANCE",
    "SECTION",
}


def channel(value: float) -> int:
    return max(0, min(255, round(float(value) * 255)))


def solid_fill_hex(fill: dict) -> str:
    colour = fill.get("color")
    if not isinstance(colour, dict):
        return ""
    return "#{:02x}{:02x}{:02x}".format(
        channel(colour.get("r", 0)), channel(colour.get("g", 0)), channel(colour.get("b", 0))
    )


@register_worker
class FigmaWorker(BaseWorker):
    name = "design.figma"
    version = "0.1.0"
    accepts = (AssetKind.FIGMA,)
    produces = (
        "figma.pages",
        "figma.frames",
        "figma.nodes",
        "figma.components",
        "figma.detached_instances",
        "figma.unnamed_layers",
        "figma.palette",
        "figma.type_scale",
    )
    estimated_duration_s = 3

    MAX_NODES = 200_000
    PALETTE_CEILING = 20
    TYPE_SCALE_CEILING = 10

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        data = asset_bytes(ctx.asset)
        if not data:
            evidence.observation("figma.empty", {}, summary="The design had no bytes.")
            return WorkerResult(output={"nodes": 0})

        if data[:3] == b"fig" or (data[:2] == b"PK" and b"canvas.fig" in data[:4096]):
            evidence.observation(
                "figma.binary_file",
                {"bytes": len(data)},
                summary=(
                    "This is Figma's own .fig container, which is undocumented and carries "
                    "no readable structure. Export the file as JSON from the REST API and "
                    "the design can be inspected properly."
                ),
            )
            return WorkerResult(output={"nodes": 0})

        try:
            document = json.loads(data.decode("utf-8", errors="replace"))
        except (json.JSONDecodeError, ValueError) as exc:
            evidence.error(
                "figma.unreadable",
                f"Neither a Figma JSON export nor a .fig container: {exc}",
            )
            return WorkerResult(output={"nodes": 0})

        root = document.get("document") if isinstance(document, dict) else None
        if not isinstance(root, dict):
            root = document if isinstance(document, dict) and "children" in document else None
        if root is None:
            evidence.error(
                "figma.no_document",
                "The JSON parses but has no document node, so there is no design tree in it.",
            )
            return WorkerResult(output={"nodes": 0})

        nodes: list[dict] = []
        self._walk(root, nodes)

        types = Counter(node.get("type", "") for node in nodes)
        evidence.metric("figma.nodes", float(len(nodes)), summary=f"{len(nodes)} layer(s)")
        evidence.metric(
            "figma.pages",
            float(types.get("CANVAS", 0)),
            summary=f"{types.get('CANVAS', 0)} page(s)",
        )
        evidence.metric(
            "figma.frames",
            float(types.get("FRAME", 0)),
            summary=f"{types.get('FRAME', 0)} frame(s)",
        )

        components = types.get("COMPONENT", 0) + types.get("COMPONENT_SET", 0)
        instances = [node for node in nodes if node.get("type") == "INSTANCE"]
        evidence.metric(
            "figma.components",
            float(components),
            summary=f"{components} component(s), used by {len(instances)} instance(s)",
        )
        if not components and len(nodes) > 40:
            evidence.violation(
                "figma.no_components",
                (
                    f"{len(nodes)} layers and not one component. Every repeated element is a "
                    "copy, so a change to a button is a change to each button separately."
                ),
                severity=Severity.MEDIUM,
                modality=Modality.STATIC,
            )

        detached = [node.get("name", "") for node in instances if not node.get("componentId")]
        if detached:
            evidence.violation(
                "figma.detached_instances",
                (
                    f"{len(detached)} instance(s) point at no component (first: "
                    f"{detached[0]}). A detached instance stops receiving changes from the "
                    "thing it was copied from and quietly drifts."
                ),
                severity=Severity.MEDIUM,
                modality=Modality.STATIC,
                locator={"layers": detached[:10]},
            )

        unnamed = [
            node.get("name", "")
            for node in nodes
            if node.get("type") in CONTAINER_TYPES
            and DEFAULT_NAME_RE.match(str(node.get("name", "")).strip())
        ]
        containers = sum(types.get(kind, 0) for kind in CONTAINER_TYPES)
        evidence.metric(
            "figma.unnamed_layers",
            float(len(unnamed)),
            normalized=1.0 if not containers else 1 - len(unnamed) / containers,
            summary=f"{len(unnamed)} of {containers} container layer(s) keep their default name",
        )
        if containers and len(unnamed) / containers > 0.3:
            evidence.violation(
                "figma.default_layer_names",
                (
                    f"{len(unnamed)} of {containers} container layers are still called things "
                    "like 'Frame 12'. Anyone handed this file has to click every layer to "
                    "find out what it is."
                ),
                severity=Severity.LOW,
                modality=Modality.STATIC,
            )

        palette = Counter()
        for node in nodes:
            for fill in node.get("fills") or []:
                if (
                    isinstance(fill, dict)
                    and fill.get("type") == "SOLID"
                    and fill.get("visible", True)
                ):
                    value = solid_fill_hex(fill)
                    if value:
                        palette[value] += 1
        evidence.metric(
            "figma.palette",
            float(len(palette)),
            normalized=1.0
            if len(palette) <= self.PALETTE_CEILING
            else max(0.0, 1 - (len(palette) - self.PALETTE_CEILING) / 40),
            summary=f"{len(palette)} distinct solid fill(s): "
            + ", ".join(colour for colour, _ in palette.most_common(6)),
        )
        if len(palette) > self.PALETTE_CEILING:
            near_duplicates = self._near_duplicates(list(palette))
            evidence.violation(
                "figma.palette_sprawl",
                (
                    f"{len(palette)} distinct fill colours are in use"
                    + (
                        f", including {len(near_duplicates)} pair(s) within a few points of "
                        f"each other (e.g. {near_duplicates[0][0]} and {near_duplicates[0][1]})"
                        if near_duplicates
                        else ""
                    )
                    + ". A palette this wide is usually accumulated rather than chosen."
                ),
                severity=Severity.MEDIUM,
                modality=Modality.STATIC,
                locator={"colours": [colour for colour, _ in palette.most_common(30)]},
            )

        sizes = Counter()
        for node in nodes:
            style = node.get("style")
            if isinstance(style, dict) and style.get("fontSize"):
                sizes[round(float(style["fontSize"]), 1)] += 1
        if sizes:
            evidence.metric(
                "figma.type_scale",
                float(len(sizes)),
                normalized=1.0
                if len(sizes) <= self.TYPE_SCALE_CEILING
                else max(0.0, 1 - (len(sizes) - self.TYPE_SCALE_CEILING) / 20),
                summary=f"{len(sizes)} distinct font size(s): "
                + ", ".join(f"{size:g}px" for size, _ in sizes.most_common(8)),
            )
            if len(sizes) > self.TYPE_SCALE_CEILING:
                evidence.violation(
                    "figma.type_scale_sprawl",
                    (
                        f"{len(sizes)} different font sizes appear across the file. A type "
                        "scale is a small set of sizes used deliberately; this is a list of "
                        "whatever each layer happened to be set to."
                    ),
                    severity=Severity.LOW,
                    modality=Modality.STATIC,
                )

        shared = document.get("styles") if isinstance(document, dict) else None
        if isinstance(shared, dict) and shared:
            evidence.satisfaction(
                "figma.shared_styles",
                f"{len(shared)} shared style(s) are defined and referenced.",
                modality=Modality.STATIC,
            )
        elif len(nodes) > 40:
            evidence.violation(
                "figma.no_shared_styles",
                (
                    "No shared colour or text styles are defined, so every value in the file "
                    "is a local override with nothing to change centrally."
                ),
                severity=Severity.MEDIUM,
                modality=Modality.STATIC,
            )

        return WorkerResult(
            output={
                "nodes": len(nodes),
                "pages": types.get("CANVAS", 0),
                "frames": types.get("FRAME", 0),
                "components": components,
                "instances": len(instances),
                "palette": len(palette),
            }
        )

    def _walk(self, node: dict, out: list[dict]) -> None:
        stack = [node]
        while stack and len(out) < self.MAX_NODES:
            current = stack.pop()
            if not isinstance(current, dict):
                continue
            out.append(current)
            children = current.get("children")
            if isinstance(children, list):
                stack.extend(child for child in children if isinstance(child, dict))

    @staticmethod
    def _near_duplicates(colours: list[str]) -> list[tuple[str, str]]:
        parsed = [
            (colour, tuple(int(colour[index : index + 2], 16) for index in (1, 3, 5)))
            for colour in colours
            if len(colour) == 7
        ]
        pairs: list[tuple[str, str]] = []
        for index, (name, rgb) in enumerate(parsed):
            for other_name, other_rgb in parsed[index + 1 :]:
                if all(abs(a - b) <= 6 for a, b in zip(rgb, other_rgb, strict=True)):
                    pairs.append((name, other_name))
                    if len(pairs) >= 20:
                        return pairs
        return pairs


__all__ = ["FigmaWorker"]
