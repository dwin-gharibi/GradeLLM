from __future__ import annotations

from dataclasses import replace

from gradellm.integrations.catalogue import ApiSink, install

RELEASED = ("grade.released",)


def _percentage(payload: dict) -> float:
    points = float(payload.get("points") or 0)
    maximum = float(payload.get("max_points") or 0)
    return round(100 * points / maximum, 2) if maximum else 0.0


def _feedback(payload: dict) -> str:
    return str(payload.get("feedback") or payload.get("summary") or "")[:4000]


_DESTINATIONS = [
    ApiSink(
        "open_edx",
        "Open edX",
        endpoint=lambda c: (
            f"{c.config['base_url'].rstrip('/')}/api/grades/v1/gradebook/"
            f"{c.config['course_id']}/bulk-update"
        ),
        body=lambda event, payload, c: [
            {
                "user_id": c.config["user_id"],
                "usage_id": c.config["usage_id"],
                "grade": {
                    "earned_all_override": float(payload.get("points") or 0),
                    "possible_all_override": float(payload.get("max_points") or 0),
                },
            }
        ],
        auth=lambda c: {"Authorization": f"JWT {c.credentials['access_token']}"},
        required_config=("base_url", "course_id", "user_id", "usage_id"),
        secret_config=("access_token",),
        events=RELEASED,
    ),
    ApiSink(
        "sakai",
        "Sakai",
        endpoint=lambda c: (
            f"{c.config['base_url'].rstrip('/')}/direct/gradebook/"
            f"{c.config['site_id']}/assignment/{c.config['assignment_id']}/score.json"
        ),
        body=lambda event, payload, c: {
            "studentId": c.config["student_id"],
            "points": float(payload.get("points") or 0),
            "comment": _feedback(payload),
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['session_token']}"},
        required_config=("base_url", "site_id", "assignment_id", "student_id"),
        secret_config=("session_token",),
        events=RELEASED,
    ),
    ApiSink(
        "ilias",
        "ILIAS",
        endpoint=lambda c: f"{c.config['base_url'].rstrip('/')}/restplugin.php/v1/grades",
        body=lambda event, payload, c: {
            "ref_id": c.config["ref_id"],
            "usr_id": c.config["user_id"],
            "mark": _percentage(payload),
            "comment": _feedback(payload),
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['access_token']}"},
        required_config=("base_url", "ref_id", "user_id"),
        secret_config=("access_token",),
        events=RELEASED,
    ),
    ApiSink(
        "chamilo",
        "Chamilo",
        endpoint=lambda c: f"{c.config['base_url'].rstrip('/')}/main/webservices/api/v2.php",
        body=lambda event, payload, c: {
            "action": "update_user_grade",
            "api_key": c.credentials["api_key"],
            "course": c.config["course_code"],
            "user_id": c.config["user_id"],
            "score": _percentage(payload),
        },
        auth=lambda c: {},
        required_config=("base_url", "course_code", "user_id"),
        secret_config=("api_key",),
        events=RELEASED,
    ),
    ApiSink(
        "openolat",
        "OpenOLAT",
        endpoint=lambda c: (
            f"{c.config['base_url'].rstrip('/')}/restapi/repo/courses/"
            f"{c.config['course_id']}/assessments/{c.config['node_id']}"
        ),
        body=lambda event, payload, c: {
            "identityKey": c.config["identity_key"],
            "score": float(payload.get("points") or 0),
            "comment": _feedback(payload),
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['access_token']}"},
        required_config=("base_url", "course_id", "node_id", "identity_key"),
        secret_config=("access_token",),
        events=RELEASED,
    ),
    ApiSink(
        "docebo",
        "Docebo",
        endpoint=lambda c: f"{c.config['base_url'].rstrip('/')}/learn/v1/lo/evaluate",
        body=lambda event, payload, c: {
            "id_user": c.config["user_id"],
            "id_lo": c.config["learning_object_id"],
            "score": _percentage(payload),
            "comment": _feedback(payload),
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['access_token']}"},
        required_config=("base_url", "user_id", "learning_object_id"),
        secret_config=("access_token",),
        events=RELEASED,
    ),
    ApiSink(
        "talentlms",
        "TalentLMS",
        endpoint=lambda c: f"{c.config['base_url'].rstrip('/')}/api/v1/settestscore",
        body=lambda event, payload, c: {
            "user_id": c.config["user_id"],
            "test_id": c.config["test_id"],
            "score": _percentage(payload),
        },
        auth=lambda c: {"Authorization": f"Basic {c.credentials['api_key']}"},
        required_config=("base_url", "user_id", "test_id"),
        secret_config=("api_key",),
        events=RELEASED,
    ),
    ApiSink(
        "absorb",
        "Absorb LMS",
        endpoint=lambda c: (
            f"{c.config['base_url'].rstrip('/')}/api/rest/v2/enrollments/"
            f"{c.config['enrollment_id']}/grade"
        ),
        body=lambda event, payload, c: {
            "Score": _percentage(payload),
            "Comment": _feedback(payload),
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['access_token']}"},
        required_config=("base_url", "enrollment_id"),
        secret_config=("access_token",),
        method="PUT",
        events=RELEASED,
    ),
    ApiSink(
        "thinkific",
        "Thinkific",
        endpoint=lambda c: "https://api.thinkific.com/api/public/v1/enrollments",
        body=lambda event, payload, c: {
            "enrollment": {
                "id": c.config["enrollment_id"],
                "percentage_completed": _percentage(payload) / 100,
            }
        },
        auth=lambda c: {
            "X-Auth-API-Key": c.credentials["api_key"],
            "X-Auth-Subdomain": c.config.get("subdomain", ""),
        },
        required_config=("enrollment_id",),
        secret_config=("api_key",),
        method="PUT",
        events=RELEASED,
    ),
    ApiSink(
        "teachable",
        "Teachable",
        endpoint=lambda c: (
            f"https://developers.teachable.com/v1/courses/{c.config['course_id']}"
            f"/students/{c.config['student_id']}/progress"
        ),
        body=lambda event, payload, c: {"percent_complete": _percentage(payload)},
        auth=lambda c: {"apiKey": c.credentials["api_key"]},
        required_config=("course_id", "student_id"),
        secret_config=("api_key",),
        method="POST",
        events=RELEASED,
    ),
    ApiSink(
        "learnworlds",
        "LearnWorlds",
        endpoint=lambda c: (
            f"{c.config['base_url'].rstrip('/')}/admin/api/v2/users/"
            f"{c.config['user_id']}/progress"
        ),
        body=lambda event, payload, c: {
            "courseId": c.config["course_id"],
            "progressRate": _percentage(payload),
        },
        auth=lambda c: {
            "Authorization": f"Bearer {c.credentials['access_token']}",
            "Lw-Client": c.config.get("client_id", ""),
        },
        required_config=("base_url", "user_id", "course_id"),
        secret_config=("access_token",),
        events=RELEASED,
    ),
    ApiSink(
        "moodle_webservice",
        "Moodle (web service grade push)",
        endpoint=lambda c: (
            f"{c.config['base_url'].rstrip('/')}/webservice/rest/server.php"
            "?wsfunction=core_grades_update_grades&moodlewsrestformat=json"
        ),
        body=lambda event, payload, c: {
            "wstoken": c.credentials["token"],
            "source": "gradellm",
            "courseid": c.config["course_id"],
            "component": "mod_assign",
            "activityid": c.config["activity_id"],
            "itemnumber": 0,
            "grades": [
                {
                    "studentid": c.config["student_id"],
                    "grade": float(payload.get("points") or 0),
                }
            ],
        },
        auth=lambda c: {},
        required_config=("base_url", "course_id", "activity_id", "student_id"),
        secret_config=("token",),
        events=RELEASED,
    ),
    ApiSink(
        "gradescope",
        "Gradescope",
        endpoint=lambda c: (
            f"https://www.gradescope.com/api/v1/courses/{c.config['course_id']}"
            f"/assignments/{c.config['assignment_id']}/submissions/"
            f"{c.config['submission_id']}/grade"
        ),
        body=lambda event, payload, c: {
            "score": float(payload.get("points") or 0),
            "comment": _feedback(payload),
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['access_token']}"},
        required_config=("course_id", "assignment_id", "submission_id"),
        secret_config=("access_token",),
        events=RELEASED,
    ),
    ApiSink(
        "classroom_webhook",
        "Google Classroom (add-on webhook)",
        endpoint=lambda c: c.config["callback_url"],
        body=lambda event, payload, c: {
            "courseId": c.config.get("course_id", ""),
            "grade": float(payload.get("points") or 0),
            "maxPoints": float(payload.get("max_points") or 0),
            "feedback": _feedback(payload),
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['access_token']}"},
        required_config=("callback_url",),
        secret_config=("access_token",),
        events=RELEASED,
    ),
]

LMS_SPECS = [
    replace(spec, required_config=(*spec.required_config, "delivery_learner_id"))
    for spec in _DESTINATIONS
]
FIXED_GRADEBOOKS = frozenset(spec.name for spec in LMS_SPECS)


def install_lms_connectors() -> list[str]:
    return install(LMS_SPECS)


__all__ = ["FIXED_GRADEBOOKS", "LMS_SPECS", "install_lms_connectors"]
