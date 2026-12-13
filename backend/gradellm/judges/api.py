from __future__ import annotations

from django.db import IntegrityError, transaction
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from gradellm.api.permissions import HasTenant, RequirePermission
from gradellm.api.throttling import ResilientScopedRateThrottle
from gradellm.api.views import TenantScopedViewSet
from gradellm.configuration.resolution import resolve_config
from gradellm.core.exceptions import ConfigurationError
from gradellm.graders.models import JudgeProfile
from gradellm.judges import adhoc, inspect
from gradellm.judges.base import judge_availability as _availability
from gradellm.judges.base import judge_registry
from gradellm.judges.inspect_api import FileReadingSerializer
from gradellm.media.attachments import MAX_MEDIA_BYTES, MEDIA_TYPES, MediaAttachment
from gradellm.media.providers.ocr import LOCAL_OCR_LANGUAGES
from gradellm.media.reading import read_media
from gradellm.tenancy.resolution import has_permission
from gradellm.tenancy.services import record_audit

MAX_FILES = 8


class JudgeProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = JudgeProfile
        fields = (
            "id",
            "slug",
            "title",
            "base_judge",
            "instructions",
            "mode",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate_slug(self, value):
        if self.instance and self.instance.slug != value:
            raise serializers.ValidationError("A saved judge’s identifier cannot change.")
        return value

    def validate(self, attrs):
        unknown = set(self.initial_data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError(
                {field: "Unknown judge profile setting." for field in unknown}
            )
        if self.instance and attrs == {"is_active": False}:
            return attrs
        name = attrs.get("base_judge", getattr(self.instance, "base_judge", None))
        judge = judge_registry.try_get(name)
        if judge is None:
            raise serializers.ValidationError({"base_judge": "Choose an installed judge."})
        active = attrs.get("is_active", getattr(self.instance, "is_active", True))
        if active and not _availability(judge)[0]:
            raise serializers.ValidationError(
                {"base_judge": "Choose an available judge or save the profile as inactive."}
            )
        return attrs


class JudgeProfileViewSet(TenantScopedViewSet):
    queryset = JudgeProfile.objects.all()
    serializer_class = JudgeProfileSerializer
    filterset_fields = ("is_active", "base_judge", "mode")
    search_fields = ("slug", "title", "base_judge")

    def get_queryset(self):
        profiles = super().get_queryset()
        if self.action in {"update", "partial_update", "destroy"}:
            return profiles.select_for_update()
        return profiles

    def _audit(self, change, profile):
        record_audit(
            tenant=self.request.tenant,
            actor=self.request.user,
            action=f"judge.profile.{change}",
            target=profile,
            payload={
                "slug": profile.slug,
                "base_judge": profile.base_judge,
                "mode": profile.mode,
                "is_active": profile.is_active,
            },
        )

    @transaction.atomic
    def perform_create(self, serializer):
        try:
            profile = serializer.save(tenant=self.request.tenant)
        except IntegrityError as exc:
            raise serializers.ValidationError(
                {"slug": "This workspace already has a judge with that identifier."}
            ) from exc
        self._audit("created", profile)

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        return super().update(request, *args, **kwargs)

    def perform_update(self, serializer):
        self._audit("updated", serializer.save())

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        return super().destroy(request, *args, **kwargs)

    def perform_destroy(self, instance):
        self._audit("deleted", instance)
        instance.delete()


class ExcerptSerializer(serializers.Serializer):
    path = serializers.CharField(max_length=512, required=False, allow_blank=True)
    language = serializers.CharField(max_length=64, required=False, allow_blank=True)
    content = serializers.CharField(trim_whitespace=False)


class FileSerializer(serializers.Serializer):
    path = serializers.CharField(max_length=512)
    content_base64 = serializers.CharField()


class FactSerializer(serializers.Serializer):
    key = serializers.CharField(max_length=128)
    summary = serializers.CharField(max_length=1000)
    value = serializers.JSONField(required=False)


class JudgeSerializer(serializers.Serializer):
    criterion = serializers.CharField()
    key = serializers.SlugField(max_length=128, required=False, default="criterion")
    title = serializers.CharField(max_length=255, required=False, allow_blank=True)
    max_score = serializers.FloatField(required=False, default=10.0, min_value=0.01)
    guidance = serializers.CharField(required=False, allow_blank=True, default="")
    instructions = serializers.CharField(required=False, allow_blank=True, default="")
    mode = serializers.ChoiceField(choices=JudgeProfile.Mode.choices, required=False)
    judge_profile = serializers.UUIDField(required=False)
    judge_profile_updated_at = serializers.DateTimeField(required=False)
    anchors = serializers.ListField(child=serializers.DictField(), required=False, default=list)
    judges = serializers.ListField(
        child=serializers.CharField(max_length=64), required=False, default=list
    )
    strategy = serializers.ChoiceField(
        choices=["weighted", "mean", "median", "min", "max"],
        required=False,
        default="weighted",
    )
    media_mode = serializers.ChoiceField(choices=["native", "sampled"], default="native")
    image_mode = serializers.ChoiceField(choices=["native", "ocr"], default="native")
    ocr_language = serializers.ChoiceField(choices=LOCAL_OCR_LANGUAGES, default="eng")
    seed = serializers.IntegerField(required=False, default=0)
    refresh = serializers.BooleanField(
        default=False,
        help_text="Bypass GradeLLM's response cache for this request. Model charges may apply.",
    )

    text = serializers.CharField(required=False, allow_blank=True, trim_whitespace=False)
    content = ExcerptSerializer(many=True, required=False)
    files = FileSerializer(many=True, required=False)
    facts = FactSerializer(many=True, required=False, default=list)

    def validate(self, attrs: dict) -> dict:
        if "judge_profile" in attrs:
            if attrs.get("judges") or attrs.get("instructions"):
                raise serializers.ValidationError(
                    {
                        "judge_profile": "Use a saved judge or supply judges and instructions separately."
                    }
                )
            unknown = set(self.initial_data) - set(self.fields)
            if unknown:
                raise serializers.ValidationError(
                    {field: "Unknown judging setting." for field in unknown}
                )
        elif "judge_profile_updated_at" in attrs:
            raise serializers.ValidationError({"judge_profile": "Choose a saved judge."})
        else:
            attrs.setdefault("mode", JudgeProfile.Mode.BALANCED)
        if not attrs.get("text") and not attrs.get("content") and not attrs.get("files"):
            raise serializers.ValidationError(
                {
                    "content": (
                        "pass `text` for one piece of content, `content` for several, "
                        "or `files` to have them read before they are judged"
                    )
                }
            )
        if len(attrs.get("files") or []) > MAX_FILES:
            raise serializers.ValidationError(
                {"files": f"at most {MAX_FILES} files in one call"}
            )
        encoded_bytes = sum(len(upload["content_base64"]) for upload in attrs.get("files", []))
        if encoded_bytes > 4 * ((MAX_MEDIA_BYTES + 2) // 3) + 4 * MAX_FILES:
            raise serializers.ValidationError(
                {"files": "Uploads together exceed the 8 MiB limit."}
            )
        return attrs


def _resolve_profile(request, data):
    if not has_permission(request, "rubric.read"):
        raise PermissionDenied("Using a saved judge requires rubric.read.")
    profile = JudgeProfile.objects.filter(
        tenant=request.tenant, pk=data["judge_profile"], is_active=True
    ).first()
    if profile is None:
        raise serializers.ValidationError(
            {"judge_profile": "Choose an active judge profile in this workspace."}
        )
    if data.get("judge_profile_updated_at", profile.updated_at) != profile.updated_at:
        raise serializers.ValidationError(
            {"judge_profile": "This judge profile changed. Refresh and check its settings."}
        )
    if data.get("mode", profile.mode) != profile.mode:
        raise serializers.ValidationError(
            {"judge_profile": "The selected profile sets the judging mode."}
        )
    judge = judge_registry.try_get(profile.base_judge)
    if judge is None or not _availability(judge)[0]:
        raise serializers.ValidationError(
            {"judge_profile": "The base judge is unavailable. Choose another profile."}
        )
    data["judges"] = [profile.base_judge]
    data["instructions"] = profile.instructions
    data["mode"] = profile.mode


class PanelSelectionSerializer(serializers.Serializer):
    used = serializers.ListField(child=serializers.CharField())
    unavailable = serializers.ListField(child=serializers.CharField())
    failed = serializers.ListField(child=serializers.CharField())
    refused = serializers.ListField(child=serializers.CharField())


class PanelVerdictSerializer(serializers.Serializer):
    judge = serializers.CharField()
    score = serializers.FloatField()
    max_score = serializers.FloatField()
    confidence = serializers.FloatField()
    reasoning = serializers.CharField()
    strengths = serializers.ListField(child=serializers.CharField())
    weaknesses = serializers.ListField(child=serializers.CharField())
    citations = serializers.ListField()
    tokens_used = serializers.IntegerField()
    cost_usd = serializers.FloatField()
    from_cache = serializers.BooleanField()


class JudgmentReportSerializer(serializers.Serializer):
    score = serializers.FloatField()
    max_score = serializers.FloatField()
    ratio = serializers.FloatField()
    confidence = serializers.FloatField()
    disagreement = serializers.FloatField()
    strategy = serializers.CharField()
    blocked = serializers.BooleanField()
    panel = PanelSelectionSerializer()
    verdicts = PanelVerdictSerializer(many=True)
    guardrails = serializers.ListField(child=serializers.DictField())
    cost_usd = serializers.FloatField()
    tokens_used = serializers.IntegerField()
    read = FileReadingSerializer(many=True, required=False)
    detail = serializers.CharField(required=False)


class JudgeView(APIView):
    permission_classes = [HasTenant, RequirePermission("run.execute")]
    throttle_classes = [ResilientScopedRateThrottle]
    throttle_scope = "judge"

    @extend_schema(
        request=JudgeSerializer,
        responses={
            200: JudgmentReportSerializer,
            400: dict,
            403: dict,
            422: JudgmentReportSerializer,
            503: JudgmentReportSerializer,
        },
    )
    def post(self, request):
        payload = JudgeSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        if "judge_profile" in data:
            _resolve_profile(request, data)
        config = resolve_config(request.tenant).judges
        limit = config.max_panel_size
        if len(data["judges"]) > limit:
            raise serializers.ValidationError({"judges": f"Select at most {limit} judges."})
        if len(set(data["judges"])) != len(data["judges"]):
            raise serializers.ValidationError({"judges": "Select each judge only once."})

        excerpts = list(data.get("content") or [])
        if data.get("text"):
            excerpts.insert(0, {"path": "input", "content": data["text"]})

        facts = [dict(fact) for fact in data.get("facts") or []]
        inspections = []
        media = []
        ocr_images = []
        total_bytes = 0
        try:
            for upload in data.get("files") or []:
                payload = inspect.decode_upload(upload["content_base64"], path=upload["path"])
                total_bytes += len(payload)
                if total_bytes > MAX_MEDIA_BYTES:
                    raise ConfigurationError("Uploads together exceed the 8 MiB limit.")
                reading = inspect.inspect(
                    payload, path=upload["path"], tenant_slug=request.tenant.slug
                )
                if reading.error:
                    raise ConfigurationError(f"{reading.path}: {reading.error}")
                if data["image_mode"] == "ocr" and reading.mime_type.startswith("image/"):
                    ocr_images.append((reading, payload))
                elif reading.mime_type in MEDIA_TYPES:
                    attachments, description = read_media(
                        MediaAttachment(reading.path, reading.mime_type, payload),
                        data["media_mode"],
                    )
                    media.extend(attachments)
                    if description:
                        reading.excerpt = description
                    reading.media_mode = (
                        "native"
                        if reading.mime_type.startswith("image/")
                        else data["media_mode"]
                    )
                inspections.append(reading)
            inspect.read_image_text(ocr_images, data["ocr_language"])
        except ConfigurationError as exc:
            raise serializers.ValidationError({"files": str(exc)}) from exc

        remaining_bytes = max(
            0, adhoc.MAX_CONTENT_BYTES - sum(len(x["content"].encode()) for x in excerpts)
        )
        text_files = sum(bool(reading.excerpt) for reading in inspections)
        for index, reading in enumerate(inspections):
            remaining_files = len(inspections) - index
            reading.included_facts = (
                0
                if reading.media_mode == "ocr"
                else min(
                    len(reading.facts), max(0, adhoc.MAX_FACTS - len(facts)) // remaining_files
                )
            )
            facts.extend(
                {**fact, "path": reading.path}
                for fact in reading.facts[: reading.included_facts]
            )
            if not reading.excerpt:
                if not reading.included_facts and not reading.media_mode:
                    raise serializers.ValidationError(
                        {
                            "files": f"No room for findings from {reading.path}. Include fewer facts."
                        }
                    )
                continue
            raw = reading.excerpt.encode("utf-8")
            excerpt = raw[: remaining_bytes // text_files].decode("utf-8", errors="ignore")
            if not excerpt.strip():
                raise serializers.ValidationError(
                    {
                        "files": f"No room for text from {reading.path}. Shorten the pasted text or split this request."
                    }
                )
            reading.excerpt_truncated |= len(excerpt) < len(reading.excerpt)
            reading.excerpt = excerpt
            excerpts.append(
                {"path": reading.path, "language": reading.language, "content": excerpt}
            )
            remaining_bytes -= len(excerpt.encode("utf-8"))
            text_files -= 1

        if not excerpts and not facts and not media:
            raise serializers.ValidationError(
                {
                    "files": (
                        "nothing readable came out of those files, and no worker "
                        "produced a fact about them either. There is nothing here "
                        "for a judge to argue from."
                    )
                }
            )

        ask = adhoc.AdHocRequest(
            criterion=data["criterion"],
            key=data.get("key") or "criterion",
            title=data.get("title") or "",
            max_score=data["max_score"],
            guidance=data.get("guidance") or "",
            instructions=data.get("instructions") or "",
            anchors=list(data.get("anchors") or []),
            mode=data["mode"],
            judges=data["judges"] or config.panel[:limit],
            strategy=data["strategy"],
            seed=data["seed"],
            excerpts=excerpts,
            facts=facts,
            media=media,
            refresh=data["refresh"],
        )

        from gradellm.spend.meter import SpendMeter
        from gradellm.spend.models import VirtualKey

        key = getattr(request, "api_key", None)
        virtual_key = (
            VirtualKey.objects.filter(tenant=request.tenant, api_key=key).first()
            if key
            else None
        )
        meter = SpendMeter.for_tenant(request.tenant, virtual_key=virtual_key)

        try:
            result = adhoc.judge(ask, tenant=request.tenant, meter=meter)
        except ConfigurationError as exc:
            raise serializers.ValidationError({"detail": str(exc)}) from exc

        body = adhoc.serialise(result)
        if inspections:
            body["read"] = [reading.as_dict() for reading in inspections]
        if not result.blocked and not result.consensus.verdicts:
            body["detail"] = "The panel returned no verdict. See the failed or refused judges."
            if any(
                "requires additional balance" in detail for detail in result.consensus.failures
            ):
                body["detail"] = (
                    "The provider requires additional balance. For a recording, choose Local sample or upload a transcript."
                )
            if result.consensus.refusals and not result.consensus.failures:
                body["detail"] = "The spend policy refused this panel."
                return Response(body, status=status.HTTP_403_FORBIDDEN)
            return Response(body, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response(
            body,
            status=status.HTTP_200_OK
            if not result.blocked
            else status.HTTP_422_UNPROCESSABLE_ENTITY,
        )


class JudgeCatalogueEntrySerializer(serializers.Serializer):
    name = serializers.CharField()
    model = serializers.CharField()
    provider = serializers.CharField()
    deterministic = serializers.BooleanField()
    costs_money = serializers.BooleanField()
    supports_structured_output = serializers.BooleanField()
    native_media = serializers.BooleanField()
    native_media_kinds = serializers.ListField(
        child=serializers.CharField(),
        help_text="Declared model inputs. All attached media must be supported by the same judge.",
    )
    available = serializers.BooleanField()
    reason = serializers.CharField()


class JudgeCatalogueSerializer(serializers.Serializer):
    judges = JudgeCatalogueEntrySerializer(many=True)
    default_judges = serializers.ListField(child=serializers.CharField())
    max_panel_size = serializers.IntegerField()


class JudgeCatalogueView(APIView):
    permission_classes = [HasTenant, RequirePermission("rubric.read")]

    @extend_schema(responses=JudgeCatalogueSerializer)
    def get(self, request):
        entries = []
        for name in sorted(judge_registry.names()):
            judge = judge_registry.get(name)
            available, reason = _availability(judge)
            entries.append(
                {
                    "name": name,
                    "model": getattr(judge, "model", name),
                    "provider": getattr(judge, "provider", ""),
                    "deterministic": bool(getattr(judge, "deterministic", False)),
                    "costs_money": bool(getattr(judge, "costs_money", True)),
                    "supports_structured_output": bool(
                        getattr(judge, "supports_structured_output", False)
                    ),
                    "native_media_kinds": list(
                        getattr(judge, "native_media_kinds", ("image", "audio", "video"))
                    )
                    if getattr(judge, "accepts_native_media", False)
                    else [],
                    "native_media": bool(getattr(judge, "accepts_native_media", False)),
                    "available": available,
                    "reason": reason,
                }
            )
        config = resolve_config(request.tenant).judges
        return Response(
            {
                "judges": entries,
                "default_judges": config.panel[: config.max_panel_size],
                "max_panel_size": config.max_panel_size,
            }
        )


__all__ = ["JudgeCatalogueView", "JudgeProfileViewSet", "JudgeView"]
