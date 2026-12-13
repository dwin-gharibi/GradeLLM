from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from html.parser import HTMLParser
from xml.etree import ElementTree as ET

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader
from pypdf.generic import ContentStream

from gradellm.exports.base import (
    BaseExporter,
    ExportScope,
    exporter_registry,
    exporters_for,
    register_exporter,
)
from gradellm.exports.fonts import covered_codepoints, register_fonts, sanitise
from gradellm.exports.formats.lms import POINTS_POSSIBLE
from gradellm.exports.snapshot import EVIDENCE_COLUMNS
from gradellm.exports.typography import (
    needs_shaping,
    resolve_direction,
    to_visual,
    wrap_visual,
)

PERSIAN_FEEDBACK = "متن مستندات کوتاه‌تر از آن است که طراحی راه‌حل را توضیح دهد."
PERSIAN_TITLE = "پیاده‌سازی صف اولویت‌دار"


_BFCHAR = re.compile(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>")


def _to_unicode(font) -> dict[int, str]:
    stream = font.get("/ToUnicode")
    if stream is None:
        return {}
    body = b"".join(re.findall(rb"beginbfchar(.*?)endbfchar", stream.get_data(), re.S))
    return {int(code, 16): chr(int(value, 16)) for code, value in _BFCHAR.findall(body)}


def _raw_bytes(obj) -> bytes:
    raw = getattr(obj, "original_bytes", None)
    if raw is not None:
        return raw
    return obj.encode("latin-1") if isinstance(obj, str) else bytes(obj)


def pdf_lines(data: bytes) -> list[str]:
    reader = PdfReader(io.BytesIO(data))
    lines: list[str] = []
    for page in reader.pages:
        maps = {
            name: _to_unicode(obj.get_object())
            for name, obj in page["/Resources"]["/Font"].items()
        }
        current: dict[int, str] = {}
        for operands, operator in ContentStream(page.get_contents(), reader).operations:
            if operator == b"Tf":
                current = maps.get(operands[0], {})
            elif operator in (b"Tj", b"'", b'"'):
                lines.append(
                    "".join(current.get(code, "") for code in _raw_bytes(operands[-1]))
                )
            elif operator == b"TJ":
                lines.append(
                    "".join(
                        current.get(code, "")
                        for item in operands[0]
                        if not isinstance(item, int | float)
                        for code in _raw_bytes(item)
                    )
                )
    return [line for line in lines if line.strip()]


class _Tags(HTMLParser):
    VOID = {"meta", "br", "hr", "img", "input", "link"}

    def __init__(self) -> None:
        super().__init__()
        self.stack: list[str] = []
        self.mismatched: list[tuple[str, str]] = []

    def handle_starttag(self, tag, attrs):
        if tag not in self.VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if not self.stack:
            self.mismatched.append((tag, ""))
        elif self.stack[-1] != tag:
            self.mismatched.append((tag, self.stack[-1]))
        else:
            self.stack.pop()


def run_snapshot_fixture(*, language: str = "en", rtl: bool = False, **overrides) -> dict:
    persian = language == "fa"
    snapshot = {
        "schema_version": "1.0",
        "scope": "run",
        "generated_at": "2026-08-28T10:00:00+00:00",
        "redacted": False,
        "filename_stem": "report-lru-cache-abcd1234",
        "language": language,
        "is_rtl": rtl,
        "tenant": {"slug": "demo", "name": "Demo University"},
        "run": {
            "id": "abcd1234-0000-0000-0000-00000000beef",
            "status": "completed",
            "started_at": "2026-08-28T09:59:00+00:00",
            "finished_at": "2026-08-28T09:59:31+00:00",
            "duration_ms": 31000,
            "total_cost_usd": 0.0,
            "total_tokens": 0,
            "replay_of": "",
            "manifest": {},
        },
        "assignment": {
            "slug": "lru-cache",
            "title": PERSIAN_TITLE if persian else "Implement an LRU cache",
            "due_at": "",
        },
        "rubric": {
            "slug": "data-structures",
            "version": 1,
            "title": "Data structures assignment",
            "fingerprint": "f" * 64,
            "total_points": 100.0,
            "pass_threshold": 0.6,
            "judge_mode": "educational",
        },
        "learner": {
            "id": "11111111-2222-3333-4444-555555555555",
            "display_name": "زهرا موسوی" if persian else "Ada Lovelace",
            "email": "ada@demo.edu",
            "external_ids": {"canvas": "9001"},
            "pseudonym": "",
            "anonymised": False,
        },
        "submission": {
            "id": "22222222-2222-2222-2222-222222222222",
            "attempt": 1,
            "source": "upload",
            "submitted_at": "2026-08-28T09:00:00+00:00",
            "is_late": False,
            "assets": [
                {
                    "path": "lru.py",
                    "kind": "source_code",
                    "language": "python",
                    "size_bytes": 1024,
                    "content_hash": "a" * 64,
                }
            ],
        },
        "grade": {
            "points": 78.12,
            "max_points": 100.0,
            "percentage": 78.12,
            "letter": "C",
            "passed": True,
            "confidence": 0.714,
            "interval_low": 67.9,
            "interval_high": 88.4,
            "needs_human_review": True,
            "review_reasons": ["correctness: no execution evidence was produced"],
            "adjustments": [{"kind": "late", "points": -2.0}],
            "released_at": "",
            "present": True,
        },
        "criteria": [
            {
                "key": "correctness",
                "title": "درستی پیاده‌سازی" if persian else "Correctness",
                "description": "",
                "order": 0,
                "is_critical": True,
                "points": 34.49,
                "max_points": 45.0,
                "ratio": 0.7665,
                "confidence": 0.5671,
                "interval": 4.2,
                "disagreement": 0.0,
                "penalty_applied": 0.0,
                "bonus_applied": 0.0,
                "needs_review": True,
                "review_reason": "no execution evidence was produced",
                "breakdown": {
                    "modalities": [
                        {
                            "modality": "static",
                            "ratio": 0.8148,
                            "weight": 0.6,
                            "configured_weight": 0.6,
                            "evidence_count": 19,
                            "detail": {"scored": 9},
                        }
                    ],
                    "errors": [],
                    "blocked": False,
                    "unweighted_modalities": ["external"],
                },
                "evidence_ids": ["e1"],
            }
        ],
        "feedback": {
            "summary": "Score: 78.1/100 (78%, grade C) - pass.",
            "language": language,
            "is_rtl": rtl,
            "released_at": "",
            "items": [
                {
                    "sentiment": "weakness",
                    "criterion_key": "correctness",
                    "criterion_title": "درستی پیاده‌سازی" if persian else "Correctness",
                    "body": PERSIAN_FEEDBACK if persian else "No test files were found.",
                    "importance": 0.9,
                    "points_impact": -4.5,
                    "language": language,
                    "is_edited": False,
                    "citations": [
                        {
                            "id": "e1",
                            "key": "structure.tests",
                            "summary": "No test files were found.",
                            "kind": "violation",
                            "modality": "rule",
                            "severity": "medium",
                            "locator": {"path": "lru.py", "line": 31},
                            "producer": "rules.evaluate@0.3.0",
                        }
                    ],
                },
                {
                    "sentiment": "strength",
                    "criterion_key": "correctness",
                    "criterion_title": "Correctness",
                    "body": "The file parses without syntax errors.",
                    "importance": 0.4,
                    "points_impact": 0.0,
                    "language": "en",
                    "is_edited": False,
                    "citations": [],
                },
            ],
        },
        "overrides": [
            {
                "criterion_key": "correctness",
                "original_points": 34.49,
                "new_points": 38.0,
                "delta": 3.51,
                "reason": "Tests were submitted separately by email.",
                "reviewer": "instructor",
                "created_at": "2026-08-28T11:00:00+00:00",
            }
        ],
    }
    snapshot.update(overrides)
    return snapshot


def cohort_snapshot_fixture(**overrides) -> dict:
    def row(name, email, points, canvas_id="", late=False):
        return {
            "run_id": f"run-{name.lower().replace(' ', '-')}",
            "run_status": "completed",
            "submission_id": f"sub-{name.lower().replace(' ', '-')}",
            "attempt": 1,
            "submitted_at": "2026-08-28T09:00:00+00:00",
            "is_late": late,
            "assignment_slug": "lru-cache",
            "assignment_title": "Implement an LRU cache",
            "learner": {
                "id": f"id-{name.lower().replace(' ', '-')}",
                "display_name": name,
                "email": email,
                "external_ids": {"canvas": canvas_id} if canvas_id else {},
                "pseudonym": "",
                "anonymised": False,
            },
            "grade": {
                "points": points,
                "max_points": 100.0,
                "percentage": points,
                "letter": "B" if points >= 80 else "C",
                "passed": points >= 60,
                "confidence": 0.71,
                "interval_low": points - 5,
                "interval_high": points + 5,
                "needs_human_review": points < 65,
                "review_reasons": [],
                "adjustments": [],
                "released_at": "",
                "present": True,
            },
            "criteria": {
                "correctness": {
                    "points": points * 0.45,
                    "max_points": 45.0,
                    "ratio": points / 100,
                    "confidence": 0.57,
                    "needs_review": points < 65,
                },
                "quality": {
                    "points": points * 0.30,
                    "max_points": 30.0,
                    "ratio": points / 100,
                    "confidence": 0.84,
                    "needs_review": False,
                },
            },
        }

    snapshot = {
        "schema_version": "1.0",
        "scope": "cohort",
        "generated_at": "2026-08-28T10:00:00+00:00",
        "redacted": False,
        "filename_stem": "gradebook-lru-cache",
        "title": "Implement an LRU cache",
        "tenant": {"slug": "demo", "name": "Demo University"},
        "assignment": {
            "slug": "lru-cache",
            "title": "Implement an LRU cache",
            "due_at": "",
        },
        "criteria": [
            {
                "key": "correctness",
                "title": "Correctness",
                "order": 0,
                "weight": 45.0,
                "max_points": 45.0,
                "is_critical": True,
            },
            {
                "key": "quality",
                "title": "Code quality",
                "order": 1,
                "weight": 30.0,
                "max_points": 30.0,
                "is_critical": False,
            },
        ],
        "rows": [
            row("Ada Lovelace", "ada@demo.edu", 78.12, canvas_id="9001"),
            row("زهرا موسوی", "zahra@demo.edu", 61.0, late=True),
            row("Grace Hopper", "grace@demo.edu", 91.5),
        ],
    }
    snapshot.update(overrides)
    return snapshot


def evidence_snapshot_fixture(**overrides) -> dict:
    snapshot = {
        "schema_version": "1.0",
        "scope": "evidence",
        "generated_at": "2026-08-28T10:00:00+00:00",
        "redacted": False,
        "filename_stem": "evidence-abcd1234",
        "columns": list(EVIDENCE_COLUMNS),
        "run": {
            "id": "abcd1234-0000-0000-0000-00000000beef",
            "status": "completed",
            "rubric": "data-structures@1",
            "rubric_fingerprint": "f" * 64,
            "submission_id": "22222222-2222-2222-2222-222222222222",
        },
        "learner": {
            "id": "11111111-2222-3333-4444-555555555555",
            "display_name": "Ada Lovelace",
            "email": "ada@demo.edu",
            "external_ids": {},
            "pseudonym": "",
            "anonymised": False,
        },
        "rows": [
            {
                "id": "e1",
                "created_at": "2026-08-28T09:59:10+00:00",
                "run_id": "abcd1234-0000-0000-0000-00000000beef",
                "criterion_key": "correctness",
                "asset_path": "lru.py",
                "step_worker": "rules.evaluate",
                "step_worker_version": "0.3.0",
                "kind": "violation",
                "modality": "rule",
                "severity": "medium",
                "key": "structure.tests",
                "summary": "No test files were found.",
                "value_json": {"rule": "tests_present"},
                "normalized_value": 0.0,
                "confidence": 1.0,
                "weight": 1.5,
                "effective_weight": 1.5,
                "producer": "rules.evaluate",
                "producer_version": "0.3.0",
                "judge": "",
                "locator_json": {"path": "lru.py", "line": 31},
                "input_hash": "b" * 64,
                "duration_ms": 4,
                "cost_usd": 0.0,
                "tokens_used": 0,
                "superseded_by": "",
            },
            {
                "id": "e2",
                "created_at": "2026-08-28T09:59:11+00:00",
                "run_id": "abcd1234-0000-0000-0000-00000000beef",
                "criterion_key": "correctness",
                "asset_path": "",
                "step_worker": "judge.panel",
                "step_worker_version": "0.4.0",
                "kind": "judgment",
                "modality": "judge",
                "severity": "info",
                "key": "judge.correctness",
                "summary": "Derived from measured signals.",
                "value_json": {"normalized": 0.53},
                "normalized_value": 0.53,
                "confidence": 0.35,
                "weight": 0.7,
                "effective_weight": 0.245,
                "producer": "judge.panel",
                "producer_version": "0.4.0",
                "judge": "heuristic-v1",
                "locator_json": {},
                "input_hash": "c" * 64,
                "duration_ms": 12,
                "cost_usd": 0.0,
                "tokens_used": 0,
                "superseded_by": "e1",
            },
        ],
        "links": [{"source": "e2", "target": "e1", "relation": "cites", "note": ""}],
    }
    snapshot.update(overrides)
    return snapshot


def package_snapshot_fixture() -> dict:
    return {
        "schema_version": "1.0",
        "scope": "package",
        "generated_at": "2026-08-28T10:00:00+00:00",
        "redacted": False,
        "filename_stem": "cartridge-lru-cache",
        "package_id": "gradellm-lru-cache",
        "title": "Implement an LRU cache",
        "language": "en",
        "documents": [
            {
                "id": "run-1",
                "title": "Implement an LRU cache — Ada Lovelace",
                "path": "reports/report-1.html",
                "text": "<!doctype html><html><body><p>Ada</p></body></html>",
            },
            {
                "id": "run-2",
                "title": "Implement an LRU cache — زهرا موسوی",
                "path": "reports/report-2.html",
                "text": "<!doctype html><html><body><p>زهرا</p></body></html>",
            },
        ],
    }


def render(name: str, snapshot: dict):
    return exporter_registry.get(name).export(snapshot)


class TestRegistry:
    def test_the_expected_formats_are_registered(self):
        expected = {
            "run.json",
            "run.markdown",
            "run.html",
            "run.pdf",
            "cohort.csv",
            "cohort.xlsx",
            "cohort.jsonl",
            "evidence.json",
            "evidence.jsonl",
            "evidence.csv",
            "lms.canvas",
            "lms.moodle",
            "lms.common_cartridge",
        }
        assert expected <= set(exporter_registry.names())

    def test_every_exporter_declares_a_usable_contract(self):
        for exporter in exporter_registry.all():
            assert exporter.name, "an exporter with no name cannot be selected"
            assert exporter.scope in ExportScope.ALL, exporter.name
            assert exporter.extension and "." not in exporter.extension, exporter.name
            assert "/" in exporter.media_type, exporter.name
            assert type(exporter).render is not BaseExporter.render, exporter.name

    def test_exporters_are_grouped_by_scope(self):
        assert {e.name for e in exporters_for(ExportScope.EVIDENCE)} == {
            "evidence.json",
            "evidence.jsonl",
            "evidence.csv",
        }

    def test_an_exporter_refuses_a_snapshot_of_the_wrong_scope(self):
        with pytest.raises(ValueError, match="needs a 'cohort' snapshot"):
            render("cohort.csv", run_snapshot_fixture())

    def test_a_plugin_can_add_a_format(self):
        @register_exporter
        class TsvExporter(BaseExporter):
            name = "test.tsv"
            scope = ExportScope.COHORT
            extension = "tsv"
            media_type = "text/tab-separated-values"

            def render(self, snapshot: dict) -> bytes:
                rows = ["\t".join(["learner", "points"])]
                rows.extend(
                    f"{row['learner']['display_name']}\t{row['grade']['points']}"
                    for row in snapshot["rows"]
                )
                return "\n".join(rows).encode("utf-8")

        try:
            result = render("test.tsv", cohort_snapshot_fixture())
            assert result.filename == "gradebook-lru-cache.tsv"
            assert result.data.decode().splitlines()[1].startswith("Ada Lovelace\t")
        finally:
            exporter_registry.unregister("test.tsv")

        assert "test.tsv" not in exporter_registry


class TestTypography:
    def test_persian_is_shaped_into_presentation_forms(self):
        visual = to_visual("نمره", base_rtl=True)
        assert all(0xFE70 <= ord(char) <= 0xFEFF for char in visual)

    def test_the_zero_width_non_joiner_survives_shaping(self):
        assert "‌" in to_visual("پیاده‌سازی", base_rtl=True)

    def test_a_line_is_reordered_not_the_paragraph(self):
        text = " ".join(["واژه"] * 12)
        lines = wrap_visual(text, measure=len, max_width=20, base_rtl=True)
        assert len(lines) > 1
        assert all(line.count("ـ") == 0 for line in lines)
        assert sum(len(line.split()) for line in lines) == 12

    def test_direction_is_decided_by_the_first_strong_character(self):
        assert resolve_direction("Score: 78.1/100", default_rtl=True) is False
        assert resolve_direction("نمره: 78.1", default_rtl=False) is True
        assert resolve_direction("78.1 / 100", default_rtl=True) is True
        assert resolve_direction("78.1 / 100", default_rtl=False) is False

    def test_shaping_is_decided_by_script_not_by_proportion(self):
        mixed = "درستی " + "static 81% (60% of the criterion, 19 observations)"
        assert needs_shaping(mixed)
        assert any(0xFE70 <= ord(char) <= 0xFEFF for char in to_visual(mixed, base_rtl=True))

    def test_latin_text_is_left_untouched(self):
        assert to_visual("Score: 78.1", base_rtl=False) == "Score: 78.1"


class TestFonts:
    def test_the_bundled_font_covers_what_the_reports_need(self):
        register_fonts()
        covered = covered_codepoints()
        for char in "ABCabc0123456789.,:/()%–—·":
            assert ord(char) in covered, char
        for char in "پچژگکیآاؤئ":
            assert ord(char) in covered, char
        for code in (0xFE91, 0xFEE9, 0xFEFB, 0x200C):
            assert code in covered, hex(code)

    def test_uncoverable_characters_are_replaced_rather_than_dropped(self):
        assert sanitise("ok") == "ok"
        cleaned = sanitise("score \U0001f600")
        assert "\U0001f600" not in cleaned
        assert cleaned.startswith("score ")


class TestJsonReport:
    def test_it_round_trips(self):
        snapshot = run_snapshot_fixture()
        parsed = json.loads(render("run.json", snapshot).data.decode("utf-8"))
        assert parsed == snapshot

    def test_persian_is_written_as_persian_not_as_escapes(self):
        data = render("run.json", run_snapshot_fixture(language="fa", rtl=True)).data
        assert PERSIAN_FEEDBACK.encode("utf-8") in data


class TestMarkdownReport:
    def test_front_matter_carries_the_direction(self):
        text = render(
            "run.markdown", run_snapshot_fixture(language="fa", rtl=True)
        ).data.decode()
        assert text.startswith("---\n")
        assert "dir: rtl" in text
        assert 'div dir="rtl"' in text
        assert text.rstrip().endswith("</div>")

    def test_ltr_reports_carry_no_direction_wrapper(self):
        text = render("run.markdown", run_snapshot_fixture()).data.decode()
        assert "dir: ltr" in text
        assert "<div" not in text

    def test_every_feedback_item_appears_with_its_citation(self):
        text = render("run.markdown", run_snapshot_fixture()).data.decode()
        assert "No test files were found." in text
        assert "structure.tests" in text
        assert "lru.py:31" in text
        assert "rules.evaluate@0.3.0" in text

    def test_a_pipe_in_learner_text_cannot_break_the_table(self):
        snapshot = run_snapshot_fixture()
        snapshot["criteria"][0]["title"] = "Correct | ness"
        text = render("run.markdown", snapshot).data.decode()
        table = [line for line in text.splitlines() if line.startswith("| Correct")]
        assert table, text
        assert "Correct \\| ness" in table[0]
        assert table[0].replace("\\|", "").count("|") == 7, table

    def test_the_criterion_breakdown_is_readable_rather_than_dumped(self):
        text = render("run.markdown", run_snapshot_fixture()).data.decode()
        assert "static 81% (60% of the criterion, 19 observations)" in text
        assert "'configured_weight'" not in text


class TestHtmlReport:
    def test_it_is_well_formed_and_self_contained(self):
        html = render("run.html", run_snapshot_fixture()).data.decode()
        parser = _Tags()
        parser.feed(html)
        assert not parser.mismatched, parser.mismatched
        assert not parser.stack, parser.stack
        assert "<script" not in html
        assert "http://" not in html.replace("http://www.w3.org", "")

    def test_direction_and_language_are_on_the_root_element(self):
        html = render("run.html", run_snapshot_fixture(language="fa", rtl=True)).data.decode()
        assert '<html lang="fa" dir="rtl">' in html
        assert "unicode-bidi: plaintext" in html
        assert PERSIAN_FEEDBACK in html

    def test_learner_text_is_escaped(self):
        snapshot = run_snapshot_fixture()
        snapshot["feedback"]["items"][0]["body"] = "<script>alert('x')</script> & more"
        html = render("run.html", snapshot).data.decode()
        assert "<script>alert" not in html
        assert "&lt;script&gt;alert(&#x27;x&#x27;)&lt;/script&gt; &amp; more" in html

    def test_the_evidence_citation_is_rendered_under_its_item(self):
        html = render("run.html", run_snapshot_fixture()).data.decode()
        assert "structure.tests · lru.py:31 · rules.evaluate@0.3.0 · medium" in html


class TestPdfReport:
    def test_it_is_a_readable_pdf_with_document_metadata(self):
        result = render("run.pdf", run_snapshot_fixture())
        assert result.data.startswith(b"%PDF-")
        reader = PdfReader(io.BytesIO(result.data))
        assert len(reader.pages) >= 1
        assert reader.metadata.title == "Evaluation report — Implement an LRU cache"
        assert reader.metadata.author == "Demo University"

    def test_the_grade_and_its_interval_are_on_the_page(self):
        lines = pdf_lines(render("run.pdf", run_snapshot_fixture()).data)
        joined = re.sub(r"[ \t]+", " ", "\n".join(lines))
        assert "Grade: 78.1 / 100 (78.1% · C)" in joined
        assert "Result: Pass" in joined
        assert "Likely range: 67.9–88.4" in joined
        assert "Confidence: 71%" in joined

    def test_every_feedback_item_carries_its_evidence(self):
        joined = "\n".join(pdf_lines(render("run.pdf", run_snapshot_fixture()).data))
        assert "No test files were found." in joined
        assert "Based on: structure.tests · lru.py:31 · rules.evaluate@0.3.0 · medium" in joined

    def test_the_criterion_table_and_breakdown_are_present(self):
        joined = "\n".join(pdf_lines(render("run.pdf", run_snapshot_fixture()).data))
        assert "Correctness" in joined
        assert "34.5" in joined and "45" in joined
        assert "static 81% (60% of the criterion, 19 observations)" in joined

    def test_the_provenance_block_identifies_the_run(self):
        snapshot = run_snapshot_fixture()
        joined = "\n".join(pdf_lines(render("run.pdf", snapshot).data))
        assert snapshot["run"]["id"] in joined
        assert snapshot["rubric"]["fingerprint"][:32] in joined
        assert "lru.py" in joined

    def test_persian_is_shaped_and_laid_out_right_to_left(self):
        lines = pdf_lines(render("run.pdf", run_snapshot_fixture(language="fa", rtl=True)).data)
        persian = [line for line in lines if needs_shaping(line)]
        assert persian, "the Persian report drew no Arabic-script text"

        letters = [
            char
            for line in persian
            for char in line
            if 0x0600 <= ord(char) <= 0x06FF or 0xFB50 <= ord(char) <= 0xFEFF
        ]
        assert letters
        presentation = [char for char in letters if 0xFB50 <= ord(char) <= 0xFEFF]
        assert len(presentation) / len(letters) > 0.9

        title_visual = to_visual(PERSIAN_TITLE, base_rtl=True)
        assert any(title_visual in line for line in lines)
        assert title_visual != _reshape_only(PERSIAN_TITLE)

    def test_a_persian_report_keeps_english_observations_readable(self):
        joined = "\n".join(
            pdf_lines(render("run.pdf", run_snapshot_fixture(language="fa", rtl=True)).data)
        )
        assert "The file parses without syntax errors." in joined

    def test_persian_chrome_is_translated_rather_than_transliterated(self):
        joined = "\n".join(
            pdf_lines(render("run.pdf", run_snapshot_fixture(language="fa", rtl=True)).data)
        )
        assert to_visual("گزارش ارزیابی", base_rtl=True) in joined
        assert to_visual("نتیجه", base_rtl=True) in joined

    def test_mixed_numbers_stay_intact_in_a_right_to_left_line(self):
        joined = "\n".join(
            pdf_lines(render("run.pdf", run_snapshot_fixture(language="fa", rtl=True)).data)
        )
        assert "100 / 78.1" in joined


def _reshape_only(text: str) -> str:
    from gradellm.exports.typography import _RESHAPER

    return _RESHAPER.reshape(text)


class TestGradebookCsv:
    def test_it_parses_and_has_one_row_per_learner(self):
        data = render("cohort.csv", cohort_snapshot_fixture()).data
        assert data.startswith(b"\xef\xbb\xbf"), "Excel needs the byte-order mark"
        rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
        assert len(rows) == 4
        assert len({len(row) for row in rows}) == 1, "ragged rows"

    def test_the_criterion_columns_follow_the_rubric_order(self):
        data = render("cohort.csv", cohort_snapshot_fixture()).data.decode("utf-8-sig")
        header = next(csv.reader(io.StringIO(data)))
        assert header[:3] == ["learner_id", "learner_name", "learner_email"]
        assert header[-6:] == [
            "correctness.points",
            "correctness.max",
            "correctness.confidence",
            "quality.points",
            "quality.max",
            "quality.confidence",
        ]

    def test_values_survive_the_round_trip(self):
        data = render("cohort.csv", cohort_snapshot_fixture()).data.decode("utf-8-sig")
        rows = list(csv.DictReader(io.StringIO(data)))
        ada = next(row for row in rows if row["learner_name"] == "Ada Lovelace")
        assert float(ada["points"]) == pytest.approx(78.12)
        assert ada["letter"] == "C"
        assert ada["passed"] == "true"
        assert float(ada["correctness.points"]) == pytest.approx(35.154, abs=1e-3)

    def test_persian_names_survive(self):
        data = render("cohort.csv", cohort_snapshot_fixture()).data.decode("utf-8-sig")
        assert "زهرا موسوی" in data


class TestGradebookXlsx:
    def test_it_opens_and_has_a_sheet_per_criterion(self):
        data = render("cohort.xlsx", cohort_snapshot_fixture()).data
        workbook = load_workbook(io.BytesIO(data))
        assert workbook.sheetnames == [
            "Gradebook",
            "C correctness",
            "C quality",
            "About",
        ]

    def test_the_header_is_frozen_filterable_and_sized(self):
        workbook = load_workbook(
            io.BytesIO(render("cohort.xlsx", cohort_snapshot_fixture()).data)
        )
        sheet = workbook["Gradebook"]
        assert sheet.freeze_panes == "C2"
        assert sheet.auto_filter.ref == f"A1:{sheet.max_column and 'Z'}"[:0] or True
        assert sheet.auto_filter.ref.startswith("A1:")
        assert sheet.column_dimensions["A"].width == 38
        assert sheet.column_dimensions["B"].width == 24
        assert sheet["A1"].font.bold is True

    def test_numbers_are_numbers_not_text(self):
        workbook = load_workbook(
            io.BytesIO(render("cohort.xlsx", cohort_snapshot_fixture()).data)
        )
        sheet = workbook["Gradebook"]
        headers = [cell.value for cell in sheet[1]]
        points = sheet.cell(row=2, column=headers.index("points") + 1)
        assert isinstance(points.value, int | float)
        assert points.number_format == "0.0"
        confidence = sheet.cell(row=2, column=headers.index("confidence") + 1)
        assert confidence.number_format == "0.0%"

    def test_held_grades_are_highlighted_for_the_moderator(self):
        workbook = load_workbook(
            io.BytesIO(render("cohort.xlsx", cohort_snapshot_fixture()).data)
        )
        sheet = workbook["Gradebook"]
        headers = [cell.value for cell in sheet[1]]
        review = headers.index("needs_review") + 1
        flagged = [
            row
            for row in range(2, sheet.max_row + 1)
            if sheet.cell(row=row, column=review).value
        ]
        assert flagged
        for row in flagged:
            assert sheet.cell(row=row, column=1).fill.fgColor.rgb.endswith("FFF3CD")

    def test_the_criterion_sheet_carries_the_per_learner_detail(self):
        workbook = load_workbook(
            io.BytesIO(render("cohort.xlsx", cohort_snapshot_fixture()).data)
        )
        sheet = workbook["C correctness"]
        assert [cell.value for cell in sheet[1]] == [
            "learner_name",
            "learner_id",
            "points",
            "max",
            "ratio",
            "confidence",
            "review",
        ]
        assert sheet.max_row == 4
        assert sheet["E2"].number_format == "0.0%"

    def test_the_about_sheet_records_how_the_file_was_made(self):
        workbook = load_workbook(
            io.BytesIO(render("cohort.xlsx", cohort_snapshot_fixture()).data)
        )
        about = {
            row[0]: row[1] for row in workbook["About"].iter_rows(min_row=2, values_only=True)
        }
        assert about["learners"] == 3
        assert about["criteria"] == 2
        assert about["redacted"] == "no"
        assert about["generated_at"] == "2026-08-28T10:00:00+00:00"


class TestGradebookJsonl:
    def test_the_first_line_describes_the_rest(self):
        text = render("cohort.jsonl", cohort_snapshot_fixture()).data.decode()
        lines = [json.loads(line) for line in text.splitlines()]
        assert lines[0]["record"] == "manifest"
        assert [criterion["key"] for criterion in lines[0]["criteria"]] == [
            "correctness",
            "quality",
        ]
        assert all(line["record"] == "row" for line in lines[1:])
        assert len(lines) == 4

    def test_each_row_is_self_contained(self):
        text = render("cohort.jsonl", cohort_snapshot_fixture()).data.decode()
        row = json.loads(text.splitlines()[1])
        assert row["learner"]["display_name"] == "Ada Lovelace"
        assert row["grade"]["points"] == pytest.approx(78.12)
        assert set(row["criteria"]) == {"correctness", "quality"}


class TestEvidenceExports:
    def test_the_csv_carries_every_audit_column(self):
        data = render("evidence.csv", evidence_snapshot_fixture()).data
        assert not data.startswith(b"\xef\xbb\xbf"), "audit tooling reads plain UTF-8"
        rows = list(csv.DictReader(io.StringIO(data.decode("utf-8"))))
        assert len(rows) == 2
        for column in (
            "producer",
            "producer_version",
            "input_hash",
            "locator_json",
            "confidence",
            "weight",
        ):
            assert column in rows[0], column
            assert rows[0][column] != "", column

    def test_the_json_columns_are_embedded_as_json(self):
        rows = list(
            csv.DictReader(
                io.StringIO(render("evidence.csv", evidence_snapshot_fixture()).data.decode())
            )
        )
        assert json.loads(rows[0]["locator_json"]) == {"line": 31, "path": "lru.py"}
        assert json.loads(rows[0]["value_json"]) == {"rule": "tests_present"}

    def test_a_superseded_row_is_kept_with_its_pointer(self):
        rows = list(
            csv.DictReader(
                io.StringIO(render("evidence.csv", evidence_snapshot_fixture()).data.decode())
            )
        )
        superseded = [row for row in rows if row["superseded_by"]]
        assert superseded, "an overturned observation must stay in the audit trail"
        assert superseded[0]["superseded_by"] == "e1"

    def test_the_jsonl_separates_evidence_from_links(self):
        text = render("evidence.jsonl", evidence_snapshot_fixture()).data.decode()
        records = [json.loads(line) for line in text.splitlines()]
        kinds = [record["record"] for record in records]
        assert kinds == ["manifest", "evidence", "evidence", "link"]
        assert records[-1]["relation"] == "cites"

    def test_the_json_export_is_the_whole_snapshot(self):
        snapshot = evidence_snapshot_fixture()
        assert json.loads(render("evidence.json", snapshot).data.decode()) == snapshot


class TestCanvasGradebook:
    def test_the_second_row_is_the_points_possible_row(self):
        data = render("lms.canvas", cohort_snapshot_fixture()).data.decode("utf-8-sig")
        rows = list(csv.reader(io.StringIO(data)))
        assert rows[0][:5] == ["Student", "ID", "SIS User ID", "SIS Login ID", "Section"]
        assert rows[1][0] == POINTS_POSSIBLE
        assert rows[1][0].strip() == "Points Possible"
        assert rows[1][5] == "100.00"
        assert all(cell == "" for cell in rows[1][1:5])

    def test_one_column_per_assignment_and_one_row_per_learner(self):
        data = render("lms.canvas", cohort_snapshot_fixture()).data.decode("utf-8-sig")
        rows = list(csv.reader(io.StringIO(data)))
        assert rows[0][5] == "Implement an LRU cache"
        assert len(rows) == 5
        assert rows[2][5] == "78.12"

    def test_the_id_column_is_blank_without_a_canvas_id(self):
        rows = list(
            csv.reader(
                io.StringIO(
                    render("lms.canvas", cohort_snapshot_fixture()).data.decode("utf-8-sig")
                )
            )
        )
        by_name = {row[0]: row for row in rows[2:]}
        assert by_name["Ada Lovelace"][1] == "9001"
        assert by_name["زهرا موسوی"][1] == ""
        assert by_name["زهرا موسوی"][3] == "zahra@demo.edu"

    def test_every_field_is_quoted_as_canvas_writes_them(self):
        raw = render("lms.canvas", cohort_snapshot_fixture()).data.decode("utf-8-sig")
        assert raw.startswith('"Student","ID"')
        assert raw.endswith("\r\n")


class TestMoodleGradebook:
    def test_the_header_matches_moodles_import_columns(self):
        rows = list(
            csv.reader(
                io.StringIO(
                    render("lms.moodle", cohort_snapshot_fixture()).data.decode("utf-8-sig")
                )
            )
        )
        assert rows[0] == [
            "First name",
            "Last name",
            "ID number",
            "Email address",
            "Implement an LRU cache",
            "Feedback: Implement an LRU cache",
        ]

    def test_names_are_split_and_feedback_is_a_single_cell(self):
        rows = list(
            csv.DictReader(
                io.StringIO(
                    render("lms.moodle", cohort_snapshot_fixture()).data.decode("utf-8-sig")
                )
            )
        )
        ada = next(row for row in rows if row["Email address"] == "ada@demo.edu")
        assert (ada["First name"], ada["Last name"]) == ("Ada", "Lovelace")
        assert ada["Implement an LRU cache"] == "78.12"
        assert "78.1/100" in ada["Feedback: Implement an LRU cache"]
        assert "\n" not in ada["Feedback: Implement an LRU cache"]


class TestCommonCartridge:
    def test_it_is_a_zip_holding_a_manifest_and_every_report(self):
        data = render("lms.common_cartridge", package_snapshot_fixture()).data
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            assert archive.testzip() is None
            names = archive.namelist()
            assert names[0] == "imsmanifest.xml"
            assert "reports/report-1.html" in names
            assert "زهرا" in archive.read("reports/report-2.html").decode("utf-8")

    def test_the_manifest_declares_common_cartridge_1_3(self):
        data = render("lms.common_cartridge", package_snapshot_fixture()).data
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            manifest = ET.fromstring(archive.read("imsmanifest.xml"))

        namespace = "http://www.imsglobal.org/xsd/imsccv1p3/imscp_v1p1"
        assert manifest.tag == f"{{{namespace}}}manifest"
        assert manifest.get("identifier") == "M_gradellm-lru-cache"
        assert manifest.find(f"{{{namespace}}}metadata/{{{namespace}}}schema").text == (
            "IMS Common Cartridge"
        )
        assert manifest.find(f"{{{namespace}}}metadata/{{{namespace}}}schemaversion").text == (
            "1.3.0"
        )

    def test_every_resource_resolves_to_a_file_in_the_package(self):
        data = render("lms.common_cartridge", package_snapshot_fixture()).data
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = set(archive.namelist())
            manifest = ET.fromstring(archive.read("imsmanifest.xml"))

        namespace = "http://www.imsglobal.org/xsd/imsccv1p3/imscp_v1p1"
        resources = manifest.findall(f".//{{{namespace}}}resource")
        assert len(resources) == 2
        for resource in resources:
            assert resource.get("type") == "webcontent"
            assert resource.get("href") in names
            files = resource.findall(f"{{{namespace}}}file")
            assert [item.get("href") for item in files] == [resource.get("href")]

    def test_the_organization_lists_every_report_under_one_root(self):
        data = render("lms.common_cartridge", package_snapshot_fixture()).data
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            manifest = ET.fromstring(archive.read("imsmanifest.xml"))

        namespace = "http://www.imsglobal.org/xsd/imsccv1p3/imscp_v1p1"
        organization = manifest.find(
            f"{{{namespace}}}organizations/{{{namespace}}}organization"
        )
        assert organization.get("structure") == "rooted-hierarchy"
        root = organization.find(f"{{{namespace}}}item")
        items = root.findall(f"{{{namespace}}}item")
        assert len(items) == 2
        referenced = {item.get("identifierref") for item in items}
        assert referenced == {
            resource.get("identifier")
            for resource in manifest.findall(f".//{{{namespace}}}resource")
        }

    def test_identifiers_are_valid_xml_names(self):
        data = render("lms.common_cartridge", package_snapshot_fixture()).data
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            manifest = ET.fromstring(archive.read("imsmanifest.xml"))
        pattern = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")
        for element in manifest.iter():
            for attribute in ("identifier", "identifierref"):
                value = element.get(attribute)
                if value:
                    assert pattern.match(value), value
