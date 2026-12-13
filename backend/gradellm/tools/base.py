from __future__ import annotations

from dataclasses import dataclass, field

from gradellm.core.registry import Registry

RISK_ORDER = ("none", "elevated", "high")


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    title: str
    summary: str
    risk: str = "none"
    requires_sandbox: bool = False
    scope: str = ""
    parameters: dict = field(default_factory=dict)
    granted_by: tuple[str, ...] = ()

    def as_dict(self) -> dict:
        return {
            "name": self.name,
            "title": self.title,
            "summary": self.summary,
            "risk": self.risk,
            "requires_sandbox": self.requires_sandbox,
            "scope": self.scope,
            "parameters": self.parameters,
            "granted_by": list(self.granted_by),
        }


tool_registry: Registry[ToolSpec] = Registry("tool")


def register_tool(spec: ToolSpec) -> ToolSpec:
    tool_registry.register(spec.name, spec, risk=spec.risk, scope=spec.scope)
    return spec


def tools_for_skills(skills) -> list[ToolSpec]:
    held = set(skills or [])
    return [
        spec
        for spec in sorted(tool_registry.all(), key=lambda s: s.name)
        if held & set(spec.granted_by)
    ]


def highest_risk(specs) -> str:
    risks = [spec.risk for spec in specs if spec.risk in RISK_ORDER]
    return max(risks, key=RISK_ORDER.index) if risks else "none"


__all__ = [
    "RISK_ORDER",
    "ToolSpec",
    "highest_risk",
    "register_tool",
    "tool_registry",
    "tools_for_skills",
]
