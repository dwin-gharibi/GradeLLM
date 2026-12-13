from __future__ import annotations

from gradellm.agents.research import RESEARCH_SKILLS
from gradellm.tools.base import ToolSpec, register_tool
from gradellm.tools.inspections import BUILTIN_INSPECTORS, register_inspector

PROBE_DIR = "gradellm_probe"

BUILTIN: tuple[ToolSpec, ...] = (
    *(
        ToolSpec(
            name=name,
            title=f"{spec['label']} · {name.rsplit('_',1)[-1].title()}",
            summary=spec["detail"],
            risk="elevated",
            requires_sandbox=False,
            granted_by=(skill,),
            parameters={
                "type": "object",
                "properties": {arg: {"type": "string"}},
                "required": [arg],
            },
        )
        for skill, spec in RESEARCH_SKILLS.items()
        for name in spec["tools"]
        for arg in ["query" if skill == "web_search" else "url"]
    ),
    ToolSpec(
        name="test_browser",
        title="Check a web page",
        summary="Interact with a submitted page in offline Chromium.",
        risk="elevated",
        requires_sandbox=True,
        granted_by=("browser",),
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "steps": {"type": "array"},
                "width": {"type": "integer"},
                "height": {"type": "integer"},
            },
        },
    ),
    ToolSpec(
        name="desktop",
        title="Control an isolated desktop",
        summary="Exercise a desktop application on a private virtual display.",
        risk="high",
        requires_sandbox=True,
        granted_by=("desktop",),
        parameters={
            "type": "object",
            "properties": {"action": {"type": "string"}},
            "required": ["action"],
        },
    ),
    ToolSpec(
        name="ls",
        title="List a directory",
        summary="List the files and directories under a path in the submission.",
        risk="none",
        requires_sandbox=False,
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
        granted_by=("read",),
    ),
    ToolSpec(
        name="read_file",
        title="Read a file",
        summary="Read a file from the submission, optionally from an offset.",
        risk="none",
        requires_sandbox=False,
        parameters={
            "type": "object",
            "properties": {
                "file_path": {"type": "string"},
                "offset": {"type": "integer", "default": 0},
                "limit": {"type": "integer", "default": 2000},
            },
            "required": ["file_path"],
        },
        granted_by=("read",),
    ),
    ToolSpec(
        name="glob",
        title="Find files by pattern",
        summary="Match paths in the submission against a glob.",
        risk="none",
        requires_sandbox=False,
        parameters={
            "type": "object",
            "properties": {"pattern": {"type": "string"}, "path": {"type": "string"}},
            "required": ["pattern"],
        },
        granted_by=("read",),
    ),
    ToolSpec(
        name="grep",
        title="Search file contents",
        summary="Search the submission for a regular expression.",
        risk="none",
        requires_sandbox=False,
        parameters={
            "type": "object",
            "properties": {
                "pattern": {"type": "string"},
                "path": {"type": "string"},
                "glob": {"type": "string"},
            },
            "required": ["pattern"],
        },
        granted_by=("read",),
    ),
    ToolSpec(
        name="list_assets",
        title="List the submission",
        summary=(
            "Every file in the submission with the kind it was detected as and its "
            "size. What ls cannot tell you: that budget.xlsx is a spreadsheet rather "
            "than a zip."
        ),
        risk="none",
        requires_sandbox=False,
        parameters={"type": "object", "properties": {}},
        granted_by=("read",),
    ),
    ToolSpec(
        name="inspect_asset",
        title="Have a file read for you",
        summary=(
            "Run the workers that accept this file's kind and return what they "
            "found. The way to read a workbook, a deck, an archive, a mesh or a "
            "drawing, none of which is text."
        ),
        risk="none",
        requires_sandbox=False,
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
        granted_by=("inspect",),
    ),
    ToolSpec(
        name="read_evidence",
        title="Read what is already established",
        summary=(
            "The evidence other steps have already recorded for this criterion. "
            "Argue from it rather than re-deriving it, and never contradict a "
            "deterministic result without saying why."
        ),
        risk="none",
        requires_sandbox=False,
        parameters={
            "type": "object",
            "properties": {"prefix": {"type": "string"}},
        },
        granted_by=("inspect",),
    ),
    ToolSpec(
        name="read_criterion",
        title="Read the criterion",
        summary=(
            "The criterion being judged: its description, its guidance, its score "
            "anchors, and whether failing it fails the submission."
        ),
        risk="none",
        requires_sandbox=False,
        parameters={"type": "object", "properties": {}},
        granted_by=("inspect",),
    ),
    ToolSpec(
        name="run_command",
        title="Run a command",
        summary=(
            "Execute a shell command in the sandbox. The working directory persists "
            "between calls and there is no network. This runs a stranger's code."
        ),
        risk="elevated",
        requires_sandbox=True,
        parameters={
            "type": "object",
            "properties": {
                "command": {"type": "string"},
                "timeout": {"type": "integer"},
            },
            "required": ["command"],
        },
        granted_by=("execute",),
    ),
    ToolSpec(
        name="run_tests",
        title="Run the defined tests",
        summary=(
            "Run the test suites an instructor defined for this assignment and "
            "return a pass or fail per case with the reason. Knows the commands, "
            "the working directory and the expectations, so you do not have to "
            "guess them."
        ),
        risk="elevated",
        requires_sandbox=True,
        parameters={
            "type": "object",
            "properties": {"suite": {"type": "string"}},
        },
        granted_by=("execute",),
    ),
    ToolSpec(
        name="write_probe_test",
        title="Write a probe test",
        summary=(
            f"Write a file under {PROBE_DIR}/ to test something the submission's own "
            "tests do not cover. The path is forced into that directory."
        ),
        risk="elevated",
        requires_sandbox=True,
        scope="probe",
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
            "required": ["path", "content"],
        },
        granted_by=("probe",),
    ),
    ToolSpec(
        name="write_file",
        title="Write a file",
        summary=(
            f"Write a file anywhere under {PROBE_DIR}/. Writes outside it are refused: "
            "the submission is evidence and is never modified."
        ),
        risk="high",
        requires_sandbox=True,
        scope="probe",
        parameters={
            "type": "object",
            "properties": {"file_path": {"type": "string"}, "content": {"type": "string"}},
            "required": ["file_path", "content"],
        },
        granted_by=("edit",),
    ),
    ToolSpec(
        name="edit_file",
        title="Edit a file",
        summary=(
            f"Replace a string in a file under {PROBE_DIR}/. Edits outside it are "
            "refused for the same reason writes are."
        ),
        risk="high",
        requires_sandbox=True,
        scope="probe",
        parameters={
            "type": "object",
            "properties": {
                "file_path": {"type": "string"},
                "old_string": {"type": "string"},
                "new_string": {"type": "string"},
                "replace_all": {"type": "boolean", "default": False},
            },
            "required": ["file_path", "old_string", "new_string"],
        },
        granted_by=("edit",),
    ),
)

for spec in BUILTIN:
    register_tool(spec)


for inspector in BUILTIN_INSPECTORS:
    register_inspector(inspector)


__all__ = ["BUILTIN", "PROBE_DIR"]
