from __future__ import annotations

import csv
import io
import re
import zipfile
from xml.etree import ElementTree as ET

from gradellm.core.hashing import short_hash
from gradellm.exports.base import BaseExporter, ExportScope, register_exporter
from gradellm.exports.formats.spreadsheet import csv_text

POINTS_POSSIBLE = "    Points Possible"

CC_NS = {
    "": "http://www.imsglobal.org/xsd/imsccv1p3/imscp_v1p1",
    "lom": "http://ltsc.ieee.org/xsd/imsccv1p3/LOM/resource",
    "lomimscc": "http://ltsc.ieee.org/xsd/imsccv1p3/LOM/manifest",
    "xsi": "http://www.w3.org/2001/XMLSchema-instance",
}
CC_SCHEMA_LOCATION = " ".join(
    [
        "http://www.imsglobal.org/xsd/imsccv1p3/imscp_v1p1",
        "http://www.imsglobal.org/profile/cc/ccv1p3/ccv1p3_imscp_v1p2_v1p0.xsd",
        "http://ltsc.ieee.org/xsd/imsccv1p3/LOM/resource",
        "http://www.imsglobal.org/profile/cc/ccv1p3/LOM/ccv1p3_lomresource_v1p0.xsd",
        "http://ltsc.ieee.org/xsd/imsccv1p3/LOM/manifest",
        "http://www.imsglobal.org/profile/cc/ccv1p3/LOM/ccv1p3_lommanifest_v1p0.xsd",
    ]
)


def _assignments(snapshot: dict) -> list[dict]:
    seen: dict[str, dict] = {}
    for row in snapshot["rows"]:
        slug = row["assignment_slug"]
        entry = seen.setdefault(
            slug,
            {
                "slug": slug,
                "title": row["assignment_title"],
                "max_points": row["grade"]["max_points"],
                "external_id": "",
            },
        )
        entry["max_points"] = max(entry["max_points"], row["grade"]["max_points"])
    return list(seen.values())


def _external(row: dict, *names: str) -> str:
    ids = row["learner"].get("external_ids") or {}
    for name in names:
        if ids.get(name):
            return str(ids[name])
    return ""


def _split_name(display_name: str) -> tuple[str, str]:
    parts = (display_name or "").strip().rsplit(" ", 1)
    if len(parts) == 2:
        return parts[0], parts[1]
    return (parts[0] if parts else ""), ""


def _grade_value(row: dict, slug: str) -> str:
    if row["assignment_slug"] != slug or not row["grade"]["present"]:
        return ""
    return f"{row['grade']['points']:.2f}"


@register_exporter
class CanvasGradebookCsvExporter(BaseExporter):
    name = "lms.canvas"
    title = "Canvas gradebook CSV"
    scope = ExportScope.COHORT
    extension = "csv"
    media_type = "text/csv; charset=utf-8"

    def filename_for(self, snapshot: dict) -> str:
        return f"canvas-{snapshot['filename_stem']}.csv"

    def render(self, snapshot: dict) -> bytes:
        assignments = _assignments(snapshot)
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\r\n", quoting=csv.QUOTE_ALL)

        header = ["Student", "ID", "SIS User ID", "SIS Login ID", "Section"]
        header.extend(csv_text(self._column_title(entry)) for entry in assignments)
        writer.writerow(header)

        possible = [POINTS_POSSIBLE, "", "", "", ""]
        possible.extend(f"{entry['max_points']:.2f}" for entry in assignments)
        writer.writerow(possible)

        for row in snapshot["rows"]:
            learner = row["learner"]
            record = [
                csv_text(learner["display_name"]),
                csv_text(_external(row, "canvas", "canvas_user_id")),
                csv_text(_external(row, "sis", "sis_user_id")),
                csv_text(learner["email"] or _external(row, "login")),
                csv_text(_external(row, "section")),
            ]
            record.extend(_grade_value(row, entry["slug"]) for entry in assignments)
            writer.writerow(record)

        return buffer.getvalue().encode("utf-8-sig")

    def _column_title(self, entry: dict) -> str:
        return (
            f"{entry['title']} ({entry['external_id']})"
            if entry["external_id"]
            else entry["title"]
        )


@register_exporter
class MoodleGradebookCsvExporter(BaseExporter):
    name = "lms.moodle"
    title = "Moodle gradebook CSV"
    scope = ExportScope.COHORT
    extension = "csv"
    media_type = "text/csv; charset=utf-8"

    def filename_for(self, snapshot: dict) -> str:
        return f"moodle-{snapshot['filename_stem']}.csv"

    def render(self, snapshot: dict) -> bytes:
        assignments = _assignments(snapshot)
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\r\n", quoting=csv.QUOTE_ALL)

        header = ["First name", "Last name", "ID number", "Email address"]
        for entry in assignments:
            header.append(csv_text(entry["title"]))
            header.append(f"Feedback: {entry['title']}")
        writer.writerow(header)

        for row in snapshot["rows"]:
            learner = row["learner"]
            first, last = _split_name(learner["display_name"])
            record = [
                csv_text(first),
                csv_text(last),
                csv_text(_external(row, "moodle", "idnumber", "sis")),
                csv_text(learner["email"]),
            ]
            for entry in assignments:
                record.append(_grade_value(row, entry["slug"]))
                record.append(self._feedback(row, entry["slug"]))
            writer.writerow(record)

        return buffer.getvalue().encode("utf-8-sig")

    def _feedback(self, row: dict, slug: str) -> str:
        if row["assignment_slug"] != slug:
            return ""
        grade = row["grade"]
        if not grade["present"]:
            return ""
        verdict = "pass" if grade["passed"] else "fail"
        return (
            f"{grade['points']:.1f}/{grade['max_points']:.0f} "
            f"({grade['percentage']:.0f}%, {verdict}), "
            f"confidence {grade['confidence'] * 100:.0f}%"
        )


_NCNAME_UNSAFE = re.compile(r"[^A-Za-z0-9_.-]")


def _identifier(prefix: str, value: str) -> str:
    return f"{prefix}_{_NCNAME_UNSAFE.sub('_', value)}"[:64]


@register_exporter
class CommonCartridgeExporter(BaseExporter):
    name = "lms.common_cartridge"
    title = "IMS Common Cartridge 1.3"
    scope = ExportScope.PACKAGE
    extension = "imscc"
    media_type = "application/zip"

    def render(self, snapshot: dict) -> bytes:
        documents = snapshot["documents"]
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("imsmanifest.xml", self._manifest(snapshot, documents))
            for document in documents:
                archive.writestr(document["path"], document["text"])
        return buffer.getvalue()

    def _manifest(self, snapshot: dict, documents: list[dict]) -> bytes:
        for prefix, uri in CC_NS.items():
            ET.register_namespace(prefix, uri)

        default = CC_NS[""]
        manifest = ET.Element(
            f"{{{default}}}manifest",
            {
                "identifier": _identifier("M", snapshot["package_id"]),
                f"{{{CC_NS['xsi']}}}schemaLocation": CC_SCHEMA_LOCATION,
            },
        )

        metadata = ET.SubElement(manifest, f"{{{default}}}metadata")
        ET.SubElement(metadata, f"{{{default}}}schema").text = "IMS Common Cartridge"
        ET.SubElement(metadata, f"{{{default}}}schemaversion").text = "1.3.0"
        lom = ET.SubElement(metadata, f"{{{CC_NS['lomimscc']}}}lom")
        general = ET.SubElement(lom, f"{{{CC_NS['lomimscc']}}}general")
        title = ET.SubElement(general, f"{{{CC_NS['lomimscc']}}}title")
        string = ET.SubElement(title, f"{{{CC_NS['lomimscc']}}}string")
        string.set("language", snapshot.get("language") or "en")
        string.text = snapshot["title"]

        organizations = ET.SubElement(manifest, f"{{{default}}}organizations")
        organization = ET.SubElement(
            organizations,
            f"{{{default}}}organization",
            {"identifier": "O_root", "structure": "rooted-hierarchy"},
        )
        root_item = ET.SubElement(
            organization, f"{{{default}}}item", {"identifier": "LearningModules"}
        )
        resources = ET.SubElement(manifest, f"{{{default}}}resources")

        for document in documents:
            resource_id = _identifier("R", document["id"])
            item = ET.SubElement(
                root_item,
                f"{{{default}}}item",
                {"identifier": _identifier("I", document["id"]), "identifierref": resource_id},
            )
            ET.SubElement(item, f"{{{default}}}title").text = document["title"]

            resource = ET.SubElement(
                resources,
                f"{{{default}}}resource",
                {
                    "identifier": resource_id,
                    "type": "webcontent",
                    "href": document["path"],
                    "intendeduse": "unspecified",
                },
            )
            ET.SubElement(resource, f"{{{default}}}file", {"href": document["path"]})

        ET.indent(manifest, space="  ")
        return ET.tostring(manifest, encoding="utf-8", xml_declaration=True)


def package_document(title: str, text: str, *, path: str, identity: str = "") -> dict:
    return {
        "id": identity or short_hash(path),
        "title": title,
        "path": path,
        "text": text,
    }
