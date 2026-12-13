from __future__ import annotations

import pytest
from rest_framework.test import APIClient

from gradellm.tenancy.services import issue_api_key

pytestmark = pytest.mark.django_db

README = """\
# LRU Cache

An ordered dict keeps insertion order; `move_to_end` promotes a key on read,
so eviction is always `popitem(last=False)`.
"""


@pytest.fixture
def api(tenant):
    _, raw = issue_api_key(tenant=tenant, name="judge-caller", scopes=["*"])
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {raw}")
    return client


@pytest.fixture(autouse=True)
def deterministic_panel(settings):
    settings.GRADELLM = {**settings.GRADELLM, "DEFAULT_JUDGES": ["heuristic"]}


def _body(**extra):
    return {
        "criterion": "Is the design explained well enough for a new contributor?",
        "text": README,
        "max_score": 25,
        **extra,
    }


def test_anything_can_be_judged_without_setting_up_a_rubric(api):
    response = api.post("/api/v1/judge/", _body(), format="json")

    assert response.status_code == 200, response.content
    body = response.json()
    assert 0 <= body["score"] <= 25
    assert body["max_score"] == 25
    assert body["verdicts"], "a judgement with no verdict behind it is not one"


def test_the_verdict_carries_its_reasoning(api):
    body = api.post("/api/v1/judge/", _body(), format="json").json()

    verdict = body["verdicts"][0]
    assert verdict["reasoning"].strip()
    assert verdict["judge"]
    assert 0 <= verdict["confidence"] <= 1


def test_the_panel_reports_what_it_actually_used(api):
    body = api.post(
        "/api/v1/judge/", _body(judges=["heuristic", "does-not-exist"]), format="json"
    ).json()

    assert body["panel"]["used"] == ["heuristic"]
    assert "does-not-exist" in body["panel"]["unavailable"]


def test_unavailable_online_panel_never_substitutes_a_local_score(api):
    response = api.post("/api/v1/judge/", _body(judges=["missing-model"]), format="json")
    assert response.status_code == 400
    assert "No requested judge" in str(response.json())
    assert "score" not in response.json()


def test_workspace_catalogue_and_grading_share_defaults_and_limits(api, tenant, monkeypatch):
    from gradellm.configuration.services import save_configuration

    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    save_configuration(tenant, {"judges": {"panel": ["or-nemotron-free"], "max_panel_size": 1}})
    catalogue = api.get("/api/v1/judges/").json()
    assert catalogue["default_judges"] == ["or-nemotron-free"]
    assert catalogue["max_panel_size"] == 1
    response = api.post("/api/v1/judge/", _body(), format="json")
    assert response.status_code == 400
    assert "No requested judge" in str(response.json())
    too_many = _body(judges=["or-nemotron-free", "or-ling-free"])
    response = api.post("/api/v1/judge/", too_many, format="json")
    assert response.status_code == 400
    assert "at most 1" in str(response.json())


def test_repeated_judges_are_rejected_before_any_model_call(api):
    body = _body(judges=["or-nemotron-free"] * 2)
    response = api.post("/api/v1/judge/", body, format="json")
    assert response.status_code == 400
    assert "only once" in str(response.json())


def test_several_pieces_of_content_can_be_judged_together(api):
    response = api.post(
        "/api/v1/judge/",
        {
            "criterion": "Do the tests actually exercise the implementation?",
            "content": [
                {"path": "lru.py", "language": "python", "content": "class LRU:\n    pass\n"},
                {
                    "path": "test_lru.py",
                    "language": "python",
                    "content": "def test_it():\n    assert True\n",
                },
            ],
        },
        format="json",
    )

    assert response.status_code == 200, response.content


def test_verified_facts_are_passed_to_the_judge(api):
    response = api.post(
        "/api/v1/judge/",
        _body(
            facts=[
                {
                    "key": "rule.licence_present",
                    "summary": "No licence file was found",
                    "value": False,
                }
            ]
        ),
        format="json",
    )

    assert response.status_code == 200, response.content


def test_content_is_required(api):
    response = api.post("/api/v1/judge/", {"criterion": "Is this any good?"}, format="json")

    assert response.status_code == 400
    assert "content" in response.json()


def test_a_criterion_is_required(api):
    assert api.post("/api/v1/judge/", {"text": "x"}, format="json").status_code == 400


def test_content_beyond_the_ceiling_is_refused_rather_than_truncated(api):
    response = api.post("/api/v1/judge/", _body(text="x" * 250_000), format="json")

    assert response.status_code == 400
    assert "ceiling" in response.content.decode()


def test_too_many_excerpts_are_refused(api):
    response = api.post(
        "/api/v1/judge/",
        {
            "criterion": "Is this any good?",
            "content": [{"path": f"f{i}.py", "content": "x"} for i in range(60)],
        },
        format="json",
    )

    assert response.status_code == 400


def test_judging_needs_more_than_read_access(api, tenant):
    from django.contrib.auth import get_user_model

    from gradellm.tenancy.models import Membership, Role

    user = get_user_model().objects.create_user(username="viewer", password="x" * 20)
    Membership.objects.create(tenant=tenant, user=user, role=Role.VIEWER)
    client = APIClient()
    client.force_authenticate(user=user)
    client.credentials(HTTP_X_TENANT=tenant.slug)

    assert client.post("/api/v1/judge/", _body(), format="json").status_code == 403


def test_a_stranger_cannot_judge_anything(api):
    assert APIClient().post("/api/v1/judge/", _body(), format="json").status_code == 401


def test_the_catalogue_says_which_judges_can_actually_run(api):
    body = api.get("/api/v1/judges/").json()

    by_name = {entry["name"]: entry for entry in body["judges"]}
    assert "heuristic" in by_name
    assert by_name["heuristic"]["available"] is True
    assert by_name["heuristic"]["deterministic"] is True
    assert all("reason" in entry for entry in body["judges"])


def test_spend_is_attributed_to_the_tenant_even_without_a_run(tenant):
    from gradellm.spend.meter import SpendMeter

    meter = SpendMeter.for_tenant(tenant)

    assert meter.tenant == tenant
    assert meter.run is None
    assert meter.guard("heuristic").allowed is True


def workbook_bytes() -> bytes:
    import io

    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "Budget"
    sheet["A1"] = "item"
    sheet["B1"] = "cost"
    for row in range(2, 6):
        sheet[f"A{row}"] = f"item {row - 1}"
        sheet[f"B{row}"] = f"=10*{row}"
    sheet["B4"] = 999
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def encode(data: bytes) -> str:
    import base64

    return base64.b64encode(data).decode()


class TestJudgingFiles:
    def test_a_workbook_is_read_before_it_is_judged(self, api):
        response = api.post(
            "/api/v1/judge/",
            {
                "criterion": "Is this budget put together carefully?",
                "files": [{"path": "budget.xlsx", "content_base64": encode(workbook_bytes())}],
                "judges": ["heuristic"],
            },
            format="json",
        )

        assert response.status_code == 200, response.data
        read = response.data["read"][0]
        assert read["kind"] == "spreadsheet"
        assert "sheet.inspect" in read["workers"]
        assert read["facts"] > 0

    def test_a_file_that_is_not_what_it_claims_is_still_read(self, api):
        response = api.post(
            "/api/v1/judge/",
            {
                "criterion": "Is this what it says it is?",
                "files": [{"path": "notes.csv", "content_base64": encode(b"a,b\n1,2\n3,4\n")}],
                "judges": ["heuristic"],
            },
            format="json",
        )

        assert response.status_code == 200, response.data
        assert response.data["read"][0]["kind"] == "dataset"
        assert "data.profile" in response.data["read"][0]["workers"]

    def test_a_call_with_nothing_at_all_is_refused(self, api):
        response = api.post("/api/v1/judge/", {"criterion": "Is this good?"}, format="json")
        assert response.status_code == 400
        assert "files" in str(response.data)

    def test_bad_base64_names_the_file(self, api):
        response = api.post(
            "/api/v1/judge/",
            {
                "criterion": "Is this good?",
                "files": [{"path": "broken.png", "content_base64": "not base64!!"}],
            },
            format="json",
        )
        assert response.status_code == 400
        assert "broken.png" in str(response.data)

    def test_an_empty_file_is_refused_rather_than_judged_as_nothing(self, api):
        response = api.post(
            "/api/v1/judge/",
            {
                "criterion": "Is this good?",
                "files": [{"path": "empty.txt", "content_base64": ""}],
            },
            format="json",
        )
        assert response.status_code == 400

    def test_more_than_eight_files_is_refused(self, api):
        response = api.post(
            "/api/v1/judge/",
            {
                "criterion": "Is this good?",
                "files": [
                    {"path": f"f{index}.txt", "content_base64": encode(b"x")}
                    for index in range(9)
                ],
            },
            format="json",
        )
        assert response.status_code == 400
        assert "at most 8" in str(response.data)

    def test_the_facts_a_worker_found_reach_the_panel(self, api, monkeypatch):
        seen = {}

        from gradellm.judges import adhoc

        original = adhoc.judge

        def capture(request, **kwargs):
            seen["facts"] = list(request.facts)
            return original(request, **kwargs)

        monkeypatch.setattr(adhoc, "judge", capture)

        api.post(
            "/api/v1/judge/",
            {
                "criterion": "Is this budget put together carefully?",
                "files": [{"path": "budget.xlsx", "content_base64": encode(workbook_bytes())}],
                "judges": ["heuristic"],
            },
            format="json",
        )

        keys = {fact["key"] for fact in seen["facts"]}
        assert "sheet.hard_coded_in_formula_column" in keys


class TestInspecting:
    def test_a_workbook_is_read_and_its_findings_returned(self, api):
        response = api.post(
            "/api/v1/inspect/",
            {"files": [{"path": "budget.xlsx", "content_base64": encode(workbook_bytes())}]},
            format="json",
        )

        assert response.status_code == 200, response.data
        reading = response.data["read"][0]
        assert reading["kind"] == "spreadsheet"
        assert reading["workers"] == ["sheet.inspect"]

        keys = {finding["key"] for finding in reading["findings"]}
        assert "sheet.formula_cells" in keys
        assert "sheet.hard_coded_in_formula_column" in keys

    def test_inspecting_never_asks_a_model_anything(self, api):
        response = api.post(
            "/api/v1/inspect/",
            {"files": [{"path": "notes.md", "content_base64": encode(b"# Title\n\nBody.\n")}]},
            format="json",
        )

        assert response.status_code == 200
        assert "score" not in response.data
        assert "verdicts" not in response.data

    def test_a_text_file_comes_back_with_an_excerpt(self, api):
        response = api.post(
            "/api/v1/inspect/",
            {"files": [{"path": "main.py", "content_base64": encode(b"x = 1\n")}]},
            format="json",
        )

        assert response.data["read"][0]["excerpt"] == "x = 1\n"

    def test_reading_needs_no_more_than_read_access(self, tenant):
        from django.contrib.auth import get_user_model
        from rest_framework.test import APIClient

        from gradellm.tenancy.models import Membership, Role

        user = get_user_model().objects.create_user(
            username="inspect-viewer", password="x" * 20
        )
        Membership.objects.create(tenant=tenant, user=user, role=Role.VIEWER)

        client = APIClient()
        client.force_authenticate(user=user)
        client.credentials(HTTP_X_TENANT=tenant.slug)

        response = client.post(
            "/api/v1/inspect/",
            {"files": [{"path": "a.py", "content_base64": encode(b"x = 1\n")}]},
            format="json",
        )
        assert response.status_code == 200

    def test_no_files_is_refused(self, api):
        assert api.post("/api/v1/inspect/", {"files": []}, format="json").status_code == 400


def _upload(path, payload):
    return {"path": path, "content_base64": encode(payload)}


def _pdf(text):
    import io

    from reportlab.pdfgen.canvas import Canvas

    buffer = io.BytesIO()
    canvas = Canvas(buffer)
    if text:
        canvas.drawString(20, 700, text)
    canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def test_pdf_statistics_use_the_extracted_document(api):
    files = [_upload("report.pdf", _pdf("Three readable words"))]
    response = api.post("/api/v1/inspect/", {"files": files}, format="json")
    assert response.status_code == 200
    reading = response.json()["read"][0]
    assert reading["excerpt"] == "Three readable words"
    facts = {fact["key"]: fact["value"] for fact in reading["findings"]}
    assert facts["doc.word_count"]["value"] == 3
    assert "doc.empty" not in facts
    assert not reading["error"]


@pytest.mark.parametrize(
    ("path", "member"),
    [("essay.docx", "word/document.xml"), ("essay.odt", "content.xml")],
)
def test_document_content_and_code_reach_the_panel(api, monkeypatch, path, member):
    import io
    import zipfile

    from gradellm.judges import adhoc

    document = io.BytesIO()
    with zipfile.ZipFile(document, "w") as archive:
        archive.writestr(member, "<root><p>Article body</p></root>")
    files = [_upload(path, document.getvalue()), _upload("main.py", b"raise SystemExit()")]
    seen = []
    original = adhoc.judge

    def capture(request, **kwargs):
        seen.extend(request.excerpts)
        return original(request, **kwargs)

    monkeypatch.setattr(adhoc, "judge", capture)
    response = api.post("/api/v1/judge/", _body(text="", files=files), format="json")
    assert response.status_code == 200, response.data
    assert seen[0]["content"] == "Article body"
    assert seen[1]["language"] == "python"
    assert seen[1]["content"] == "raise SystemExit()"


@pytest.mark.parametrize(
    ("path", "payload", "guidance"),
    [
        ("old.doc", b"old format", "DOCX"),
        ("old.xls", b"old format", "XLSX"),
        ("old.ppt", b"old format", "PPTX"),
        ("broken.docx", b"not a document", "damage"),
        ("broken.pdf", b"%PDF-corrupted", "damage"),
        ("broken.png", b"not an image", "image"),
        ("empty.txt", b"   ", "text"),
        ("scan.pdf", None, "OCR"),
    ],
)
def test_unreadable_files_are_identified_even_with_other_valid_content(
    api, path, payload, guidance
):
    files = [_upload(path, payload or _pdf(""))]
    preview = api.post("/api/v1/inspect/", {"files": files}, format="json")
    assert guidance in preview.json()["read"][0]["error"]
    response = api.post("/api/v1/judge/", _body(files=files), format="json")
    assert response.status_code == 400
    assert path in str(response.data)
    assert guidance in str(response.data)


def test_image_inspection_reports_dimensions_without_claiming_visual_review(api):
    import io

    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (40, 12)).save(buffer, "PNG")
    files = [_upload("diagram.png", buffer.getvalue())]
    response = api.post("/api/v1/inspect/", {"files": files}, format="json")
    reading = response.json()["read"][0]
    fact = reading["findings"][0]
    assert fact["key"] == "image.dimensions"
    assert (fact["value"]["width"], fact["value"]["height"]) == (40, 12)
    assert "multimedia" in reading["warnings"][0]


def _scan(path="scan.png"):
    import io

    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (40, 12), "white").save(buffer, "PNG")
    return _upload(path, buffer.getvalue())


@pytest.fixture
def local_ocr(monkeypatch):
    from unittest.mock import Mock

    from gradellm.media.base import OcrResult, ocr_registry

    engine = ocr_registry.get("tesseract")
    monkeypatch.setattr(engine, "is_available", lambda: True)
    recognise = Mock(return_value=OcrResult(provider="tesseract", text="Visit count 120"))
    monkeypatch.setattr(engine, "recognise", recognise)
    return recognise


def test_ocr_gives_the_offline_panel_only_the_extracted_text(api, local_ocr, monkeypatch):
    from gradellm.judges import adhoc

    original = adhoc.judge
    seen = []

    def capture(request, **kwargs):
        seen.append(request)
        return original(request, **kwargs)

    monkeypatch.setattr(adhoc, "judge", capture)
    response = api.post(
        "/api/v1/judge/",
        _body(text="", files=[_scan()], image_mode="ocr", ocr_language="eng+fas"),
        format="json",
    )
    assert response.status_code == 200, response.data
    assert response.json()["panel"]["used"] == ["heuristic"]
    assert not seen[0].media and not seen[0].facts
    assert len(seen[0].excerpts) == 1
    assert seen[0].excerpts[0]["content"] == "Visit count 120"
    local_ocr.assert_called_once()
    options = local_ocr.call_args.kwargs
    assert options["text_only"] is True
    assert options["language"] == "eng+fas"
    assert 0 < options["timeout_s"] <= 20
    reading = response.json()["read"][0]
    assert reading["media_mode"] == "ocr"
    assert reading["ocr_language"] == "eng+fas"
    assert "media.ocr" in reading["workers"]
    assert reading["included_facts"] == 0
    assert "excerpt" not in reading


@pytest.mark.parametrize("language", [None, "eng", "fas", "ara", "eng+ara", "eng+fas"])
def test_ocr_preview_uses_the_requested_language(api, local_ocr, language):
    payload = {"files": [_scan()], "image_mode": "ocr"}
    if language:
        payload["ocr_language"] = language
    response = api.post("/api/v1/inspect/", payload, format="json")
    assert response.status_code == 200, response.data
    reading = response.json()["read"][0]
    assert reading["excerpt"] == "Visit count 120"
    assert reading["findings"][0]["key"] == "image.dimensions"
    assert reading["media_mode"] == "ocr"
    assert reading["ocr_language"] == (language or "eng")
    assert local_ocr.call_args.kwargs["language"] == (language or "eng")


def test_default_image_handling_never_silently_transcribes(api, local_ocr):
    response = api.post("/api/v1/judge/", _body(files=[_scan()]), format="json")
    assert response.status_code == 400
    assert "multimedia" in str(response.data)
    local_ocr.assert_not_called()


@pytest.mark.parametrize("route", ["judge", "inspect"])
def test_ocr_options_are_allowlisted_before_reading_files(api, local_ocr, route):
    response = api.post(
        f"/api/v1/{route}/",
        _body(files=[_scan()], image_mode="auto", ocr_language="unknown"),
        format="json",
    )
    assert response.status_code == 400
    assert {"image_mode", "ocr_language"} <= response.json().keys()
    local_ocr.assert_not_called()


def test_no_ocr_provider_never_falls_back_to_vision(api, local_ocr, monkeypatch):
    from gradellm.media.base import ocr_registry

    monkeypatch.setattr(ocr_registry.get("tesseract"), "is_available", lambda: False)
    response = api.post(
        "/api/v1/judge/", _body(files=[_scan()], image_mode="ocr"), format="json"
    )
    assert response.status_code == 400
    assert "Tesseract" in str(response.data["files"])
    local_ocr.assert_not_called()


@pytest.mark.parametrize("route", ["judge", "inspect"])
def test_blank_ocr_is_not_accepted_with_other_content(api, local_ocr, route):
    local_ocr.return_value.text = "  "
    response = api.post(
        f"/api/v1/{route}/", _body(files=[_scan()], image_mode="ocr"), format="json"
    )
    assert response.status_code == 400
    assert "scan.png" in str(response.data["files"])
    assert "no readable text" in str(response.data["files"])


@pytest.mark.parametrize(
    ("limit", "ceiling"),
    [("MAX_OCR_SIDE", 30), ("MAX_OCR_PIXELS", 400), ("MAX_OCR_TOTAL_PIXELS", 600)],
)
def test_ocr_checks_all_image_sizes_before_any_ocr(api, local_ocr, monkeypatch, limit, ceiling):
    from gradellm.judges import inspect

    monkeypatch.setattr(inspect, limit, ceiling)
    response = api.post(
        "/api/v1/judge/",
        _body(files=[_scan(), _scan("second.png")], image_mode="ocr"),
        format="json",
    )
    assert response.status_code == 400
    assert "megapixels" in str(response.data["files"])
    local_ocr.assert_not_called()


def test_ocr_deadline_spans_the_whole_upload(api, local_ocr, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from gradellm.judges import inspect

    clock = SimpleNamespace(monotonic=Mock(side_effect=[0, 2, 19, 21]))
    monkeypatch.setattr(inspect, "time", clock)
    response = api.post(
        "/api/v1/inspect/",
        {"files": [_scan(), _scan("second.png")], "image_mode": "ocr"},
        format="json",
    )
    assert response.status_code == 400
    assert "timed out" in str(response.data["files"])
    local_ocr.assert_called_once()
    assert local_ocr.call_args.kwargs["timeout_s"] == 18


def test_ocr_rejects_animated_images_before_transcribing_a_single_frame(api, local_ocr):
    import io

    from PIL import Image

    stream = io.BytesIO()
    Image.new("RGB", (20, 16), "white").save(
        stream,
        "GIF",
        save_all=True,
        append_images=[Image.new("RGB", (20, 16), "black")],
        duration=100,
    )
    response = api.post(
        "/api/v1/judge/",
        _body(files=[_upload("scan.gif", stream.getvalue())], image_mode="ocr"),
        format="json",
    )
    assert response.status_code == 400
    assert "still image" in str(response.data["files"])
    local_ocr.assert_not_called()


def test_ocr_bilingual_partial_success_is_refused(monkeypatch):
    import subprocess

    from gradellm.core.exceptions import ConfigurationError
    from gradellm.media.providers.ocr import TesseractOcr

    def run(command, **kwargs):
        assert command[command.index("-l") + 1] == "eng+fas"
        assert "tsv" not in command
        assert kwargs["timeout"] == 5
        assert kwargs["env"]["OMP_THREAD_LIMIT"] == "1"
        return subprocess.CompletedProcess(
            command, 0, stdout=b"partial", stderr=b"Failed loading language 'fas'. private path"
        )

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(ConfigurationError, match=r"eng\+fas") as error:
        TesseractOcr().recognise(b"page", language="eng+fas", text_only=True, timeout_s=5)
    assert "private path" not in str(error.value)


def test_notebook_uses_sources_without_embedding_output_in_the_excerpt(api):
    payload = b'{"cells":[{"cell_type":"code","source":["x = 1\\n", "y = 2"],"outputs":[{"data":{"image/png":"ignored"}}]}]}'
    files = [_upload("analysis.ipynb", payload)]
    preview = api.post("/api/v1/inspect/", {"files": files}, format="json")
    reading = preview.json()["read"][0]
    assert "x = 1" in reading["excerpt"]
    assert "ignored" not in reading["excerpt"]
    facts = {fact["key"]: fact["value"] for fact in reading["findings"]}
    assert facts["code.lines_total"]["value"] == 2
    assert facts["nb.figure_count"]["value"] == 1


def test_multi_byte_excerpt_cap_reports_the_actual_number_of_bytes(api):
    files = [_upload("notes.txt", ("متن " * 10000).encode())]
    response = api.post("/api/v1/inspect/", {"files": files}, format="json")
    reading = response.json()["read"][0]
    assert reading["excerpt_truncated"]
    assert 59_998 <= reading["excerpt_bytes"] <= 60_000
    assert "\ufffd" not in reading["excerpt"]
