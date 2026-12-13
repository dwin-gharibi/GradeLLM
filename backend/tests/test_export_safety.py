from __future__ import annotations

import csv
import io
import json

import pytest
from openpyxl import load_workbook

from gradellm.core.enums import EvidenceKind, Modality
from gradellm.evaluation.models import EvaluationRun
from gradellm.evidence.models import Evidence
from gradellm.exports.redaction import RedactionPolicy
from gradellm.exports.snapshot import cohort_snapshot, evidence_snapshot, run_snapshot
from gradellm.feedback.models import FeedbackItem
from gradellm.scoring.models import CriterionScore, Grade, ScoreOverride
from tests.test_export_formats import cohort_snapshot_fixture, evidence_snapshot_fixture, render


def _csv(format_name, snapshot):
    data = render(format_name, snapshot).data.decode("utf-8-sig")
    return list(csv.reader(io.StringIO(data, newline="")))


@pytest.mark.parametrize(
    "prefix",
    ["=", "+", "-", "@", "\t", "\r", "\n", " \ufeff \u200b=", "　＋", "－", "＠", "＝"],
)
def test_csv_treats_untrusted_headers_and_values_as_text(prefix):
    text = prefix + '1,"2"'
    snapshot = cohort_snapshot_fixture()
    snapshot["criteria"][0]["key"] = text
    snapshot["rows"][0]["learner"]["display_name"] = text
    snapshot["rows"][0]["grade"]["interval_low"] = -2.5
    headers, first, *_ = _csv("cohort.csv", snapshot)
    assert "'" + text + ".points" in headers
    assert first[headers.index("learner_name")] == "'" + text
    assert first[headers.index("interval_low")] == "-2.5"
    assert snapshot["rows"][0]["learner"]["display_name"] == text
    evidence = evidence_snapshot_fixture()
    evidence["rows"][0]["summary"] = text
    headers, first, *_ = _csv("evidence.csv", evidence)
    assert first[headers.index("summary")] == "'" + text


@pytest.mark.parametrize("name", ["lms.canvas", "lms.moodle"])
def test_lms_csv_protects_names_external_ids_and_assignment_headers(name):
    snapshot = cohort_snapshot_fixture()
    first = snapshot["rows"][0]
    first["assignment_title"] = "=1+2"
    first["learner"].update(
        display_name="=1+2 @example",
        email="+name@example.edu",
        external_ids={"sis": "-1+2"},
    )
    rows = _csv(name, snapshot)
    assert "'=1+2" in rows[0]
    student = rows[2] if name == "lms.canvas" else rows[1]
    assert student[0].startswith("'=1+2")
    assert "'-1+2" in student and "'+name@example.edu" in student
    assert "78.12" in student
    if name == "lms.moodle":
        assert student[1] == "'@example"


def test_workbook_stores_literal_strings_on_every_sheet_without_changing_numbers():
    snapshot = cohort_snapshot_fixture(title="=1+2")
    snapshot["tenant"]["name"] = "=2+3"
    snapshot["assignment"]["title"] = "=3+4"
    snapshot["criteria"][0]["key"] = "=4+5"
    first = snapshot["rows"][0]
    first["learner"].update(display_name="=5+6", id="=6+7", email="#REF!")
    first["grade"]["interval_low"] = -2.5
    first["criteria"]["=4+5"] = first["criteria"].pop("correctness")
    workbook = load_workbook(io.BytesIO(render("cohort.xlsx", snapshot).data), data_only=False)
    for sheet in workbook:
        assert all(cell.data_type not in {"e", "f"} for row in sheet for cell in row)
    assert workbook["Gradebook"]["B2"].value == "=5+6"
    assert workbook["Gradebook"]["C2"].value == "#REF!"
    assert "=4+5.points" in [cell.value for cell in workbook["Gradebook"][1]]
    assert workbook["Gradebook"]["Q2"].value == -2.5
    assert workbook["C =4+5"]["A2"].value == "=5+6"
    assert workbook["C =4+5"]["B2"].value == "=6+7"
    assert workbook["About"]["B2"].value == "=1+2"
    assert workbook["About"]["B3"].value == "=2+3"
    assert workbook["About"]["B4"].value == "=3+4"


@pytest.mark.django_db
def test_redaction_covers_grade_metadata_manifest_and_every_copy_of_a_path(
    tenant, learner, submission, rubric, django_user_model
):
    reviewer = django_user_model.objects.create_user(username="private-marker")
    asset = submission.assets.first()
    asset.path = "home/private-owner/answers.py"
    asset.save(update_fields=["path"])
    reason = f"Reviewed {learner.display_name} ({learner.email}) with {reviewer.username} in {asset.path}."
    manifest = {
        "schema": 1,
        "submission": {"assets": [{"path": asset.path, "hash": asset.content_hash}]},
        "options": {"judges": ["heuristic"], "worker_config": {"custom": "private input"}},
    }
    run = EvaluationRun.objects.create(
        tenant=tenant, submission=submission, rubric=rubric, manifest=manifest
    )
    criterion = rubric.criteria.first()
    CriterionScore.objects.create(
        tenant=tenant,
        run=run,
        criterion=criterion,
        review_reason=reason,
        breakdown={"notes": [reason]},
    )
    adjustment = {
        "type": "human_override",
        "from": 3,
        "to": 4,
        "actor": reviewer.username,
        "reason": reason,
        "metadata": {"reviewer_id": str(reviewer.id), "note": reason},
    }
    Grade.objects.create(
        tenant=tenant,
        run=run,
        total_points=4,
        adjustments=[adjustment],
        review_reasons=[reason],
    )
    ScoreOverride.objects.create(
        tenant=tenant,
        run=run,
        criterion=criterion,
        reviewer=reviewer,
        original_points=3,
        new_points=4,
        reason=reason,
    )
    evidence = Evidence.objects.create(
        tenant=tenant,
        run=run,
        asset=asset,
        kind=EvidenceKind.ANNOTATION,
        modality=Modality.HUMAN,
        key="review.override",
        producer="review",
        summary=reason,
        value=adjustment,
        locator={"path": asset.path, "nested": [{"note": learner.email}], "line": 42},
    )
    FeedbackItem.objects.create(
        tenant=tenant,
        run=run,
        body=reason,
        sentiment="note",
        citations=[evidence.as_citation()],
    )

    policy = RedactionPolicy.anonymous(tenant)
    report = run_snapshot(run, policy=policy)
    trail = evidence_snapshot(run, policy=policy)
    cohort = cohort_snapshot([run], policy=policy)
    encoded = json.dumps([report, trail, cohort])
    for private in (
        learner.display_name,
        learner.email,
        str(learner.pk),
        reviewer.username,
        asset.path,
        "private input",
    ):
        assert private not in encoded
    alias = report["run"]["manifest"]["submission"]["assets"][0]["path"]
    assert alias.startswith("file-")
    assert alias in report["grade"]["adjustments"][0]["reason"]
    assert alias in trail["rows"][0]["summary"]
    assert alias in [entry["path"] for entry in report["submission"]["assets"]]
    assert report["feedback"]["items"][0]["citations"][0]["locator"]["path"] == alias
    assert trail["rows"][0]["asset_path"] == trail["rows"][0]["locator_json"]["path"] == alias
    assert trail["rows"][0]["locator_json"]["line"] == 42
    assert report["run"]["manifest"]["options"]["judges"] == ["heuristic"]
    assert report["grade"]["adjustments"][0]["metadata"]["reviewer_id"] == ""
    assert report["grade"]["adjustments"][0]["to"] == 4
    assert report["grade"] == cohort["rows"][0]["grade"]
    assert report["learner"]["pseudonym"] in report["overrides"][0]["reason"]
    assert report["overrides"][0]["delta"] == 1

    identified = run_snapshot(run)
    assert identified["run"]["manifest"] == manifest
    assert identified["grade"]["adjustments"] == [adjustment]
    assert identified["overrides"][0]["reason"] == reason
    assert evidence_snapshot(run)["rows"][0]["locator_json"]["path"] == asset.path
