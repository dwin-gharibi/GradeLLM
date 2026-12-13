from __future__ import annotations

from functools import cached_property

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from gradellm.api.permissions import HasTenant, RequirePermission
from gradellm.graders.extensions import enabled, local_inspector, manifest
from gradellm.graders.models import (
    SKILLS,
    GraderProfile,
    SandboxProfile,
    extension_tool,
    tool_risk,
    validate_allowlist,
    validate_skills,
)
from gradellm.tenancy.services import record_audit
from gradellm.tools.base import tools_for_skills
from gradellm.tools.inspections import MAX_INPUT, inspectors


class GraderProfileSerializer(serializers.ModelSerializer):
    sandbox_profile = serializers.PrimaryKeyRelatedField(
        queryset=SandboxProfile.objects.none(),
        required=False,
        allow_null=True,
        pk_field=serializers.UUIDField(),
    )
    sandbox_title = serializers.CharField(
        source="sandbox_profile.title", read_only=True, default=""
    )
    tool_allowlist = serializers.ListField(
        child=serializers.CharField(trim_whitespace=False), required=False, allow_null=True
    )
    tools = serializers.SerializerMethodField()
    risk = serializers.SerializerMethodField()
    model_call_limit = serializers.IntegerField(read_only=True, allow_null=True)

    class Meta:
        model = GraderProfile
        fields = (
            "id",
            "slug",
            "title",
            "description",
            "brief",
            "skills",
            "tool_allowlist",
            "sandbox_mode",
            "sandbox_profile",
            "sandbox_title",
            "harness",
            "model_call_limit",
            "triggers",
            "model",
            "max_steps",
            "is_active",
            "tools",
            "risk",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "tools", "risk", "created_at", "updated_at")

    def get_fields(self):
        fields = super().get_fields()
        tenant = getattr(self.context.get("request"), "tenant", None)
        if tenant:
            fields["sandbox_profile"].queryset = SandboxProfile.objects.filter(tenant=tenant)
        return fields

    @cached_property
    def active_extensions(self) -> set[str]:
        return {ext.name for ext in enabled(self.context["request"].tenant).only("id", "kind")}

    def get_tools(self, profile: GraderProfile) -> list[str]:
        if any(extension_tool(skill) for skill in profile.skills):
            return list(profile.tool_names(active_extensions=self.active_extensions))
        return list(profile.tool_names())

    def get_risk(self, profile: GraderProfile) -> str:
        return tool_risk(tuple(self.get_tools(profile)))

    def validate_skills(self, value):
        try:
            validate_skills(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages) from exc
        return value

    def validate(self, attrs):
        if self.instance is not None and self.partial and attrs == {"is_active": False}:
            return attrs
        target = attrs.get("sandbox_profile", getattr(self.instance, "sandbox_profile", None))
        mode = attrs.get("sandbox_mode", getattr(self.instance, "sandbox_mode", "shared"))
        if target is not None:
            tenant = self.context["request"].tenant
            target = (
                SandboxProfile.objects.select_for_update()
                .filter(pk=target.pk, tenant=tenant, is_active=True)
                .first()
            )
            if mode != "isolated" or target is None or not target.driver(tenant.slug):
                raise serializers.ValidationError(
                    {
                        "sandbox_profile": "Choose an active, configured sandbox in isolated mode."
                    }
                )
            attrs["sandbox_profile"] = target
        previous = getattr(self.instance, "skills", [])
        previous_tools = getattr(self.instance, "tool_allowlist", None)
        skills = attrs.get("skills", previous)
        tools = attrs.get("tool_allowlist", previous_tools)
        try:
            validate_allowlist(tools, skills)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"tool_allowlist": exc.messages}) from exc
        if "tool_allowlist" in attrs and tools is not None:
            attrs["tool_allowlist"] = list(dict.fromkeys(tools))

        for skill in skills:
            tool = extension_tool(skill)
            if not tool or skill in self.active_extensions:
                continue
            if skill not in previous or (
                previous_tools is not None
                and tool not in previous_tools
                and (tools is None or tool in tools)
            ):
                raise serializers.ValidationError(
                    {"skills": "Select an active extension in this workspace."}
                )
        return attrs

    def validate_triggers(self, value):
        if (
            not isinstance(value, list)
            or len(value) > 32
            or any(not isinstance(v, str) or not v.strip() or len(v) > 100 for v in value)
        ):
            raise serializers.ValidationError(
                "Use up to 32 keywords, each 1–100 characters long."
            )
        return list(dict.fromkeys(v.strip().lower() for v in value))

    def validate_max_steps(self, value: int) -> int:
        if value < 3:
            raise serializers.ValidationError("Allow at least three steps.")
        if value > 80:
            raise serializers.ValidationError(
                "80 is the most this platform will run. Past that an agent is "
                "exploring rather than reviewing, and it costs accordingly."
            )
        return value

    def validate_brief(self, value: str) -> str:
        if len(value.strip()) < 40:
            raise serializers.ValidationError(
                "a brief this short will not steer a model. Say what the "
                "reviewer looks at, in what order, and what counts as a finding."
            )
        return value


class GraderProfileViewSet(viewsets.ModelViewSet):
    queryset = GraderProfile.objects.none()
    serializer_class = GraderProfileSerializer
    permission_classes = [HasTenant, RequirePermission("rubric.read")]
    filterset_fields = ["is_active"]
    search_fields = ["slug", "title", "description"]

    WRITE_ACTIONS = frozenset({"create", "update", "partial_update", "destroy"})

    def get_permissions(self):
        if self.action in self.WRITE_ACTIONS:
            return [HasTenant(), RequirePermission("rubric.write")()]
        return super().get_permissions()

    def get_queryset(self):
        profiles = GraderProfile.objects.filter(tenant=self.request.tenant)
        if self.action in {"update", "partial_update", "destroy"}:
            return profiles.select_for_update()
        return profiles.select_related("sandbox_profile")

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        return super().create(request, *args, **kwargs)

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        return super().update(request, *args, **kwargs)

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        return super().destroy(request, *args, **kwargs)

    @transaction.atomic
    def perform_create(self, serializer):
        try:
            profile = serializer.save(tenant=self.request.tenant)
        except IntegrityError as exc:
            raise serializers.ValidationError(
                {"slug": "this tenant already has a reviewer with that name"}
            ) from exc
        self._audit("grader.profile.created", profile)

    def perform_update(self, serializer):
        try:
            profile = serializer.save()
        except IntegrityError as exc:
            raise serializers.ValidationError(
                {"slug": "this tenant already has a reviewer with that name"}
            ) from exc
        self._audit("grader.profile.updated", profile)

    def perform_destroy(self, instance):
        self._audit("grader.profile.deleted", instance)
        instance.delete()

    def _audit(self, action_name: str, profile: GraderProfile) -> None:
        tools = profile.tool_names()
        record_audit(
            tenant=self.request.tenant,
            action=action_name,
            actor=self.request.user,
            target=profile,
            payload={
                "slug": profile.slug,
                "skills": list(profile.skills or []),
                "sandbox_mode": profile.sandbox_mode,
                "sandbox_profile": str(profile.sandbox_profile_id)
                if profile.sandbox_profile_id
                else None,
                "sandbox_title": profile.sandbox_profile.title
                if profile.sandbox_profile_id
                else "",
                "harness": profile.harness,
                "model_call_limit": profile.model_call_limit,
                "tool_allowlist": profile.tool_allowlist,
                "tools": list(tools),
                "risk": tool_risk(tools),
            },
        )

    @action(detail=True, methods=["get"])
    def preview(self, request, pk=None):
        from gradellm.agents.models import default_model_spec
        from gradellm.agents.subagents import from_profile

        profile = self.get_object()
        specialist = from_profile(profile)
        tools = specialist.tool_names()
        return Response(
            {
                "system_prompt": specialist.system_prompt,
                "tools": list(tools),
                "tool_allowlist": profile.tool_allowlist,
                "sandbox_mode": profile.sandbox_mode,
                "sandbox_profile": str(profile.sandbox_profile_id)
                if profile.sandbox_profile_id
                else None,
                "sandbox_title": profile.sandbox_profile.title
                if profile.sandbox_profile_id
                else "",
                "harness": profile.harness,
                "model_call_limit": profile.model_call_limit,
                "model": profile.model or default_model_spec(),
                "max_steps": profile.max_steps,
                "risk": tool_risk(tools),
                "runs_when": (
                    list(profile.triggers)
                    if profile.triggers
                    else "only when a rubric names it"
                ),
            }
        )


class SkillCatalogueResult(serializers.Serializer):
    skills = serializers.ListField(child=serializers.DictField())
    inspectors = serializers.ListField(child=serializers.DictField())
    built_in = serializers.ListField(child=serializers.DictField())


class SkillCatalogueView(APIView):
    permission_classes = [HasTenant, RequirePermission("rubric.read")]

    @extend_schema(responses=SkillCatalogueResult)
    def get(self, request):
        extensions = list(enabled(request.tenant))
        custom = [local_inspector(ext) for ext in extensions if ext.kind != "mcp"]
        return Response(
            {
                "skills": [
                    {
                        "name": name,
                        "label": spec["label"],
                        "detail": spec["detail"],
                        "risk": spec["risk"],
                        "tools": list(spec["tools"]),
                        "tool_specs": [
                            tool.as_dict()
                            for tool in sorted(
                                tools_for_skills([name]), key=lambda spec: spec.name
                            )
                        ],
                        "requires": list(spec.get("requires", ())),
                    }
                    for name, spec in SKILLS.items()
                ]
                + [
                    {
                        "name": ext.name,
                        "label": ext.title,
                        "detail": ext.description,
                        "risk": tool.risk,
                        "tools": [tool.name],
                        "tool_specs": [tool.as_dict()],
                        "requires": ["read"],
                    }
                    for ext in extensions
                    for tool in (manifest(ext),)
                ],
                "built_in": _built_in_profiles(),
                "inspectors": [
                    {
                        "name": spec.name,
                        "tool": spec.tool,
                        "title": spec.title,
                        "description": spec.description,
                        "filename": spec.filename,
                        "sample": spec.sample,
                    }
                    for spec in [*inspectors.all(), *custom]
                ],
            }
        )


class InspectionText(serializers.CharField):
    def to_internal_value(self, data):
        if not isinstance(data, str):
            self.fail("invalid")
        return super().to_internal_value(data)


class SkillPreviewSerializer(serializers.Serializer):
    skill = serializers.CharField(max_length=40)
    text = InspectionText(max_length=MAX_INPUT, trim_whitespace=False)


class SkillPreviewResult(serializers.Serializer):
    skill = serializers.CharField()
    tool = serializers.CharField()
    findings = serializers.ListField(child=serializers.CharField())


class SkillPreviewView(APIView):
    permission_classes = [HasTenant, RequirePermission("rubric.read")]

    @extend_schema(request=SkillPreviewSerializer, responses=SkillPreviewResult)
    def post(self, request):
        form = SkillPreviewSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        name = form.validated_data["skill"]
        spec = inspectors.try_get(name)
        if extension_tool(name).startswith("inspect_custom_"):
            ext = (
                enabled(request.tenant)
                .filter(pk=name[7:], kind__in=("skill", "plugin"))
                .first()
            )
            spec = local_inspector(ext) if ext else None
        if spec is None:
            raise serializers.ValidationError({"skill": "Choose a read-only inspection."})
        try:
            rows = spec.run(form.validated_data["text"])
        except ValueError as exc:
            raise serializers.ValidationError({"text": str(exc)}) from exc
        return Response({"skill": spec.name, "tool": spec.tool, "findings": rows})


def _built_in_profiles() -> list[dict]:
    from gradellm.agents.subagents import SPECIALISTS

    return [
        {
            "slug": specialist.name,
            "title": specialist.name.replace("_", " ").title(),
            "description": specialist.description,
            "brief": specialist.brief,
            "skills": _skills_for(specialist),
            "triggers": list(specialist.triggers),
        }
        for specialist in SPECIALISTS
    ]


def _skills_for(specialist) -> list[str]:
    skills = ["read"]
    if specialist.grants_execution:
        skills.append("execute")
    if specialist.grants_probe_writes:
        skills.append("probe")
    return skills


__all__ = ["GraderProfileViewSet", "SkillCatalogueView"]
