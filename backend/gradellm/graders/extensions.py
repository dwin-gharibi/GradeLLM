from __future__ import annotations

import json
import re

from django.db import IntegrityError, transaction
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from gradellm.api.permissions import HasTenant, RequirePermission
from gradellm.graders import mcp
from gradellm.graders.models import GraderProfile, WorkspaceExtension
from gradellm.tenancy.models import Tenant
from gradellm.tenancy.services import record_audit
from gradellm.tools.base import ToolSpec
from gradellm.tools.inspections import MAX_ROWS, Inspector, inspectors


def enabled(tenant):
    return WorkspaceExtension.objects.filter(tenant=tenant, is_active=True).defer(
        "encrypted_token", "arguments", "endpoint"
    )


def manifest(ext):
    remote = ext.kind == "mcp"
    return ToolSpec(
        name=ext.tool,
        title=ext.title,
        summary=ext.description,
        scope="reference" if remote else "submission",
        risk="elevated" if remote else "none",
        granted_by=(ext.name,),
        parameters={
            "type": "object",
            "properties": {} if remote else {"path": {"type": "string"}},
            "required": [] if remote else ["path"],
        },
    )


def _term_findings(skill, text):
    source = text if skill.case_sensitive else text.casefold()
    rows = []
    for avoided, terms in ((False, skill.terms), (True, skill.avoid_terms)):
        for term in terms:
            value = term if skill.case_sensitive else term.casefold()
            if skill.match_mode == "whole_word":
                matches = re.finditer(r"(?<!\w)" + re.escape(value) + r"(?!\w)", source)
                first = next(matches, None)
                index = first.start() if first else -1
                count = 1 + sum(1 for _ in matches) if first else 0
            else:
                index = source.find(value)
                count = source.count(value)
            if index < 0:
                status = "Absent as requested" if avoided else "Missing"
                rows.append(f"{status} · {term}")
            else:
                line = source.count("\n", 0, index) + 1
                prefix = "Avoid · " if avoided else ""
                rows.append(f"{prefix}Line {line} · {term} · {count} found")
    return rows


def _plugin_checks(tenant_id, checks):
    if not 1 <= len(checks) <= 4 or len(set(checks)) != len(checks):
        raise ValueError("Choose 1–4 distinct inspections or workspace skills.")
    ids = [key[7:] for key in checks if re.fullmatch(r"custom_[0-9a-f]{32}", key)]
    skills = {
        skill.name: skill
        for skill in WorkspaceExtension.objects.filter(
            tenant_id=tenant_id, kind="skill", is_active=True, pk__in=ids
        ).only("id", "kind", "title", "terms", "avoid_terms", "case_sensitive", "match_mode")
    }
    resolved = []
    for key in checks:
        if key.startswith(("custom_", "remote_")):
            spec = skills.get(key)
        else:
            spec = inspectors.try_get(key)
        if spec is None:
            raise ValueError("Choose installed inspections or active skills in this workspace.")
        resolved.append(spec)
    return resolved


def local_inspector(ext, *, draft=False):
    if ext.kind not in {"plugin", "skill"}:
        raise ValueError("This extension cannot inspect text.")

    def analyze(text):
        if (
            not draft
            and not WorkspaceExtension.objects.filter(
                tenant_id=ext.tenant_id, pk=ext.pk, is_active=True, updated_at=ext.updated_at
            ).exists()
        ):
            raise ValueError("This inspection is unavailable. Refresh the extension list.")
        if ext.kind == "skill":
            return _term_findings(ext, text)
        rows = []
        specs = _plugin_checks(ext.tenant_id, ext.checks)
        quota = MAX_ROWS // len(specs)
        for spec in specs:
            if isinstance(spec, WorkspaceExtension):
                findings = _term_findings(spec, text)
            else:
                findings = spec.run(text)
            if len(findings) > quota:
                findings = findings[: quota - 1] + ["More findings available in Skill Lab."]
            rows.extend(f"{spec.title} · {row}" for row in findings)
        return rows

    return Inspector(ext.name, ext.title, ext.description, "sample.txt", ext.sample, analyze)


class MCPInput(serializers.Serializer):
    endpoint = serializers.URLField(max_length=1024)
    token = serializers.RegexField(
        r"^[!-~]+$", max_length=2048, allow_blank=True, required=False, write_only=True
    )
    id = serializers.UUIDField(required=False)

    def validate_endpoint(self, value):
        try:
            return mcp.check_endpoint(value)
        except mcp.MCPError as exc:
            raise serializers.ValidationError(str(exc)) from exc


class ExtensionSerializer(serializers.ModelSerializer):
    name = serializers.CharField(read_only=True)
    tool = serializers.CharField(read_only=True)
    has_token = serializers.SerializerMethodField()
    token = serializers.RegexField(
        r"^[!-~]+$", max_length=2048, allow_blank=True, required=False, write_only=True
    )
    sample = serializers.CharField(
        max_length=4096, allow_blank=True, required=False, trim_whitespace=False
    )
    terms = serializers.ListField(
        child=serializers.CharField(max_length=96), max_length=20, required=False
    )
    avoid_terms = serializers.ListField(
        child=serializers.CharField(max_length=96), max_length=20, required=False
    )
    checks = serializers.ListField(
        child=serializers.CharField(max_length=40), max_length=4, required=False
    )
    arguments = serializers.DictField(required=False)

    class Meta:
        model = WorkspaceExtension
        fields = (
            "id",
            "kind",
            "title",
            "name",
            "tool",
            "description",
            "sample",
            "instructions",
            "terms",
            "avoid_terms",
            "match_mode",
            "case_sensitive",
            "checks",
            "endpoint",
            "remote_tool",
            "arguments",
            "token",
            "has_token",
            "is_active",
            "updated_at",
        )

    def get_has_token(self, obj) -> bool:
        return bool(obj.encrypted_token)

    def validate(self, attrs):
        def value(key, default=None):
            return attrs.get(key, getattr(self.instance, key, default))

        if self.instance and attrs == {"is_active": False}:
            return attrs
        kind = value("kind")
        if self.instance and self.instance.kind != kind:
            raise serializers.ValidationError({"kind": "Extension type cannot change."})
        if kind != "skill" and (
            value("terms")
            or value("avoid_terms")
            or value("case_sensitive")
            or value("match_mode", "substring") != "substring"
        ):
            raise serializers.ValidationError({"terms": "Term rules require a custom skill."})
        if kind != "mcp":
            if any(value(k) for k in ("endpoint", "token", "remote_tool", "arguments")):
                raise serializers.ValidationError("Remote settings require an MCP extension.")
            if not value("sample", "").strip():
                raise serializers.ValidationError({"sample": "Enter sample text for the lab."})
            if kind == "skill":
                terms = [*value("terms", []), *value("avoid_terms", [])]
                keys = terms if value("case_sensitive") else [t.casefold() for t in terms]
                if (
                    not 1 <= len(terms) <= 20
                    or len(set(keys)) != len(terms)
                    or any("\n" in term or "\r" in term for term in terms)
                    or value("checks")
                ):
                    raise serializers.ValidationError(
                        {"terms": "Enter 1–20 distinct terms across both lists, one per line."}
                    )
            else:
                try:
                    _plugin_checks(self.context["request"].tenant.pk, value("checks", []))
                except ValueError as exc:
                    raise serializers.ValidationError({"checks": str(exc)}) from exc
        else:
            if value("terms") or value("checks") or value("sample") or value("instructions"):
                raise serializers.ValidationError("An MCP tool only receives fixed arguments.")
            if not mcp.TOOL_NAME.fullmatch(value("remote_tool", "")):
                raise serializers.ValidationError({"remote_tool": "Choose an MCP tool."})
            try:
                mcp.check_endpoint(value("endpoint", ""))
            except mcp.MCPError as exc:
                raise serializers.ValidationError({"endpoint": str(exc)}) from exc
            if (
                self.instance
                and self.instance.endpoint != value("endpoint")
                and self.instance.encrypted_token
                and "token" not in attrs
            ):
                raise serializers.ValidationError(
                    {"token": "Replace or clear the token when changing the endpoint."}
                )
            try:
                if len(json.dumps(value("arguments", {}), allow_nan=False)) > 4096:
                    raise ValueError
            except (ValueError, RecursionError) as exc:
                raise serializers.ValidationError(
                    {"arguments": "Use a JSON object up to 4096 characters."}
                ) from exc
        return attrs

    def create(self, validated_data):
        token = validated_data.pop("token", "")
        instance = WorkspaceExtension(**validated_data)
        instance.encrypted_token = mcp.seal(instance, token)
        instance.save()
        return instance

    def update(self, instance, validated_data):
        if "token" in validated_data:
            instance.encrypted_token = mcp.seal(instance, validated_data.pop("token"))
        return super().update(instance, validated_data)


class DraftResult(serializers.Serializer):
    findings = serializers.ListField(child=serializers.CharField())


class MCPDiscoveryResult(serializers.Serializer):
    tools = serializers.ListField(child=serializers.DictField())


class MCPTestResult(serializers.Serializer):
    text = serializers.CharField()


class ExtensionViewSet(viewsets.ModelViewSet):
    permission_classes = [HasTenant, RequirePermission("tenant.manage")]
    queryset = WorkspaceExtension.objects.none()
    serializer_class = ExtensionSerializer
    pagination_class = None
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return WorkspaceExtension.objects.filter(tenant=self.request.tenant)

    def _lock_workspace(self):
        Tenant.objects.select_for_update().only("id").get(pk=self.request.tenant.pk)

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        self._lock_workspace()
        return super().create(request, *args, **kwargs)

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        self._lock_workspace()
        return super().update(request, *args, **kwargs)

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        self._lock_workspace()
        return super().destroy(request, *args, **kwargs)

    def _dependent_plugins(self, skill):
        for plugin in (
            self.get_queryset().filter(kind="plugin").only("id", "kind", "checks", "is_active")
        ):
            if skill.name in plugin.checks:
                yield plugin

    def audit(self, action_name, ext):
        record_audit(
            tenant=self.request.tenant,
            actor=self.request.user,
            target=ext,
            action=f"grader.extension.{action_name}",
            payload={"kind": ext.kind, "name": ext.name, "active": ext.is_active},
        )

    def _save(self, serializer, action_name):
        try:
            with transaction.atomic():
                ext = serializer.save(tenant=self.request.tenant)
                self.audit(action_name, ext)
                if ext.kind == "skill" and not ext.is_active:
                    for plugin in self._dependent_plugins(ext):
                        if plugin.is_active:
                            plugin.is_active = False
                            plugin.save(update_fields=["is_active", "updated_at"])
                            self.audit("dependency_paused", plugin)
        except IntegrityError as exc:
            title = serializer.validated_data.get("title")
            others = self.get_queryset().filter(title=title)
            if serializer.instance:
                others = others.exclude(pk=serializer.instance.pk)
            if not others.exists():
                raise
            raise serializers.ValidationError(
                {"title": "Choose a unique extension title."}
            ) from exc

    def perform_create(self, serializer):
        self._save(serializer, "created")

    def perform_update(self, serializer):
        self._save(serializer, "updated")

    @transaction.atomic
    def perform_destroy(self, instance):
        if any(
            instance.name in skills
            for skills in GraderProfile.objects.filter(tenant=self.request.tenant).values_list(
                "skills", flat=True
            )
        ):
            raise serializers.ValidationError(
                "Remove this extension from reviewers before deleting it."
            )
        if instance.kind == "skill" and any(self._dependent_plugins(instance)):
            raise serializers.ValidationError(
                "Remove this skill from inspection plugins before deleting it."
            )
        self.audit("deleted", instance)
        instance.delete()

    @extend_schema(responses=DraftResult)
    @action(detail=False, methods=["post"])
    def preview(self, request):
        if not isinstance(request.data, dict) or request.data.get("kind") not in (
            "skill",
            "plugin",
        ):
            raise serializers.ValidationError("Choose a custom skill or inspection plugin.")
        form = self.get_serializer(
            data={**request.data, "title": "Draft", "description": "Draft"}
        )
        form.is_valid(raise_exception=True)
        data = dict(form.validated_data)
        data.pop("token", None)
        draft = WorkspaceExtension(tenant=request.tenant, **data)
        try:
            findings = local_inspector(draft, draft=True).run(draft.sample)
        except ValueError as exc:
            raise serializers.ValidationError({"sample": str(exc)}) from exc
        return Response({"findings": findings})

    @extend_schema(request=MCPInput, responses=MCPDiscoveryResult)
    @action(detail=False, methods=["post"])
    def discover(self, request):
        form = MCPInput(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        try:
            token = data.get("token", "")
            if "id" in data and "token" not in data:
                ext = (
                    self.get_queryset()
                    .filter(pk=data["id"], kind="mcp", endpoint=data["endpoint"])
                    .first()
                )
                if not ext:
                    raise serializers.ValidationError(
                        "Enter a token for the new endpoint or clear it."
                    )
                token = mcp.credential(ext)
            return Response({"tools": mcp.exchange(data["endpoint"], token)})
        except mcp.MCPError as exc:
            raise serializers.ValidationError(str(exc)) from exc

    @extend_schema(request=None, responses=MCPTestResult)
    @action(detail=True, methods=["post"])
    def test(self, request, pk=None):
        ext = self.get_object()
        if ext.kind != "mcp" or not ext.is_active:
            raise serializers.ValidationError("Choose an active MCP extension.")
        self.audit("tested", ext)
        try:
            return Response({"text": mcp.invoke(ext)})
        except mcp.MCPError as exc:
            raise serializers.ValidationError(str(exc)) from exc
