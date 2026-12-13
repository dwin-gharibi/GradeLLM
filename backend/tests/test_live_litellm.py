import base64
import io
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from PIL import Image, ImageDraw

pytestmark = pytest.mark.live


@pytest.fixture
def deployed_api():
    if os.getenv("GRADELLM_LIVE_TESTS") != "1" or not os.getenv("GRADELLM_LIVE_BASE_URL"):
        pytest.skip("set GRADELLM_LIVE_TESTS and GRADELLM_LIVE_BASE_URL for a deployed stack")
    api_key = os.getenv("GRADELLM_E2E_KEY")
    if not api_key:
        pytest.skip("set GRADELLM_E2E_KEY for a disposable grading tenant")
    with httpx.Client(
        base_url=os.environ["GRADELLM_LIVE_BASE_URL"].rstrip("/") + "/api/v1/",
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=150,
        limits=httpx.Limits(keepalive_expiry=1),
    ) as client:
        yield client


def test_native_image_receives_an_evidence_based_verdict(deployed_api):
    image = Image.new("RGB", (200, 150), "white")
    ImageDraw.Draw(image).rectangle((30, 35, 170, 115), fill="red")
    encoded = io.BytesIO()
    image.save(encoded, "PNG")
    response = deployed_api.post(
        "judge/",
        json={
            "criterion": "Award 10 for a red rectangle on white, otherwise 0. Describe what is visible.",
            "judges": ["litellm"],
            "files": [
                {
                    "path": "submission.png",
                    "content_base64": base64.b64encode(encoded.getvalue()).decode(),
                }
            ],
        },
    )
    response.raise_for_status()
    result = response.json()
    assert result["score"] == 10 and "red" in result["verdicts"][0]["reasoning"].lower()
    assert result["read"][0]["media_mode"] == "native"


def test_queued_software_design_grade_uses_proxy_and_sandbox(deployed_api):
    if prior_run := os.getenv("GRADELLM_LIVE_RUN_ID"):
        verify_software_grade(deployed_api, str(uuid.UUID(prior_run)))
        return
    slug = "qa-" + uuid.uuid4().hex[:12]

    def create(resource, data):
        response = deployed_api.post(resource, json=data)
        response.raise_for_status()
        return response.json()

    rubric = create(
        "rubrics/",
        {
            "title": "Queue design QA",
            "slug": slug,
            "criteria": [
                {
                    "key": "design",
                    "title": "Idempotent delivery",
                    "description": "Inspect the implementation and execute its test. Score whether redelivery preserves the original result. Cite source and execution evidence.",
                    "weight": 100,
                    "modality_weights": {"judge": 1},
                    "checks": [
                        {
                            "key": "agent",
                            "title": "Investigate the code",
                            "check_type": "judge",
                            "config": {"worker": "agent.langgraph", "langgraph": True},
                        },
                        {
                            "key": "panel",
                            "title": "Review the design",
                            "check_type": "judge",
                            "config": {"worker": "judge.panel"},
                        },
                    ],
                }
            ],
        },
    )
    create(
        "assignments/",
        {"slug": slug, "title": "Queue design QA", "default_rubric": rubric["id"]},
    )
    submission = create(
        "submissions/",
        {
            "assignment": slug,
            "auto_evaluate": False,
            "files": [
                {
                    "path": "queue_store.py",
                    "content": "def submit(jobs, key, value):\n    return jobs.setdefault(key, value)\n",
                },
                {
                    "path": "test_queue_store.py",
                    "content": "import unittest\nfrom queue_store import submit\nclass QueueTest(unittest.TestCase):\n    def test_duplicate(self):\n        jobs = {}\n        submit(jobs,'id','first')\n        self.assertEqual(submit(jobs,'id','second'),'first')\n",
                },
            ],
        },
    )
    run = create(
        "runs/",
        {
            "submission": submission["submission"]["id"],
            "options": {"judges": ["litellm", "litellm-text"], "cache_salt": slug},
        },
    )
    verify_software_grade(deployed_api, run["run"]["id"])


def wait_for_grade(deployed_api, run_id):
    path = f"runs/{run_id}/"
    detail = {}
    deadline = time.monotonic() + 20 * 60
    while time.monotonic() < deadline:
        try:
            response = deployed_api.get(path)
        except httpx.TransportError:
            time.sleep(3)
            continue
        response.raise_for_status()
        detail = response.json()
        if detail["status"] in {"completed", "needs_review", "failed", "cancelled"}:
            break
        time.sleep(3)
    assert (
        detail.get("status") in {"completed", "needs_review"} and detail["grade"]
    ), detail.get("status")
    return detail


def run_evidence(deployed_api, run_id):
    evidence = deployed_api.get(f"runs/{run_id}/evidence/", params={"page_size": 200})
    evidence.raise_for_status()
    return evidence.json()["results"]


def verify_software_grade(deployed_api, run_id):
    wait_for_grade(deployed_api, run_id)
    rows = run_evidence(deployed_api, run_id)
    transcripts = [
        row["artifacts"] for row in rows if row["key"].startswith("agent.transcript.")
    ]
    assert any(t.get("sandbox") == "docker" and t.get("transcript") for t in transcripts)
    output = next(row["artifacts"] for row in rows if row["key"] == "tests.output")
    assert output["exit_code"] == 0 and "test_duplicate" in output["stdout"] + output["stderr"]
    assert any(row["key"] == "tests.passed" and row["value"]["value"] == 1 for row in rows)
    panel = [
        row for row in rows if row["producer"] == "judge.panel" and row["kind"] == "judgment"
    ]
    assert len({row["value"]["judge"] for row in panel}) == 2
    assert all(row["artifacts"].get("citations") for row in panel)


def test_student_corrects_failing_delivery_and_receives_both_grades(deployed_api):
    student_token = os.getenv("GRADELLM_E2E_STUDENT_TOKEN")
    tenant = os.getenv("GRADELLM_E2E_TENANT")
    if not student_token or not tenant:
        pytest.skip(
            "set a disposable student token and its tenant for the resubmission journey"
        )
    student_headers = {"Authorization": f"Bearer {student_token}", "X-Tenant": tenant}
    slug = "retry-" + uuid.uuid4().hex[:12]

    def create(resource, payload):
        response = deployed_api.post(resource, json=payload)
        response.raise_for_status()
        return response.json()

    rubric = create(
        "rubrics/",
        {
            "slug": slug,
            "title": "Delivery replay behavior",
            "criteria": [
                {
                    "key": "delivery",
                    "title": "First delivery and replay",
                    "weight": 100,
                    "description": "Use the sandbox test outcomes. Award 50 points for storing the first delivery and 50 for preserving its value on replay. Cite the pass and failure counts. A single passing test earns 50/100.",
                    "modality_weights": {"judge": 0.5, "execution": 0.5},
                    "checks": [
                        {
                            "key": "test",
                            "title": "Run the two tests",
                            "check_type": "worker",
                            "config": {"worker": "sandbox.tests"},
                        },
                        {
                            "key": "panel",
                            "title": "Score the evidence",
                            "check_type": "judge",
                            "config": {"worker": "judge.panel"},
                        },
                    ],
                }
            ],
        },
    )
    create(
        "assignments/",
        {"slug": slug, "title": "Delivery replay assignment", "default_rubric": rubric["id"]},
    )
    response = deployed_api.put(
        f"configuration/config/assignments/{slug}/",
        json={"config": {"policy": {"resubmission": {"max_attempts": 2}}}},
    )
    response.raise_for_status()
    checks = """from store import submit

def test_first_delivery():
    jobs = {}
    assert submit(jobs, 'order', 'first') == 'first'

def test_replay():
    jobs = {}
    submit(jobs, 'order', 'first')
    assert submit(jobs, 'order', 'changed') == 'first'
"""

    def upload(implementation):
        return deployed_api.post(
            "submissions/",
            headers=student_headers,
            data={"assignment": slug, "auto_evaluate": "false"},
            files=[
                ("files", ("store.py", implementation, "text/plain")),
                ("files", ("test_store.py", checks, "text/plain")),
            ],
        )

    def grade(submission_id):
        run = create(
            "runs/",
            {
                "submission": submission_id,
                "options": {
                    "workers": ["sandbox.tests", "judge.panel"],
                    "judges": ["litellm", "litellm-text"],
                    "cache_salt": slug,
                },
            },
        )["run"]
        return wait_for_grade(deployed_api, run["id"])

    def release(run_id):
        return deployed_api.post(
            f"runs/{run_id}/release/",
            json={"reason": "Reviewed sandbox output and both verdicts."},
        ).status_code

    released = {}
    for attempt, implementation in enumerate(
        [
            "def submit(jobs,key,value):\n    jobs[key]=value\n    return jobs[key]\n",
            "def submit(jobs,key,value):\n    return jobs.setdefault(key,value)\n",
        ],
        1,
    ):
        response = upload(implementation)
        response.raise_for_status()
        submission = response.json()["submission"]
        assert submission["attempt"] == attempt
        detail = grade(submission["id"])
        run_id = detail["id"]
        rows = run_evidence(deployed_api, run_id)
        by_key = {row["key"]: row for row in rows}
        assert by_key["tests.passed"]["value"]["value"] == attempt
        assert by_key["tests.failed"]["value"]["value"] == 2 - attempt
        assert by_key["tests.output"]["artifacts"]["exit_code"] == 2 - attempt
        assert ("tests.all_passed" in by_key) == (attempt == 2)
        panel = [
            row
            for row in rows
            if row["producer"] == "judge.panel" and row["kind"] == "judgment"
        ]
        assert len({row["value"]["judge"] for row in panel}) == 2
        assert all(row["artifacts"]["citations"] for row in panel)
        expected = 50 * attempt
        assert all(abs(row["normalized_value"] * 100 - expected) <= 5 for row in panel)
        score = detail["grade"]["percentage"]
        assert abs(score - expected) <= 5
        assert deployed_api.get(f"runs/{run_id}/", headers=student_headers).status_code == 404

        with ThreadPoolExecutor(max_workers=2) as pool:
            releases = [pool.submit(release, run_id) for _ in range(2)]
            assert sorted(job.result() for job in releases) == [200, 409]
        released[run_id] = score
        for prior, prior_score in released.items():
            visible = deployed_api.get(f"runs/{prior}/", headers=student_headers)
            visible.raise_for_status()
            assert visible.json()["grade"]["percentage"] == prior_score
    rejected = upload(implementation)
    assert rejected.status_code == 409 and "allows 2 attempt(s)" in rejected.json()["detail"]
    repeated = grade(submission["id"])
    assert repeated["grade"]["percentage"] == score and repeated["total_tokens"] == 0
    steps = deployed_api.get(f"runs/{repeated['id']}/steps/")
    steps.raise_for_status()
    assert {step["worker"]: step["status"] for step in steps.json()} == {
        "judge.panel": "cached",
        "sandbox.tests": "cached",
    }
    replayed_rows = run_evidence(deployed_api, repeated["id"])
    assert replayed_rows
    for row in replayed_rows:
        assert row["cache_hit"] is True
        assert row["tokens_used"] == row["duration_ms"] == 0
        assert float(row["cost_usd"]) == 0
