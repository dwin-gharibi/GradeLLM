from __future__ import annotations

import argparse
import json
import os
import secrets
import time
from collections import Counter
from contextlib import ExitStack
from uuid import uuid4

import django
import httpx

ORIGIN = "http://127.0.0.1:8000"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def call(client, method, path, *, expected=None, **kwargs):
    response = client.request(method, path, **kwargs)
    accepted = (
        response.is_success if expected is None else response.status_code == expected
    )
    require(accepted, f"{method} {path} returned HTTP {response.status_code}")
    return response.json() if expected is None else None


def login(stack, tenant, user, role):
    client = stack.enter_context(
        httpx.Client(
            base_url=ORIGIN + "/api/v1/",
            headers={"X-Tenant": tenant.slug},
            timeout=90,
            trust_env=False,
            follow_redirects=False,
        )
    )
    password = secrets.token_urlsafe(32)
    user.set_password(password)
    user.is_active = True
    user.save(update_fields=["password", "is_active"])
    for attempt in range(4):
        response = client.post(
            ORIGIN + "/api/auth/token/",
            json={"username": user.username, "password": password},
        )
        if response.status_code != 429 or attempt == 3:
            break
        retry_after = response.headers.get("Retry-After", "60")
        wait = int(retry_after) if retry_after.isdecimal() else 60
        require(0 <= wait <= 120, "Sign-in retry window exceeds the pilot limit")
        print(json.dumps({"login_retry_seconds": wait + 1}), flush=True)
        time.sleep(wait + 1)
    require(
        response.status_code == 200,
        f"{role} sign-in returned HTTP {response.status_code}",
    )
    client.headers["Authorization"] = "Bearer " + response.json()["access"]
    me = call(client, "GET", "me/")
    require(
        me["kind"] == "user"
        and me["name"] == user.username
        and me["active_tenant"] == tenant.slug
        and [(m["slug"], m["role"]) for m in me["tenants"]] == [(tenant.slug, role)],
        "Wrong account, role or workspace",
    )
    return client


def setup_course(instructor, slug):
    rubric = call(
        instructor,
        "POST",
        "rubrics/",
        json={
            "slug": slug,
            "title": "Weekly observations",
            "total_points": 100,
            "criteria": [
                {
                    "key": "reasoning",
                    "title": "Evidence and interpretation",
                    "description": "Connect the observed change to the measurements.",
                    "weight": 100,
                    "modality_weights": {"judge": 1.0},
                }
            ],
        },
    )
    return call(
        instructor,
        "POST",
        "assignments/",
        json={
            "slug": slug,
            "title": "Water use at monitoring stations",
            "instructions": "Compare Monday and Friday readings and state a limitation.",
            "default_rubric": rubric["id"],
        },
    )


def only_visible(client, collection, expected):
    page = call(client, "GET", collection + "/")
    require(
        page["count"] == len(expected)
        and {row["id"] for row in page["results"]} == expected,
        f"Wrong {collection} visible to a student",
    )


def submit(student, user, assignment, n):
    monday, friday = 102 + n, 127 + n * 2
    files = {
        "readings.csv": f"day,litres\nMonday,{monday}\nFriday,{friday}\n",
        "README.md": (
            f"# Station {n}\n\nWater use increased by {friday-monday} litres. "
            "Two readings cannot establish whether this is a recurring pattern.\n"
        ),
    }
    response = call(
        student,
        "POST",
        "submissions/",
        data={"assignment": assignment["slug"], "auto_evaluate": "false"},
        files=[
            ("files", (name, text.encode(), "text/plain"))
            for name, text in files.items()
        ],
    )
    receipt = response["submission"]
    sid = receipt["id"]
    saved = call(student, "GET", f"submissions/{sid}/")
    require(
        saved["assignment"] == assignment["id"]
        and saved["learner"] == receipt["learner"]
        and saved["learner"]["email"] == user.email
        and {a["path"] for a in saved["assets"]} == files.keys(),
        "Submission receipt does not match its author or files",
    )
    only_visible(student, "submissions", {sid})
    call(student, "POST", "runs/", json={"submission": sid}, expected=403)
    return saved


def grade(instructor, submission, assignment):
    sid = submission["id"]
    run = call(
        instructor,
        "POST",
        "runs/",
        json={
            "submission": sid,
            "rubric": assignment["default_rubric"],
            "grading_request_id": str(uuid4()),
            "options": {
                "workers": [
                    "doc.statistics",
                    "doc.markdown",
                    "data.profile",
                    "judge.panel",
                ],
                "judges": ["heuristic"],
                "no_cache": True,
            },
        },
    )["run"]
    path = f"runs/{run['id']}/"
    deadline = time.monotonic() + 180
    while run["status"] not in {"completed", "needs_review", "failed", "cancelled"}:
        require(time.monotonic() < deadline, f"{path} timed out")
        time.sleep(0.5)
        run = call(instructor, "GET", path)
    require(
        run["status"] in {"completed", "needs_review"}
        and run["submission"] == sid
        and run["rubric"] == assignment["default_rubric"]
        and run["options"]["judges"] == ["heuristic"]
        and float(run["total_cost_usd"]) == 0
        and run["grade"]
        and not run["grade"]["released_at"],
        f"Expected an unreleased offline grade for {sid}",
    )
    report = call(instructor, "GET", path + "report/")
    require(report["body"] and not report["released_at"], "Expected a private report")
    return run, report


def exercise(tenant, users):
    with ExitStack() as stack:
        teacher = login(stack, tenant, users[0], "instructor")
        assignment = setup_course(teacher, tenant.slug)
        students, receipts = [], []
        for index, user in enumerate(users[1:], start=1):
            student = login(stack, tenant, user, "student")
            students.append(student)
            receipts.append(submit(student, user, assignment, index))
            if index % 5 == 0:
                print(
                    json.dumps(
                        {"authenticated_students": index, "receipts": len(receipts)}
                    ),
                    flush=True,
                )
        n = len(students)
        require(
            len({r["learner"]["id"] for r in receipts}) == n, "Shared learner record"
        )
        require(len({r["id"] for r in receipts}) == n, "Shared submission")
        graded = []
        for index, student in enumerate(students):
            neighbor = receipts[(index + 1) % n]
            call(student, "GET", f"submissions/{neighbor['id']}/", expected=404)
            run, report = grade(teacher, receipts[index], assignment)
            path = f"runs/{run['id']}/"
            only_visible(student, "runs", set())
            call(student, "GET", path, expected=404)
            call(student, "GET", path + "report/", expected=404)
            call(
                student,
                "POST",
                path + "release/",
                json={"reason": "Permission check"},
                expected=403,
            )
            graded.append((run, report))
        require(len({run["id"] for run, _ in graded}) == n, "Shared run")
        for run, _ in graded:
            result = call(
                teacher,
                "POST",
                f"runs/{run['id']}/release/",
                json={
                    "reason": "Instructor reviewed the synthetic observation report."
                },
            )
            require(result["released_at"], "Release lacked a timestamp")

        for index, student in enumerate(students):
            run, report = graded[index]
            path = f"runs/{run['id']}/"
            only_visible(student, "submissions", {receipts[index]["id"]})
            only_visible(student, "runs", {run["id"]})
            visible = call(student, "GET", path)
            mine = call(student, "GET", path + "report/")
            require(
                visible["submission"] == receipts[index]["id"]
                and visible["grade"]["total_points"] == run["grade"]["total_points"]
                and visible["grade"]["released_at"]
                and mine["released_at"]
                and mine["body"] == report["body"],
                "Wrong released grade or report",
            )
            neighbor = graded[(index + 1) % n][0]
            foreign = f"runs/{neighbor['id']}/"
            call(student, "GET", foreign, expected=404)
            call(student, "GET", foreign + "report/", expected=404)
        return {
            "tenant": tenant.slug,
            "assignment": assignment["id"],
            "student_sessions": n,
            "instructor_sessions": 1,
            "submissions": n,
            "files": 2 * n,
            "before_release": dict(Counter(run["status"] for run, _ in graded)),
            "released_reports_verified": n,
            "cross_student_denials": 3 * n,
            "unreleased_denials": 2 * n,
            "student_grade_or_release_denials": 2 * n,
        }


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Exercise distinct student and instructor sessions in a disposable Django pilot.\n"
            "\n"
            "Use the API's settings and database in OpenSandbox with the API on loopback.\n"
            "\n"
            "    cd backend\n"
            "    GRADELLM_E2E_DISPOSABLE=1 PYTHONPATH=. python ../infra/load/student_sessions.py\n"
            "\n"
            "Django provisions a fresh workspace and its short-lived identities. All sign-ins,\n"
            "uploads, grading, releases and access checks go through the HTTP API. The script\n"
            "disables its accounts on exit and leaves synthetic results for inspection.\n"
        )
    )
    parser.add_argument("--count", type=int, default=20)
    args = parser.parse_args()
    if not 2 <= args.count <= 20:
        parser.error("Choose 2–20 students")
    if os.getenv("GRADELLM_E2E_DISPOSABLE") != "1" or not os.getenv(
        "DJANGO_SETTINGS_MODULE"
    ):
        parser.error(
            "Use the disposable pilot's DJANGO_SETTINGS_MODULE and GRADELLM_E2E_DISPOSABLE=1"
        )
    django.setup()
    from django.contrib.auth import get_user_model
    from django.contrib.auth.hashers import make_password
    from django.db import transaction

    from gradellm.configuration.services import save_configuration
    from gradellm.tenancy.models import Membership, Role, Tenant

    started = time.monotonic()
    slug = "session-study-" + uuid4().hex[:12]
    users = []
    with transaction.atomic():
        tenant = Tenant.objects.create(slug=slug, name=f"Student sign-in study {slug}")
        save_configuration(
            tenant,
            {
                "policy": {"auto_release": False},
                "judges": {"panel": ["heuristic"]},
                "sandbox": {"provider": "none"},
                "integrations": {"notify_events": []},
            },
            reason="Isolated synthetic learner sessions",
        )
        for index in range(args.count + 1):
            role = Role.STUDENT if index else Role.INSTRUCTOR
            username = f"{slug}-{index:02d}"
            user = get_user_model().objects.create_user(
                username=username,
                email=f"{username}@example.invalid",
                password=None,
                is_active=False,
            )
            users.append(user)
            Membership.objects.create(tenant=tenant, user=user, role=role)
    print(json.dumps({"tenant": slug, "accounts_created": len(users)}), flush=True)
    try:
        results = exercise(tenant, users)
    finally:
        disabled = (
            get_user_model()
            .objects.filter(pk__in=[user.pk for user in users])
            .update(is_active=False, password=make_password(None))
        )
        print(json.dumps({"accounts_disabled": disabled}), flush=True)
    require(disabled == len(users), "Could not disable every pilot account")
    print(
        json.dumps({**results, "elapsed_s": round(time.monotonic() - started, 2)}),
        flush=True,
    )


if __name__ == "__main__":
    main()
