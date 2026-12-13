from __future__ import annotations

from contextlib import ExitStack
from dataclasses import replace

from gradellm.agents.backend import SandboxSessionBackend
from gradellm.core.exceptions import JudgeError
from gradellm.graders.sandbox_targets import bounded_limits
from gradellm.sandbox.base import sandbox_registry
from gradellm.sandbox.providers import session_for_assets
from gradellm.tools.actions import ToolContext


class AgentWorkspaces:
    def __init__(self, shared: SandboxSessionBackend, context: ToolContext, stack: ExitStack):
        self.shared = shared
        self.context = context
        self.stack = stack
        self._private: dict[str, SandboxSessionBackend] = {}

    def for_reviewer(self, name: str, mode: str, profile_id: str = "") -> SandboxSessionBackend:
        if mode in {"shared", "read_only"} and not profile_id:
            return self.shared
        if mode != "isolated" or not self.context.assets:
            raise JudgeError(f"Cannot prepare the requested sandbox for {name}.")
        if name not in self._private:
            parent = self.shared.session
            provider = parent.provider
            limits = replace(parent.limits, network=False)
            if profile_id:
                from gradellm.graders.models import SandboxProfile

                workspace = self.context.tenant_slug
                profile = SandboxProfile.objects.filter(
                    pk=profile_id, tenant__slug=workspace, is_active=True
                ).first()
                provider = profile.driver(workspace) if profile else ""
                driver = sandbox_registry.try_get(provider) if provider else None
                if (
                    not profile
                    or not driver
                    or not driver.is_isolated
                    or (provider == "docker" and parent.provider != "docker")
                ):
                    raise JudgeError(f"The approved sandbox for {name} is unavailable.")
                limits = bounded_limits(profile, limits)
            copy = session_for_assets(
                self.context.assets,
                provider=provider,
                limits=limits,
                tenant_slug=self.context.tenant_slug,
            )
            if copy is None:
                raise JudgeError(f"The separate sandbox for {name} is unavailable.")
            session = self.stack.enter_context(copy)
            session.share_command_budget(parent)
            self._private[name] = self.shared.for_session(session)
        return self._private[name]
