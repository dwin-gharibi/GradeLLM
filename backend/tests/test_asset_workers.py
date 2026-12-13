from __future__ import annotations

import io
import json
import plistlib
import struct
import tarfile
import zipfile

import pytest

from gradellm.core.enums import AssetKind, EvidenceKind
from gradellm.evaluation.orchestrator import asset_view
from gradellm.submissions.services import IncomingFile, ingest_submission
from gradellm.workers.base import WorkerContext, worker_registry

pytestmark = pytest.mark.django_db


def run_worker(tenant, assignment, learner, name, path, data):
    submission = ingest_submission(
        tenant=tenant,
        assignment=assignment,
        learner=learner,
        files=[IncomingFile(path=path, data=data)],
    )
    asset = submission.assets.get(path=path)
    view = asset_view(asset)
    worker = worker_registry.get(name)
    ctx = WorkerContext(
        run_id="",
        tenant_slug=tenant.slug,
        assets=[view],
        criteria=[],
        asset=view,
    )
    evidence = worker.builder(ctx)
    result = worker.run(ctx, evidence)
    return asset, evidence.drafts, result


def keys(drafts):
    return {draft.key for draft in drafts}


def find(drafts, key):
    return next(draft for draft in drafts if draft.key == key)


def violations(drafts):
    return {d.key for d in drafts if d.kind == EvidenceKind.VIOLATION}


def workbook_bytes(*, hard_code: bool) -> bytes:
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "Budget"
    sheet["A1"] = "item"
    sheet["B1"] = "unit"
    sheet["C1"] = "qty"
    sheet["D1"] = "total"
    for row in range(2, 8):
        sheet[f"A{row}"] = f"item {row - 1}"
        sheet[f"B{row}"] = 10 * row
        sheet[f"C{row}"] = row
        sheet[f"D{row}"] = f"=B{row}*C{row}"
    if hard_code:
        sheet["D5"] = 999
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def deck_bytes() -> bytes:
    from pptx import Presentation
    from pptx.util import Inches

    deck = Presentation()
    title_layout = deck.slide_layouts[0]
    content_layout = deck.slide_layouts[1]
    blank_layout = deck.slide_layouts[6]

    first = deck.slides.add_slide(title_layout)
    first.shapes.title.text = "Load shedding on the campus grid"
    first.placeholders[1].text = "A measured proposal"

    second = deck.slides.add_slide(content_layout)
    second.shapes.title.text = "Method"
    second.placeholders[1].text = " ".join(["measurement"] * 200)
    second.notes_slide.notes_text_frame.text = "Slow down here; the sample is small."

    deck.slides.add_slide(blank_layout)

    for _ in range(2):
        slide = deck.slides.add_slide(blank_layout)
        slide.shapes.add_textbox(
            Inches(1), Inches(1), Inches(4), Inches(1)
        ).text_frame.text = (
            "Thirteen words of body text with no title placeholder anywhere on this slide"
        )

    buffer = io.BytesIO()
    deck.save(buffer)
    return buffer.getvalue()


def zip_bytes(entries: list[tuple[str, bytes]]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, payload in entries:
            archive.writestr(name, payload)
    return buffer.getvalue()


def binary_stl(triangles: list[tuple]) -> bytes:
    out = bytearray(b"\x00" * 80)
    out += struct.pack("<I", len(triangles))
    for triangle in triangles:
        out += struct.pack("<3f", 0.0, 0.0, 1.0)
        for vertex in triangle:
            out += struct.pack("<3f", *vertex)
        out += struct.pack("<H", 0)
    return bytes(out)


class TestSpreadsheetWorker:
    def test_it_reads_a_real_workbook(self, tenant, assignment, learner):
        asset, drafts, result = run_worker(
            tenant,
            assignment,
            learner,
            "sheet.inspect",
            "budget.xlsx",
            workbook_bytes(hard_code=False),
        )
        assert asset.kind == AssetKind.SPREADSHEET
        assert result.output["sheets"] == 1
        assert result.output["formulas"] == 6
        assert find(drafts, "sheet.formula_cells").value["value"] == 6.0
        assert "sheet.no_hard_coded_overrides" in keys(drafts)

    def test_a_typed_number_in_a_computed_column_is_a_violation(
        self, tenant, assignment, learner
    ):
        _, drafts, result = run_worker(
            tenant,
            assignment,
            learner,
            "sheet.inspect",
            "budget.xlsx",
            workbook_bytes(hard_code=True),
        )
        assert result.output["hard_coded"] == 1
        breach = find(drafts, "sheet.hard_coded_in_formula_column")
        assert "Budget!D5" in breach.summary
        assert breach.locator["cells"][0]["cell"] == "D5"

    def test_a_file_that_is_not_a_workbook_reports_an_error_rather_than_raising(
        self, tenant, assignment, learner
    ):
        _, drafts, result = run_worker(
            tenant,
            assignment,
            learner,
            "sheet.inspect",
            "notes.xlsx",
            b"this is not a workbook",
        )
        assert result.output["sheets"] == 0
        assert find(drafts, "sheet.parse_failed").kind == EvidenceKind.ERROR


class TestDatasetWorker:
    CSV = (
        b"id,score,label\n"
        b"1,10,alpha\n"
        b"2,20,beta\n"
        b"2,20,beta\n"
        b"3,,gamma\n"
        b"4,thirty,delta\n"
        b"5,50\n"
    )

    def test_it_profiles_a_csv(self, tenant, assignment, learner):
        asset, drafts, result = run_worker(
            tenant, assignment, learner, "data.profile", "results.csv", self.CSV
        )
        assert asset.kind == AssetKind.DATASET
        assert result.output["rows"] == 6
        assert result.output["columns"] == 3
        assert result.output["duplicates"] == 1
        assert result.output["ragged"] == 1
        assert "data.ragged_rows" in violations(drafts)
        assert "data.mixed_type_columns" in violations(drafts)
        assert find(drafts, "data.missing_ratio").value["value"] > 0

    def test_a_clean_csv_is_reported_as_rectangular(self, tenant, assignment, learner):
        _, drafts, _ = run_worker(
            tenant,
            assignment,
            learner,
            "data.profile",
            "clean.csv",
            b"a,b\n1,2\n3,4\n",
        )
        assert "data.rectangular" in keys(drafts)
        assert "data.ragged_rows" not in violations(drafts)

    def test_it_reads_json_lines(self, tenant, assignment, learner):
        asset, drafts, result = run_worker(
            tenant,
            assignment,
            learner,
            "data.profile",
            "events.jsonl",
            b'{"a": 1, "b": 2}\n{"a": 3, "b": 4}\n',
        )
        assert asset.kind == AssetKind.DATASET
        assert result.output == {"rows": 2, "columns": 2}
        assert "data.consistent_keys" in keys(drafts)

    def test_a_broken_json_line_names_the_line(self, tenant, assignment, learner):
        _, drafts, _ = run_worker(
            tenant,
            assignment,
            learner,
            "data.profile",
            "events.jsonl",
            b'{"a": 1}\nnot json\n',
        )
        breach = find(drafts, "data.invalid_json_line")
        assert breach.locator["line"] == 2


class TestWebPageWorker:
    PAGE = b"""<!doctype html>
    <html><body>
      <h1>Report</h1>
      <h3>Skipped a level</h3>
      <img src="chart.png">
      <img src="logo.png" alt="The logo">
      <form><input type="text" name="query"></form>
      <a href="/more">click here</a>
    </body></html>"""

    def test_it_finds_accessibility_problems_in_submitted_html(
        self, tenant, assignment, learner
    ):
        asset, drafts, result = run_worker(
            tenant, assignment, learner, "web.accessibility", "index.html", self.PAGE
        )
        assert asset.kind == AssetKind.SOURCE_CODE
        assert result.output["images_without_alt"] == 1
        assert result.output["inputs_without_label"] == 1
        found = violations(drafts)
        assert {
            "web.heading_order",
            "web.images_without_alt",
            "web.inputs_without_label",
            "web.link_text",
            "web.no_landmarks",
        } <= found

    def test_the_worker_matches_html_but_not_python(self, tenant, assignment, learner):
        submission = ingest_submission(
            tenant=tenant,
            assignment=assignment,
            learner=learner,
            files=[
                IncomingFile(path="page.html", data=self.PAGE),
                IncomingFile(path="main.py", data=b"x = 1\n"),
            ],
        )
        worker = worker_registry.get("web.accessibility")
        matched = {a.path for a in submission.assets.all() if worker.matches(asset_view(a))}
        assert matched == {"page.html"}

    def test_a_well_formed_page_passes(self, tenant, assignment, learner):
        _, drafts, _ = run_worker(
            tenant,
            assignment,
            learner,
            "web.accessibility",
            "ok.html",
            b"<html><body><main><h1>A</h1><h2>B</h2>"
            b'<img src="a.png" alt="A chart"></main></body></html>',
        )
        assert "web.heading_order" in keys(drafts)
        assert not violations(drafts)


class TestArchiveWorker:
    def test_it_reads_a_zip_and_reports_its_shape(self, tenant, assignment, learner):
        asset, drafts, result = run_worker(
            tenant,
            assignment,
            learner,
            "archive.inspect",
            "work.zip",
            zip_bytes([("project/main.py", b"print(1)\n"), ("project/README.md", b"# hi\n")]),
        )
        assert asset.kind == AssetKind.ARCHIVE
        assert result.output["format"] == "zip"
        assert result.output["entries"] == 2
        assert "archive.paths_contained" in keys(drafts)

    def test_an_entry_that_escapes_the_extraction_directory_is_critical(
        self, tenant, assignment, learner
    ):
        _, drafts, result = run_worker(
            tenant,
            assignment,
            learner,
            "archive.inspect",
            "evil.zip",
            zip_bytes([("../../etc/passwd", b"root\n"), ("ok.txt", b"fine\n")]),
        )
        assert result.output["escaping"] == 1
        breach = find(drafts, "archive.path_escape")
        assert breach.severity == "critical"
        assert "../../etc/passwd" in breach.locator["entries"]

    def test_operating_system_junk_is_counted(self, tenant, assignment, learner):
        _, drafts, result = run_worker(
            tenant,
            assignment,
            learner,
            "archive.inspect",
            "mac.zip",
            zip_bytes(
                [
                    ("__MACOSX/._main.py", b"\x00"),
                    (".DS_Store", b"\x00"),
                    ("main.py", b"print(1)\n"),
                ]
            ),
        )
        assert result.output["junk"] == 2

    def test_a_tar_symlink_is_reported(self, tenant, assignment, learner):
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as archive:
            payload = b"print(1)\n"
            info = tarfile.TarInfo("main.py")
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
            link = tarfile.TarInfo("shortcut")
            link.type = tarfile.SYMTYPE
            link.linkname = "/etc/passwd"
            archive.addfile(link)

        _, drafts, result = run_worker(
            tenant, assignment, learner, "archive.inspect", "work.tar", buffer.getvalue()
        )
        assert result.output["format"] == "tar"
        assert "archive.symlinks" in violations(drafts)

    def test_two_different_archives_keep_two_different_content_hashes(
        self, tenant, assignment, learner
    ):
        from gradellm.submissions.models import Learner

        def ingest(name, payload):
            other = Learner.objects.create(tenant=tenant, display_name=name)
            submission = ingest_submission(
                tenant=tenant,
                assignment=assignment,
                learner=other,
                files=[IncomingFile(path="work.zip", data=payload)],
            )
            return submission.assets.get(path="work.zip")

        first = ingest("First", zip_bytes([("a.py", b"print(1)\n")]))
        second = ingest("Second", zip_bytes([("a.py", b"print(2)\n")]))

        assert first.size_bytes > 0
        assert first.content_hash != second.content_hash
        assert first.storage_key != second.storage_key

    def test_a_file_that_is_neither_zip_nor_tar_errors_cleanly(
        self, tenant, assignment, learner
    ):
        _, drafts, result = run_worker(
            tenant, assignment, learner, "archive.inspect", "broken.zip", b"not an archive"
        )
        assert result.output["entries"] == 0
        assert find(drafts, "archive.unreadable").kind == EvidenceKind.ERROR


class TestSlidesWorker:
    def test_it_reads_a_real_deck(self, tenant, assignment, learner):
        asset, drafts, result = run_worker(
            tenant, assignment, learner, "slides.inspect", "talk.pptx", deck_bytes()
        )
        assert asset.kind == AssetKind.SLIDES
        assert result.output["slides"] == 5
        assert result.output["dense"] == 1
        assert result.output["empty"] == 1
        assert find(drafts, "slides.notes_coverage").value["value"] == pytest.approx(0.2)
        assert find(drafts, "slides.titled").value["value"] == pytest.approx(0.4)
        assert {"slides.dense_slides", "slides.empty_slides", "slides.untitled"} <= violations(
            drafts
        )

    def test_a_file_that_is_not_a_deck_errors_cleanly(self, tenant, assignment, learner):
        _, drafts, result = run_worker(
            tenant, assignment, learner, "slides.inspect", "talk.pptx", b"nope"
        )
        assert result.output["slides"] == 0
        assert find(drafts, "slides.parse_failed").kind == EvidenceKind.ERROR


class TestMobileBundleWorker:
    def test_it_reads_an_android_package(self, tenant, assignment, learner):
        manifest = (
            b'<?xml version="1.0"?><manifest package="edu.example.app">'
            b'<uses-permission android:name="android.permission.CAMERA"/>'
            b'<uses-permission android:name="android.permission.INTERNET"/>'
            b"</manifest>"
        )
        asset, drafts, result = run_worker(
            tenant,
            assignment,
            learner,
            "bundle.inspect",
            "app.apk",
            zip_bytes(
                [
                    ("AndroidManifest.xml", manifest),
                    ("classes.dex", b"dex\n035\x00"),
                    ("lib/arm64-v8a/libnative.so", b"\x7fELF"),
                    ("META-INF/CERT.RSA", b"\x00\x01"),
                ]
            ),
        )
        assert asset.kind == AssetKind.MOBILE_APP
        assert result.output["platform"] == "android"
        assert "bundle.signed" in keys(drafts)
        assert find(drafts, "bundle.identifier").value["identifier"] == "edu.example.app"
        assert find(drafts, "bundle.native_libraries").value["value"] == 1.0
        sensitive = find(drafts, "bundle.sensitive_permissions")
        assert sensitive.value["permissions"] == ["android.permission.CAMERA"]

    def test_it_reads_an_ios_bundle_and_flags_cleartext(self, tenant, assignment, learner):
        info = plistlib.dumps(
            {
                "CFBundleIdentifier": "edu.example.app",
                "CFBundleShortVersionString": "1.2",
                "NSCameraUsageDescription": "To scan the worksheet",
                "NSAppTransportSecurity": {"NSAllowsArbitraryLoads": True},
            }
        )
        _, drafts, result = run_worker(
            tenant,
            assignment,
            learner,
            "bundle.inspect",
            "app.ipa",
            zip_bytes(
                [
                    ("Payload/App.app/Info.plist", info),
                    ("Payload/App.app/_CodeSignature/CodeResources", b"<plist/>"),
                ]
            ),
        )
        assert result.output["platform"] == "ios"
        assert find(drafts, "bundle.identifier").value["identifier"] == "edu.example.app"
        assert "bundle.cleartext_allowed" in violations(drafts)
        assert "bundle.signed" in keys(drafts)

    def test_an_unsigned_bundle_is_flagged(self, tenant, assignment, learner):
        _, drafts, _ = run_worker(
            tenant,
            assignment,
            learner,
            "bundle.inspect",
            "app.apk",
            zip_bytes([("AndroidManifest.xml", b"<manifest/>")]),
        )
        assert "bundle.unsigned" in violations(drafts)

    def test_a_non_zip_bundle_errors_cleanly(self, tenant, assignment, learner):
        _, drafts, result = run_worker(
            tenant, assignment, learner, "bundle.inspect", "app.apk", b"not a zip"
        )
        assert result.output["entries"] == 0
        assert find(drafts, "bundle.unreadable").kind == EvidenceKind.ERROR


class TestMeshWorker:
    def test_it_reads_a_binary_stl_and_finds_a_degenerate_triangle(
        self, tenant, assignment, learner
    ):
        triangles = [
            ((0, 0, 0), (1, 0, 0), (0, 1, 0)),
            ((0, 0, 0), (1, 0, 0), (2, 0, 0)),
            ((0, 0, 0), (0, 0, 0), (1, 1, 1)),
        ]
        asset, drafts, result = run_worker(
            tenant, assignment, learner, "mesh.inspect", "part.stl", binary_stl(triangles)
        )
        assert asset.kind == AssetKind.MODEL_3D
        assert result.output["format"] == "stl-binary"
        assert result.output["faces"] == 3
        assert result.output["degenerate"] == 1
        assert "mesh.degenerate_faces" in violations(drafts)

    def test_a_truncated_stl_header_is_a_violation(self, tenant, assignment, learner):
        data = bytearray(binary_stl([((0, 0, 0), (1, 0, 0), (0, 1, 0))]))
        struct.pack_into("<I", data, 80, 99)
        _, drafts, _ = run_worker(
            tenant, assignment, learner, "mesh.inspect", "part.stl", bytes(data)
        )
        assert "mesh.header_mismatch" in violations(drafts)

    def test_it_reads_an_obj(self, tenant, assignment, learner):
        obj = (
            b"o cube\n"
            b"v 0 0 0\nv 1 0 0\nv 0 1 0\nv 1 1 0\n"
            b"usemtl matte\n"
            b"f 1 2 3\n"
            b"f 1 2 3 4\n"
            b"f 1 1 2\n"
        )
        _, drafts, result = run_worker(
            tenant, assignment, learner, "mesh.inspect", "cube.obj", obj
        )
        assert result.output["vertices"] == 4
        assert result.output["faces"] == 3
        assert result.output["degenerate"] == 1
        assert find(drafts, "mesh.non_triangular_faces").value["value"] == 1.0
        assert find(drafts, "mesh.bounding_box").value["size"] == [1.0, 1.0, 0.0]
        assert "mesh.flat" in keys(drafts)

    def test_it_reads_a_gltf_and_flags_external_buffers(self, tenant, assignment, learner):
        document = {
            "asset": {"version": "2.0", "generator": "test"},
            "buffers": [{"uri": "scene.bin", "byteLength": 12}],
            "accessors": [
                {"count": 24, "min": [0, 0, 0], "max": [2, 2, 2]},
                {"count": 36},
            ],
            "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
            "materials": [{}],
        }
        _, drafts, result = run_worker(
            tenant,
            assignment,
            learner,
            "mesh.inspect",
            "scene.gltf",
            json.dumps(document).encode(),
        )
        assert result.output == {"format": "gltf", "vertices": 24, "faces": 12, "degenerate": 0}
        assert "mesh.external_buffers" in violations(drafts)

    def test_it_reads_a_glb_container(self, tenant, assignment, learner):
        document = json.dumps(
            {
                "asset": {"version": "2.0"},
                "accessors": [{"count": 3}],
                "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
            }
        ).encode()
        padded = document + b" " * ((4 - len(document) % 4) % 4)
        glb = (
            b"glTF"
            + struct.pack("<II", 2, 12 + 8 + len(padded))
            + struct.pack("<I", len(padded))
            + b"JSON"
            + padded
        )
        _, _, result = run_worker(tenant, assignment, learner, "mesh.inspect", "scene.glb", glb)
        assert result.output["format"] == "glb"
        assert result.output["vertices"] == 3


class TestCadWorker:
    DXF = (
        b"0\nSECTION\n2\nENTITIES\n"
        b"0\nLINE\n8\n0\n"
        b"0\nLINE\n8\n0\n"
        b"0\nCIRCLE\n8\n0\n"
        b"0\nENDSEC\n0\nEOF\n"
    )

    def test_it_reads_a_dxf(self, tenant, assignment, learner):
        asset, drafts, result = run_worker(
            tenant, assignment, learner, "cad.inspect", "plate.dxf", self.DXF
        )
        assert asset.kind == AssetKind.CAD
        assert result.output["format"] == "dxf"
        assert result.output["entities"] == 3
        assert result.output["layers"] == 1
        assert {"cad.single_default_layer", "cad.no_annotation"} <= violations(drafts)

    def test_a_dimensioned_drawing_on_named_layers_passes(self, tenant, assignment, learner):
        dxf = (
            b"0\nSECTION\n2\nENTITIES\n"
            b"0\nLINE\n8\noutline\n"
            b"0\nDIMENSION\n8\ndims\n"
            b"0\nENDSEC\n0\nEOF\n"
        )
        _, drafts, result = run_worker(
            tenant, assignment, learner, "cad.inspect", "plate.dxf", dxf
        )
        assert result.output["layers"] == 2
        assert not violations(drafts)

    def test_it_reads_a_step_file(self, tenant, assignment, learner):
        step = (
            b"ISO-10303-21;\nHEADER;\n"
            b"FILE_DESCRIPTION(('a bracket'),'2;1');\nENDSEC;\nDATA;\n"
            b"#1=CARTESIAN_POINT('',(0.,0.,0.));\n"
            b"#2=CARTESIAN_POINT('',(1.,0.,0.));\n"
            b"#3=DIRECTION('',(0.,0.,1.));\n"
            b"ENDSEC;\nEND-ISO-10303-21;\n"
        )
        _, drafts, result = run_worker(
            tenant, assignment, learner, "cad.inspect", "bracket.step", step
        )
        assert result.output["format"] == "step"
        assert result.output["entities"] == 3
        assert "cad.no_solids" in keys(drafts)


class TestFigmaWorker:
    def build(self, *, components: bool, palette: int, lazy_frames: int = 0) -> bytes:
        children = [
            {
                "type": "RECTANGLE",
                "name": f"Rectangle {index}",
                "fills": [
                    {
                        "type": "SOLID",
                        "color": {"r": index / 60, "g": 0.2, "b": 0.4},
                    }
                ],
            }
            for index in range(palette)
        ]
        children.append(
            {"type": "TEXT", "name": "Heading", "style": {"fontSize": 24}, "fills": []}
        )
        if components:
            children.append({"type": "COMPONENT", "name": "Button/Primary", "children": []})
            children.append(
                {"type": "INSTANCE", "name": "Button/Primary", "componentId": "1:2"}
            )
        children.append({"type": "INSTANCE", "name": "Orphan", "children": []})
        children.extend(
            {"type": "FRAME", "name": f"Frame {index + 2}", "children": []}
            for index in range(lazy_frames)
        )
        return json.dumps(
            {
                "name": "Coursework",
                "styles": {"1:1": {"styleType": "FILL"}} if components else {},
                "document": {
                    "type": "DOCUMENT",
                    "name": "Document",
                    "children": [
                        {
                            "type": "CANVAS",
                            "name": "Page 1",
                            "children": [
                                {"type": "FRAME", "name": "Frame 1", "children": children}
                            ],
                        }
                    ],
                },
            }
        ).encode()

    def test_it_reads_a_figma_export(self, tenant, assignment, learner):
        asset, drafts, result = run_worker(
            tenant,
            assignment,
            learner,
            "design.figma",
            "screens.fig",
            self.build(components=True, palette=4),
        )
        assert asset.kind == AssetKind.FIGMA
        assert result.output["pages"] == 1
        assert result.output["frames"] == 1
        assert result.output["components"] == 1
        assert result.output["palette"] == 4
        assert "figma.shared_styles" in keys(drafts)
        assert "figma.detached_instances" in violations(drafts)

    def test_a_sprawling_palette_is_a_violation(self, tenant, assignment, learner):
        _, drafts, result = run_worker(
            tenant,
            assignment,
            learner,
            "design.figma",
            "screens.fig",
            self.build(components=False, palette=45, lazy_frames=6),
        )
        assert result.output["palette"] > 20
        found = violations(drafts)
        assert {
            "figma.palette_sprawl",
            "figma.no_components",
            "figma.no_shared_styles",
            "figma.default_layer_names",
        } <= found

    def test_a_binary_fig_container_says_what_to_export(self, tenant, assignment, learner):
        _, drafts, result = run_worker(
            tenant,
            assignment,
            learner,
            "design.figma",
            "screens.fig",
            b"fig-kiwi\x00\x01binary",
        )
        assert result.output["nodes"] == 0
        assert "REST API" in find(drafts, "figma.binary_file").summary


class TestTriageWorker:
    def test_it_names_a_database_submitted_under_a_meaningless_extension(
        self, tenant, assignment, learner
    ):
        database = b"SQLite format 3\x00" + b"\x00" * 64
        asset, drafts, result = run_worker(
            tenant, assignment, learner, "asset.triage", "results.bak", database
        )
        assert asset.kind == AssetKind.UNKNOWN
        assert result.output["identified_as"] == "SQLite database"
        assert "triage.extension_mismatch" in violations(drafts)

    def test_a_recognised_image_never_reaches_triage_in_the_first_place(
        self, tenant, assignment, learner
    ):
        submission = ingest_submission(
            tenant=tenant,
            assignment=assignment,
            learner=learner,
            files=[
                IncomingFile(path="screenshot.txt", data=b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)
            ],
        )
        asset = submission.assets.get(path="screenshot.txt")
        assert asset.kind == AssetKind.IMAGE
        assert not worker_registry.get("asset.triage").matches(asset_view(asset))

    def test_an_empty_file_is_reported(self, tenant, assignment, learner):
        _, drafts, result = run_worker(
            tenant, assignment, learner, "asset.triage", "essay.unknownext", b""
        )
        assert result.output["identified_as"] == "empty"
        assert "triage.empty_file" in violations(drafts)

    def test_mixed_line_endings_and_a_bom_are_reported(self, tenant, assignment, learner):
        data = b"\xef\xbb\xbfline one\r\nline two\nline three\r\n"
        _, drafts, result = run_worker(
            tenant, assignment, learner, "asset.triage", "notes.unknownext", data
        )
        assert result.output["identified_as"] == "plain text"
        found = violations(drafts)
        assert {"triage.utf8_bom", "triage.mixed_line_endings"} <= found

    def test_a_docx_inside_a_zip_is_named(self, tenant, assignment, learner):
        payload = zip_bytes(
            [
                ("[Content_Types].xml", b"<Types/>"),
                ("word/document.xml", b"<document/>"),
            ]
        )
        _, drafts, result = run_worker(
            tenant, assignment, learner, "asset.triage", "essay.unknownext", payload
        )
        assert result.output["identified_as"] == "Word document"


class TestAnAssetThatCannotBeRead:
    @staticmethod
    def view(**overrides):
        from gradellm.workers import base

        fields = {
            "id": "a1",
            "path": "report.pdf",
            "kind": "document",
            "mime_type": "application/pdf",
            "language": "",
            "size_bytes": 4096,
            "content_hash": "deadbeef",
            "detected": {},
            "metadata": {},
            "text": "",
            "storage_key": "tenant/report.pdf",
        }
        fields.update(overrides)
        return base.AssetView(**fields)

    @staticmethod
    def storage_is_down(monkeypatch):
        def unavailable(_asset):
            raise OSError("the bucket said no")

        monkeypatch.setattr("gradellm.submissions.storage.read_asset_bytes", unavailable)

    def test_a_storage_failure_is_not_graded_as_an_empty_file(self, monkeypatch):
        from gradellm.core.exceptions import WorkerError
        from gradellm.workers import base

        self.storage_is_down(monkeypatch)

        with pytest.raises(WorkerError, match="could not be read"):
            base.asset_bytes(self.view())

    def test_an_asset_that_is_genuinely_empty_is_still_empty(self):
        from gradellm.workers import base

        assert base.asset_bytes(self.view(storage_key="", size_bytes=0)) == b""

    def test_the_inline_copy_is_used_when_storage_is_down(self, monkeypatch):
        import base64

        from gradellm.workers import base

        self.storage_is_down(monkeypatch)
        asset = self.view(metadata={"content_b64": base64.b64encode(b"print(1)\n").decode()})

        assert base.asset_bytes(asset) == b"print(1)\n"

    def test_extracted_text_is_used_when_storage_is_down(self, monkeypatch):
        from gradellm.workers import base

        self.storage_is_down(monkeypatch)

        assert base.asset_bytes(self.view(text="hello")) == b"hello"
