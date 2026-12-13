from __future__ import annotations

import pytest
from drf_spectacular.generators import SchemaGenerator

UNDOCUMENTED_RESPONSES = 0


@pytest.fixture(scope="module")
def schema() -> dict:
    return SchemaGenerator().get_schema(request=None, public=True)


def successful_operations(schema: dict):
    for path, operations in schema["paths"].items():
        for method, operation in operations.items():
            if method in ("parameters", "servers"):
                continue
            for code, response in (operation.get("responses") or {}).items():
                if code.startswith("2") and code not in ("204", "205"):
                    yield f"{method.upper()} {path}", response


def test_the_schema_generates(schema):
    assert schema["openapi"].startswith("3.")
    assert schema["paths"], "the api documents no paths at all"


def test_grading_contract_documents_reviewed_inputs_and_accepted_run(
    schema, tenant, assignment, rubric, submission, settings
):
    from rest_framework.test import APIClient

    from gradellm.tenancy.services import issue_api_key
    from gradellm.testing.models import TestSuite

    def fields(content):
        shape = content["content"]["application/json"]["schema"]
        if "$ref" in shape:
            shape = schema["components"]["schemas"][shape["$ref"].split("/")[-1]]
        return shape["properties"]

    post = schema["paths"]["/api/v1/runs/"]["post"]
    request = fields(post["requestBody"])
    assert request["reviewed_attempt"]["minimum"] == 1
    assert {"submission", "rubric", "reviewed_brief", "grading_request_id"} <= request.keys()
    assert {"run", "task_id"} == fields(post["responses"]["202"]).keys()

    options = schema["paths"]["/api/v1/assignments/{id}/grading-options/"]["get"]
    assert any(p["name"] == "rubric" and p["required"] for p in options["parameters"])
    contract = fields(options["responses"]["200"])
    TestSuite.objects.create(tenant=tenant, assignment=assignment, slug="units", title="Units")
    client = APIClient()
    _, key = issue_api_key(tenant=tenant, name="reviewed-work", scopes=["*"])
    client.credentials(HTTP_AUTHORIZATION="Bearer " + key)
    url = f"/api/v1/assignments/{assignment.pk}/grading-options/"
    plan = client.get(url, {"rubric": rubric.pk}).json()
    assert contract.keys() == plan.keys()
    suite = contract["suites"]["items"]["$ref"].split("/")[-1]
    published_suite = schema["components"]["schemas"][suite]["properties"]
    assert published_suite.keys() == plan["suites"][0].keys()

    settings.CELERY_TASK_ALWAYS_EAGER = False
    response = client.post(
        "/api/v1/runs/",
        {
            "submission": str(submission.pk),
            "rubric": str(rubric.pk),
            "reviewed_attempt": submission.attempt,
            "reviewed_brief": plan["brief_revision"],
        },
        format="json",
    )
    assert response.status_code == 202
    run = response.json()["run"]
    published = schema["components"]["schemas"]["EvaluationRun"]
    missing = set(published["required"]) - run.keys()
    unexpected_nulls = [
        name
        for name, value in run.items()
        if value is None and not published["properties"][name].get("nullable")
    ]
    assert not (missing or unexpected_nulls), (missing, unexpected_nulls)


def test_the_schema_is_versioned_like_everything_else(schema, settings):
    from pathlib import Path

    version = (Path(settings.BASE_DIR).parent / "VERSION").read_text().strip()
    assert schema["info"]["version"] == version, (
        "the published schema names a different version than the release it "
        "ships in, so a client cannot tell which API it is reading"
    )


def test_the_api_key_scheme_is_documented(schema):
    schemes = schema["components"]["securitySchemes"]
    assert "apiKey" in schemes, (
        "ApiKeyAuthentication is how every integration authenticates and the "
        "schema does not mention it, so a generated client cannot send a key"
    )
    assert schemes["apiKey"]["scheme"] == "bearer"


def test_no_two_operations_share_an_id(schema):
    seen: dict[str, str] = {}
    for path, operations in schema["paths"].items():
        for method, operation in operations.items():
            if method in ("parameters", "servers"):
                continue
            identifier = operation.get("operationId")
            if not identifier:
                continue
            where = f"{method.upper()} {path}"
            assert identifier not in seen, (
                f"{where} and {seen[identifier]} are both called {identifier!r}; "
                "OpenAPI requires these to be unique and most generators emit "
                "one method per id, so one of the two endpoints disappears"
            )
            seen[identifier] = where


def test_the_number_of_endpoints_with_no_documented_response_only_falls(schema):
    silent = [
        where
        for where, response in successful_operations(schema)
        if not response.get("content")
    ]

    assert len(silent) <= UNDOCUMENTED_RESPONSES, (
        f"{len(silent)} endpoints answer with a body the schema does not "
        f"describe, up from {UNDOCUMENTED_RESPONSES}. Give the new one an "
        "@extend_schema(responses=...) rather than raising this number: a "
        f"client generated from this schema cannot read them. First few: "
        f"{sorted(silent)[:5]}"
    )


@pytest.mark.django_db
def test_catalogues_and_grading_responses_match_published_fields(schema, tenant):
    import base64

    from jsonschema import Draft7Validator
    from rest_framework.test import APIClient

    from gradellm.tenancy.services import issue_api_key

    client = APIClient()
    _, token = issue_api_key(tenant=tenant, name="schema-test", scopes=["*"])
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def check(route, body=None):
        path = f"/api/v1/{route}/"
        response = client.post(path, body, format="json") if body else client.get(path)
        assert response.status_code == 200, (route, response.status_code)
        operation = schema["paths"][path]["post" if body else "get"]
        contract = operation["responses"]["200"]["content"]["application/json"]["schema"]

        def nullable(spec):
            if isinstance(spec, list):
                return [nullable(v) for v in spec]
            if not isinstance(spec, dict):
                return spec
            result = {k: nullable(v) for k, v in spec.items()}
            if result.pop("nullable", False) and "type" in result:
                result["type"] = [result["type"], "null"]
            return result

        validator = Draft7Validator(nullable({"components": schema["components"], **contract}))
        failures = [
            (error.json_path, error.message) for error in validator.iter_errors(response.json())
        ]
        assert not failures, (route, failures[:3])

    for route in [
        "me",
        "capabilities",
        "roles",
        "tools",
        "test-catalogue",
        "connectors",
        "judges",
    ]:
        check(route)
    files = [
        {"path": "answer.txt", "content_base64": base64.b64encode(b"Seven days.").decode()}
    ]
    check("inspect", {"files": files})
    check(
        "judge",
        {"criterion": "Does the answer mention days?", "judges": ["heuristic"], "files": files},
    )
