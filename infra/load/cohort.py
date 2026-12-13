from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import os
import struct
import time
import zlib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

import httpx
from reportlab.pdfgen.canvas import Canvas

CRITERIA = {
    "analysis": "Interpretation of daily water use",
    "method": "Reproducible method",
}
KINDS = {
    "summary.pdf": "pdf",
    "method.docx": "document",
    "readings.csv": "dataset",
    "trend.png": "image",
    "README.md": "markdown",
}


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def word_document(text):
    stream = io.BytesIO()
    with ZipFile(stream, "w", ZIP_DEFLATED) as doc:
        doc.writestr(
            "[Content_Types].xml",
            """<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>""",
        )
        doc.writestr(
            "_rels/.rels",
            """<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>""",
        )
        doc.writestr(
            "word/document.xml",
            f"""<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>""",
        )
    return stream.getvalue()


def chart(values):
    width, height = 560, 260
    pixels = [bytearray(b"\xff" * (3 * width)) for _ in range(height)]

    def rectangle(x, y, w, h, color=b"\x1a\x32\x44"):
        for row in pixels[y : y + h]:
            row[x * 3 : (x + w) * 3] = color * w

    rectangle(15, 240, 530, 2)
    segments = [
        (0, 0, 14, 3),
        (11, 0, 3, 13),
        (11, 12, 3, 13),
        (0, 22, 14, 3),
        (0, 12, 3, 13),
        (0, 0, 3, 13),
        (0, 11, 14, 3),
    ]
    for i, value in enumerate(values):
        x = 38 + i * 72
        rectangle(x, 240 - value, 44, value, b"\x16\x80\x79")
        for j, digit in enumerate(str(value)):
            for k, (dx, dy, w, h) in enumerate(segments):
                if (63, 6, 91, 79, 102, 109, 125, 7, 127, 111)[int(digit)] & (1 << k):
                    rectangle(x - 4 + j * 19 + dx, 204 - value + dy, w, h)

    def chunk(kind, data):
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data))
        )

    header = struct.pack(">2I5B", width, height, 8, 2, 0, 0, 0)
    rows = b"".join(b"\0" + row for row in pixels)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


def documents(code, index):
    values = [
        105 + (index * 13 + day * (index + index // 77 + 9)) % 77 for day in range(7)
    ]
    average = sum(values) / len(values)
    peak = values.index(max(values)) + 1
    conclusion = f"Station {code} averaged {average:.1f} litres per day."
    method = (
        f"Station {code}. I read the meter at noon each day for seven days. "
        f"I summed the daily readings to obtain {sum(values)} litres, then divided by seven. "
        "One week cannot establish a seasonal pattern."
    )
    pdf = io.BytesIO()
    page = Canvas(pdf, pagesize=(595, 842), invariant=1)
    page.setTitle(f"Water use at {code}")
    page.setFont("Helvetica-Bold", 20)
    page.drawString(48, 775, "Weekly water consumption")
    page.setFont("Helvetica", 12)
    page.drawString(48, 735, conclusion)
    page.drawString(
        48, 708, f"Day {peak} had the highest reading at {max(values)} litres."
    )
    for day, value in enumerate(values, 1):
        page.drawString(48, 660 - day * 24, f"Day {day}      {value} L")
    page.save()
    return {
        "summary.pdf": ("application/pdf", pdf.getvalue()),
        "method.docx": (
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            word_document(method),
        ),
        "readings.csv": (
            "text/csv",
            (
                "station,day,litres\n"
                + "".join(f"{code},{i},{v}\n" for i, v in enumerate(values, 1))
            ).encode(),
        ),
        "trend.png": ("image/png", chart(values)),
        "README.md": (
            "text/markdown",
            (
                f"# Water use at {code}\n\n{conclusion}\n\n## Files\n"
                "Readings are in readings.csv. Bars in trend.png run from day one to day seven. "
                "The calculation is in method.docx and results are in summary.pdf.\n"
            ).encode(),
        ),
    }


def request(client, method, path, **kwargs):
    for attempt in range(3):
        response = client.request(method, path, **kwargs)
        if response.status_code != 429 or attempt == 2:
            break
        delay = response.headers.get("Retry-After", "2")
        time.sleep(min(60, int(delay)) if delay.isdecimal() else 2)
    if not response.is_success:
        raise RuntimeError(f"{method} {path} returned HTTP {response.status_code}")
    return response


def setup(client, slug):
    caps = request(client, "GET", "capabilities/").json()
    require(
        any(j["available"] and j["name"] == "heuristic" for j in caps["judges"]),
        "Heuristic judge unavailable",
    )
    local_ocr = {p["name"] for p in caps["ocr"] if p["available"]} == {"tesseract"}
    rubric = request(
        client,
        "POST",
        "rubrics/",
        json={
            "slug": slug,
            "title": f"Field report rubric · {slug}",
            "total_points": 100,
            "criteria": [
                {
                    "key": key,
                    "title": title,
                    "description": title,
                    "order": i,
                    "weight": weight,
                    "modality_weights": {"judge": 1.0},
                }
                for i, ((key, title), weight) in enumerate(
                    zip(CRITERIA.items(), (60, 40), strict=True)
                )
            ],
        },
    ).json()
    assignment = request(
        client,
        "POST",
        "assignments/",
        json={
            "slug": slug,
            "title": f"Water consumption study · {slug}",
            "instructions": "Explain seven daily readings, the average, and the strongest limitation.",
            "default_rubric": rubric["id"],
        },
    ).json()
    override = request(
        client,
        "PUT",
        f"configuration/config/assignments/{slug}/",
        json={
            "config": {
                "policy": {"auto_release": False},
                "judges": {"panel": ["heuristic"]},
                "sandbox": {"provider": "none"},
            },
            "reason": "Synthetic document grading with manual release only",
        },
    ).json()
    require(
        override["payload"]["policy"]["auto_release"] is False,
        "Manual release not confirmed",
    )
    return assignment["id"], rubric["id"], local_ocr


def evidence(client, run_id, local_ocr):
    rows = []
    for page in range(1, 11):
        response = request(
            client,
            "GET",
            f"runs/{run_id}/evidence/",
            params={"page": page, "page_size": 100},
        ).json()
        if isinstance(response, list):
            rows = response
            break
        rows.extend(response["results"])
        if not response.get("next"):
            break
    by_file = {(r["asset_path"], r["key"]): r["value"] for r in rows}
    for path, key, minimum in [
        ("summary.pdf", "pdf.page_count", 1),
        ("method.docx", "doc.word_count", 20),
        ("readings.csv", "data.rows", 7),
        ("README.md", "md.heading_count", 2),
    ]:
        require(
            by_file.get((path, key), {}).get("value", 0) >= minimum,
            f"{run_id} lacks {path} evidence {key}",
        )
    require(
        ("summary.pdf", "pdf.has_text_layer") in by_file, f"{run_id} PDF lacks text"
    )
    for criterion in CRITERIA:
        require(
            any(r["key"] == f"judge.{criterion}.consensus" for r in rows),
            f"{run_id} lacks {criterion} judgment",
        )
        require(
            any(
                r["key"] == f"judge.{criterion}" and r["judge"] == "heuristic-v1"
                for r in rows
            ),
            f"{run_id} lacks heuristic evidence for {criterion}",
        )
    image = {r["key"] for r in rows if r["asset_path"] == "trend.png"}
    if local_ocr:
        require(image & {"ocr.text", "ocr.no_text"}, f"{run_id} lacks PNG OCR result")
    return len(rows), "ocr.text" in image


def grade(client, slug, assignment, rubric, local_ocr, index, timeout):
    code = f"{slug}-{index:03d}"
    email = f"{code}@example.invalid"
    docs = documents(code, index)
    submitted = request(
        client,
        "POST",
        "submissions/",
        data={
            "assignment": slug,
            "auto_evaluate": "false",
            "learner_email": email,
            "learner_name": f"Field researcher {index:03d} · {slug}",
            "external_learner_id": code,
            "external_ref": code,
        },
        files=[("files", (name, data, mime)) for name, (mime, data) in docs.items()],
    ).json()["submission"]
    require(
        submitted["assignment"] == assignment
        and submitted["learner"]["email"] == email,
        f"{code} identity mismatch",
    )
    require(
        submitted["asset_count"] == len(docs)
        and {a["path"] for a in submitted["assets"]} == docs.keys(),
        f"{code} file set mismatch",
    )
    for asset in submitted["assets"]:
        name = asset["path"]
        data = docs[name][1]
        require(
            asset["kind"] == KINDS[name]
            and asset["size_bytes"] == len(data)
            and asset["content_hash"] == hashlib.sha256(data).hexdigest(),
            f"{code} invalid {name}",
        )
    workers = [
        "doc.statistics",
        "doc.markdown",
        "doc.pdf",
        "data.profile",
        "structure.inspect",
        "judge.panel",
    ]
    if local_ocr:
        workers.append("media.ocr")
    run = request(
        client,
        "POST",
        "runs/",
        json={
            "submission": submitted["id"],
            "rubric": rubric,
            "grading_request_id": str(uuid4()),
            "options": {
                "judges": ["heuristic"],
                "workers": workers,
                "no_cache": True,
                "worker_config": {
                    "media.ocr": {"ocr_provider": "tesseract", "language": "en"}
                },
            },
        },
    ).json()["run"]
    rid = run["id"]
    deadline = time.monotonic() + timeout
    while run["status"] not in {"completed", "needs_review", "failed", "cancelled"}:
        require(time.monotonic() < deadline, f"{code} grading timeout {rid}")
        time.sleep(1)
        run = request(client, "GET", f"runs/{rid}/").json()
    require(
        run["status"] in {"completed", "needs_review"}, f"{code} {rid} {run['status']}"
    )
    require(
        run["submission"] == submitted["id"] and run["rubric"] == rubric,
        f"{code} run mismatch",
    )
    require(
        run["options"]["judges"] == ["heuristic"] and float(run["total_cost_usd"]) == 0,
        f"{code} unexpected judge",
    )
    scores = {s["criterion_key"]: s["points"] for s in run["criterion_scores"]}
    marks = run["grade"]
    require(
        marks and not marks["released_at"] and scores.keys() == CRITERIA.keys(),
        f"{code} missing grade",
    )
    require(
        0 <= marks["total_points"] <= marks["max_points"] == 100,
        f"{code} invalid points",
    )
    count, recognized = evidence(client, rid, local_ocr)
    report = request(client, "GET", f"runs/{rid}/report/").json()
    require(
        report["body"] and report["summary"] and not report["released_at"],
        f"{code} report missing or public",
    )
    return {
        "email": email,
        "learner": submitted["learner"]["id"],
        "submission": submitted["id"],
        "run": rid,
        "score": marks["total_points"],
        "criteria": scores,
        "evidence": count,
        "recognized": recognized,
        "status": run["status"],
    }


def exports(client, slug, outcomes):
    def download(dataset, fmt):
        return request(
            client,
            "GET",
            f"exports/transfer/{dataset}/{fmt}/",
            params={"assignment": slug},
        )

    reports = download("reports", "json").json()
    grades = list(
        csv.DictReader(
            io.StringIO(download("grades", "csv").content.decode("utf-8-sig"))
        )
    )
    pdf = download("reports", "pdf").content
    require(pdf.startswith(b"%PDF-") and b"%%EOF" in pdf[-128:], "Invalid PDF report")
    expected = {r["run"]: r for r in outcomes}
    require(len(reports) == len(expected) == len(outcomes), "Wrong report count")
    require({row["run_id"] for row in reports} == expected.keys(), "Missing report")
    for row in reports:
        match = expected[row["run_id"]]
        require(
            row["assignment"] == slug
            and row["learner_email"] == match["email"]
            and not row["released_at"]
            and math.isclose(row["total_points"], match["score"]),
            "Report mismatch",
        )
    require(len(grades) == len(expected) * len(CRITERIA), "Wrong CSV count")
    seen = set()
    for row in grades:
        match = expected[row["run_id"]]
        key = row["criterion"]
        require(
            row["learner_email"] == match["email"]
            and row["assignment"] == slug
            and math.isclose(float(row["points"]), match["criteria"][key]),
            "CSV grade mismatch",
        )
        seen.add((row["run_id"], key))
    require(len(seen) == len(grades), "Duplicate CSV grade")
    return {
        "json_reports": len(reports),
        "csv_grades": len(grades),
        "pdf_bytes": len(pdf),
    }


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Grade five real documents per synthetic learner in a disposable GradeLLM tenant.\n"
            "\n"
            "    python infra/load/cohort.py --count 100 --concurrency 4\n"
            "    python infra/load/cohort.py --count 10 --origin http://127.0.0.1:3100\n"
            "\n"
            "Supply GRADELLM_E2E_KEY and optionally GRADELLM_E2E_TENANT (default demo).\n"
            "Uses one administrative API identity and distinct learner records. Keeps the\n"
            "assignment, submissions and unreleased reports for inspection. No model keys,\n"
            "code execution, student accounts or workspace-wide configuration changes.\n"
        )
    )
    parser.add_argument("--count", type=int, default=10)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument(
        "--origin", default=os.getenv("GRADELLM_E2E_ORIGIN", "http://127.0.0.1:8000")
    )
    parser.add_argument("--timeout", type=int, default=240, help="Seconds per run")
    args = parser.parse_args()
    if (
        not 1 <= args.count <= 100
        or not 1 <= args.concurrency <= 8
        or not 1 <= args.timeout <= 1800
    ):
        parser.error(
            "Use 1–100 learners, 1–8 concurrent requests and a 1–1800 second timeout"
        )
    origin = urlsplit(args.origin)
    if (
        origin.scheme not in ("http", "https")
        or origin.hostname not in {"localhost", "127.0.0.1", "::1"}
        or origin.username
        or origin.path.strip("/")
        or origin.query
        or origin.fragment
    ):
        parser.error("Use the loopback origin of the isolated API or Docker console")
    key = os.getenv("GRADELLM_E2E_KEY")
    if not key:
        parser.error("Set GRADELLM_E2E_KEY for the disposable tenant")
    tenant = os.getenv("GRADELLM_E2E_TENANT", "demo")
    headers = {"Authorization": f"Bearer {key}", "X-Tenant": tenant}
    slug = "field-study-" + uuid4().hex[:10]
    start = time.monotonic()
    with httpx.Client(
        base_url=args.origin.rstrip("/") + "/api/v1/",
        headers=headers,
        timeout=90,
        trust_env=False,
        follow_redirects=False,
    ) as client:
        assignment, rubric, local_ocr = setup(client, slug)
        print(
            json.dumps(
                {
                    "assignment": slug,
                    "id": assignment,
                    "rubric": rubric,
                    "local_ocr": local_ocr,
                }
            ),
            flush=True,
        )
        with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
            jobs = [
                pool.submit(
                    grade, client, slug, assignment, rubric, local_ocr, i, args.timeout
                )
                for i in range(1, args.count + 1)
            ]
            try:
                results = []
                for job in jobs:
                    results.append(job.result())
                    if len(results) % 10 == 0:
                        print(json.dumps({"verified": len(results)}), flush=True)
            except BaseException:
                for job in jobs:
                    job.cancel()
                raise
        for field in ("learner", "submission", "run"):
            require(
                len({r[field] for r in results}) == args.count, f"Duplicated {field}"
            )
        output = exports(client, slug, results)
    print(
        json.dumps(
            {
                "assignment": slug,
                "learners": args.count,
                "files": args.count * len(KINDS),
                "status": dict(Counter(r["status"] for r in results)),
                "example_run": results[0]["run"],
                "evidence": sum(r["evidence"] for r in results),
                "png_ocr_recognized": sum(r["recognized"] for r in results),
                "elapsed_s": round(time.monotonic() - start, 2),
                **output,
            }
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
