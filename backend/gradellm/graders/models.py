from __future__ import annotations

import re

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from gradellm.agents.research import RESEARCH_SKILLS
from gradellm.core.models import TenantBaseModel

SKILLS: dict[str, dict] = {
    **RESEARCH_SKILLS,
    "read": {
        "label": "Read the submission",
        "detail": (
            "List files, read them, glob and grep, and see what kind each file was "
            "detected as. Cannot run anything."
        ),
        "tools": ("ls", "read_file", "glob", "grep", "list_assets"),
        "risk": "none",
    },
    "inspect": {
        "label": "See what the platform already found",
        "detail": (
            "Read the evidence other steps recorded, read the criterion and its "
            "score anchors, and have a file read by the workers that understand its "
            "format. A reviewer with this does not re-derive a fact the pipeline "
            "already established, and can reason about a workbook or a mesh it "
            "cannot open itself."
        ),
        "tools": ("inspect_asset", "read_evidence", "read_criterion"),
        "risk": "none",
        "requires": ("read",),
    },
    "execute": {
        "label": "Run the submission",
        "detail": (
            "Execute commands in the sandbox. The sandbox has no network, drops "
            "every capability and runs as a non-root user, but this is still "
            "running a stranger's code."
        ),
        "tools": ("run_command", "run_tests"),
        "risk": "elevated",
    },
    "browser": {
        "label": "Test a web page",
        "detail": "Open a submitted HTML page in isolated Chromium and test forms, text and mobile layouts. Requires a visual worker.",
        "tools": ("test_browser",),
        "risk": "elevated",
        "requires": ("read",),
    },
    "desktop": {
        "label": "Interact with a graphical desktop",
        "detail": "Run a submitted GUI on a disposable display. Click, type and record screenshots for reviewers. Requires a visual worker.",
        "tools": ("desktop",),
        "risk": "high",
        "requires": ("read", "execute"),
    },
    "probe": {
        "label": "Write its own tests",
        "detail": (
            "Create files under gradellm_probe/ and run them. For a reviewer that "
            "has to check a case the submission's own tests miss."
        ),
        "tools": ("write_probe_test",),
        "risk": "elevated",
        "requires": ("execute",),
    },
    "edit": {
        "label": "Manage its own scratch files",
        "detail": (
            "Write, edit and delete files under gradellm_probe/, for a reviewer "
            "that needs more than one probe file or wants to revise one. The "
            "submission itself is never writable: it is the evidence behind the "
            "grade, and a reviewer that changes the work is no longer describing "
            "it. Writes outside the probe directory are refused."
        ),
        "tools": ("edit_file", "write_file"),
        "risk": "high",
        "requires": ("read", "execute"),
    },
}

DEFAULT_SKILLS = ["read"]
FOCUSED_MODEL_CALL_LIMIT = 3
READ_ONLY_EXCLUSIONS = frozenset(
    {
        "run_command",
        "run_tests",
        "write_probe_test",
        "edit_file",
        "write_file",
        "test_browser",
        "desktop",
    }
)


def extension_tool(skill):
    if re.fullmatch(r"custom_[0-9a-f]{32}", skill):
        return f"inspect_{skill}"
    if re.fullmatch(r"remote_[0-9a-f]{32}", skill):
        return f"mcp_{skill[7:]}"
    return ""


def validate_skills(value) -> None:
    if not isinstance(value, list):
        raise ValidationError("skills must be a list")

    if any(not isinstance(name, str) for name in value):
        raise ValidationError("Each skill must be a name.")
    unknown = [name for name in value if name not in SKILLS and not extension_tool(name)]
    if unknown:
        raise ValidationError(
            f"unknown skill(s): {', '.join(sorted(unknown))}. "
            f"Available: {', '.join(sorted(SKILLS))}"
        )

    held = set(value)
    for name in value:
        missing = [
            need
            for need in SKILLS.get(name, {"requires": ("read",)}).get("requires", ())
            if need not in held
        ]
        if missing:
            raise ValidationError(
                f"'{name}' needs {', '.join(missing)} as well - without it the "
                "reviewer can start a job it cannot finish"
            )


def skill_tools(skills) -> tuple[str, ...]:
    names: list[str] = []
    for skill in skills or DEFAULT_SKILLS:
        if tool := extension_tool(skill):
            names.append(tool)
        else:
            names.extend(SKILLS.get(skill, {}).get("tools", ()))
    return tuple(dict.fromkeys(names))


def validate_allowlist(value, skills) -> None:
    if value is None:
        return
    if not isinstance(value, list) or any(not isinstance(name, str) for name in value):
        raise ValidationError("Choose a list of tool names or leave it unset.")
    unknown = set(value).difference(skill_tools(skills))
    if unknown:
        raise ValidationError(
            f"The selected skills do not grant these tools: {', '.join(sorted(unknown))}."
        )


def tool_risk(tools: tuple[str, ...]) -> str:
    allowed = set(tools)
    risks = [spec["risk"] for spec in SKILLS.values() if allowed.intersection(spec["tools"])]
    if any(name.startswith("mcp_") for name in allowed):
        risks.append("elevated")
    return max(risks, key=("none", "elevated", "high").index, default="none")


class SandboxProfile(TenantBaseModel):
    title = models.CharField(max_length=128)
    provider = models.CharField(
        max_length=16,
        choices=[
            ("docker", "Docker"),
            ("vm", "VM"),
            ("opensandbox", "OpenSandbox"),
            ("cubesandbox", "CubeSandbox"),
            ("kubernetes", "Kubernetes"),
            ("custom", "Custom"),
        ],
    )
    target = models.SlugField(max_length=64)
    timeout_s = models.PositiveSmallIntegerField(
        default=60, validators=[MinValueValidator(1), MaxValueValidator(3600)]
    )
    memory_mb = models.PositiveSmallIntegerField(
        default=512, validators=[MinValueValidator(64), MaxValueValidator(8192)]
    )
    cpus = models.FloatField(
        default=0.5, validators=[MinValueValidator(0.1), MaxValueValidator(8)]
    )
    max_commands = models.PositiveSmallIntegerField(
        default=20, validators=[MinValueValidator(1), MaxValueValidator(200)]
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("title", "id")
        constraints = [
            models.UniqueConstraint(
                fields=("tenant", "title"), name="unique_sandbox_per_tenant"
            )
        ]

    def driver(self, workspace: str) -> str:
        from gradellm.graders.sandbox_targets import resolve_driver

        return resolve_driver(self.provider, self.target, workspace)


class GraderProfile(TenantBaseModel):
    sandbox_profile = models.ForeignKey(
        SandboxProfile,
        null=True,
        blank=True,
        related_name="reviewers",
        on_delete=models.PROTECT,
    )
    slug = models.SlugField(max_length=64)
    title = models.CharField(max_length=128)

    description = models.TextField(
        help_text="What this reviewer is for. The planner reads this to decide when to use it."
    )

    brief = models.TextField(help_text="How the reviewer is briefed. Its system prompt.")

    skills = models.JSONField(default=list, blank=True, validators=[validate_skills])

    tool_allowlist = models.JSONField(null=True, blank=True, default=None)
    sandbox_mode = models.CharField(
        max_length=12,
        choices=[("shared", "Shared"), ("isolated", "Isolated"), ("read_only", "Read only")],
        default="shared",
    )
    harness = models.CharField(
        max_length=12,
        choices=[("standard", "Standard"), ("focused", "Focused")],
        default="standard",
    )

    triggers = models.JSONField(default=list, blank=True)

    model = models.CharField(max_length=128, blank=True)

    max_steps = models.PositiveSmallIntegerField(default=24)

    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("slug",)
        constraints = [
            models.UniqueConstraint(
                fields=("tenant", "slug"), name="uniq_grader_profile_tenant_slug"
            )
        ]

    def __str__(self) -> str:
        return f"{self.slug} ({self.tenant_id})"

    def clean(self):
        super().clean()
        if self.sandbox_profile_id and (
            self.sandbox_mode != "isolated" or self.sandbox_profile.tenant_id != self.tenant_id
        ):
            raise ValidationError(
                {"sandbox_profile": "Select a private sandbox in this workspace."}
            )
        try:
            validate_skills(self.skills)
        except ValidationError as exc:
            raise ValidationError({"skills": exc.messages}) from exc
        try:
            validate_allowlist(self.tool_allowlist, self.skills)
        except ValidationError as exc:
            raise ValidationError({"tool_allowlist": exc.messages}) from exc

    def tool_names(self, *, active_extensions: set[str] | None = None) -> tuple[str, ...]:
        names = skill_tools(self.skills)
        if self.tool_allowlist is not None:
            if not isinstance(self.tool_allowlist, list):
                return ()
            selected = {name for name in self.tool_allowlist if isinstance(name, str)}
            names = tuple(name for name in names if name in selected)
        if self.sandbox_mode == "read_only":
            names = tuple(name for name in names if name not in READ_ONLY_EXCLUSIONS)

        extensions = {
            tool: skill
            for skill in self.skills or []
            if (tool := extension_tool(skill)) and tool in names
        }
        if not extensions:
            return names
        if active_extensions is None:
            active_extensions = {
                ext.name
                for ext in WorkspaceExtension.objects.filter(
                    tenant_id=self.tenant_id,
                    is_active=True,
                    pk__in=[skill[7:] for skill in extensions.values()],
                ).only("id", "kind")
            }
        return tuple(
            name
            for name in names
            if name not in extensions or extensions[name] in active_extensions
        )

    @property
    def model_call_limit(self) -> int | None:
        return FOCUSED_MODEL_CALL_LIMIT if self.harness == "focused" else None

    @property
    def grants_execution(self) -> bool:
        return bool({"run_command", "run_tests"}.intersection(self.tool_names()))

    @property
    def risk(self) -> str:
        return tool_risk(self.tool_names())


__all__ = [
    "DEFAULT_SKILLS",
    "FOCUSED_MODEL_CALL_LIMIT",
    "SKILLS",
    "GraderProfile",
    "validate_skills",
]


class WorkspaceExtension(TenantBaseModel):
    kind = models.CharField(
        max_length=12, choices=[("skill", "Skill"), ("plugin", "Plugin"), ("mcp", "MCP")]
    )
    title = models.CharField(max_length=96)
    description = models.CharField(max_length=480)
    sample = models.TextField(blank=True)
    instructions = models.TextField(max_length=4096, blank=True)
    terms = models.JSONField(default=list, blank=True)
    avoid_terms = models.JSONField(default=list, blank=True)
    match_mode = models.CharField(
        max_length=12,
        choices=[("substring", "Substring"), ("whole_word", "Whole word")],
        default="substring",
    )
    case_sensitive = models.BooleanField(default=False)
    checks = models.JSONField(default=list, blank=True)
    endpoint = models.URLField(max_length=1024, blank=True)
    remote_tool = models.CharField(max_length=128, blank=True)
    arguments = models.JSONField(default=dict, blank=True)
    encrypted_token = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("title", "id")
        constraints = [
            models.UniqueConstraint(
                fields=("tenant", "title"), name="uniq_extension_title_per_tenant"
            )
        ]

    @property
    def name(self):
        prefix = "remote" if self.kind == "mcp" else "custom"
        return f"{prefix}_{self.pk.hex}"

    @property
    def tool(self):
        return extension_tool(self.name)


class JudgeProfile(TenantBaseModel):
    class Mode(models.TextChoices):
        BALANCED = "balanced", "Balanced"
        STRICT = "strict", "Strict"
        GENEROUS = "generous", "Generous"
        EDUCATIONAL = "educational", "Educational"

    slug = models.SlugField(max_length=64)
    title = models.CharField(max_length=128)
    base_judge = models.CharField(max_length=64)
    instructions = models.TextField(max_length=4096)
    mode = models.CharField(max_length=16, choices=Mode.choices, default=Mode.BALANCED)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("title", "slug")
        constraints = [
            models.UniqueConstraint(
                fields=("tenant", "slug"), name="uniq_judge_profile_tenant_slug"
            )
        ]

    def __str__(self) -> str:
        return self.title
