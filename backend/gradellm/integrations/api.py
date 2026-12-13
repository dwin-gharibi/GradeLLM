from __future__ import annotations

from datetime import timedelta
from uuid import UUID

from django.db import IntegrityError
from django.db.models import Count, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from gradellm.api.params import bounded_int
from gradellm.api.permissions import HasTenant, RequirePermission
from gradellm.core.requests import client_ip
from gradellm.integrations import egress
from gradellm.integrations.base import assignment_targets, connector_registry, scrub
from gradellm.integrations.catalogue_lms import FIXED_GRADEBOOKS
from gradellm.integrations.models import Connection, SyncLog
from gradellm.integrations.webhooks.models import WebhookDelivery
from gradellm.tenancy.resolution import has_permission
from gradellm.tenancy.services import record_audit

HEALTH_WINDOW = timedelta(hours=24)


def _fixed_gradebook_error(tenant, config: dict) -> str:
    from gradellm.submissions.models import Assignment, Learner

    scope = config.get("delivery_assignments")
    assignment_error = "Choose exactly one assignment from this workspace for grade delivery."
    if not isinstance(scope, list) or len(scope) != 1:
        return assignment_error
    for model, value, error in (
        (Assignment, scope[0], assignment_error),
        (
            Learner,
            config.get("delivery_learner_id"),
            "Set delivery_learner_id to the UUID of one learner from this workspace.",
        ),
    ):
        if not isinstance(value, str):
            return error
        try:
            pk = UUID(value)
        except ValueError:
            return error
        if value != str(pk) or not model.objects.filter(tenant=tenant, pk=pk).exists():
            return error
    return ""


class SyncLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = SyncLog
        fields = (
            "id",
            "direction",
            "event",
            "succeeded",
            "items",
            "detail",
            "duration_ms",
            "created_at",
        )
        read_only_fields = fields


class WebhookDeliverySerializer(serializers.ModelSerializer):
    class Meta:
        model = WebhookDelivery
        fields = (
            "id",
            "connector",
            "event",
            "status",
            "reason_code",
            "reason",
            "http_status",
            "signature_scheme",
            "body_bytes",
            "ingested",
            "duration_ms",
            "created_at",
        )
        read_only_fields = fields


class ConnectionSerializer(serializers.ModelSerializer):
    config = serializers.SerializerMethodField()
    health = serializers.SerializerMethodField()
    webhook_path = serializers.SerializerMethodField()
    credential_keys = serializers.SerializerMethodField()
    capabilities = serializers.SerializerMethodField()

    class Meta:
        model = Connection
        fields = (
            "id",
            "connector",
            "label",
            "is_active",
            "config",
            "credential_keys",
            "capabilities",
            "subscribed_events",
            "assignment_map",
            "last_synced_at",
            "last_error",
            "webhook_path",
            "health",
            "created_at",
        )
        read_only_fields = fields

    def get_config(self, connection: Connection) -> dict:
        config = connection.safe_config()
        if (
            connection.connector == "lti_ags" or connection.connector in FIXED_GRADEBOOKS
        ) and not has_permission(self.context.get("request"), "integration.manage"):
            config.pop("learner_map", None)
            config.pop("delivery_learner_id", None)
        return config

    def get_credential_keys(self, connection: Connection) -> list[str]:
        return sorted(connection.credentials or {})

    def get_capabilities(self, connection: Connection) -> dict:
        connector = connector_registry.try_get(connection.connector)
        if connector is None:
            return {"installed": False}
        return {
            "installed": True,
            "title": connector.title or connector.name,
            "is_source": connector.is_source,
            "is_sink": connector.is_sink,
            "supports_webhook": connector.supports_webhook,
            "events": list(connector.events),
            "required_config": connector.setup_fields(),
            "secret_config": list(connector.secret_config),
            "missing_config": connector.validate_connection(
                connection.config or {}, connection.credentials or {}
            ),
        }

    def get_webhook_path(self, connection: Connection) -> str:
        from django.urls import reverse

        try:
            return reverse("integrations:integration-webhook", args=[connection.id])
        except Exception:  # pragma: no cover
            return ""

    def get_health(self, connection: Connection) -> dict:
        return {
            "syncs_ok": getattr(connection, "syncs_ok", 0),
            "syncs_failed": getattr(connection, "syncs_failed", 0),
            "inbound_ok": getattr(connection, "inbound_ok", 0),
            "inbound_failed": getattr(connection, "inbound_failed", 0),
            "outbound_ok": getattr(connection, "outbound_ok", 0),
            "outbound_failed": getattr(connection, "outbound_failed", 0),
            "deliveries_accepted": getattr(connection, "deliveries_accepted", 0),
            "deliveries_refused": getattr(connection, "deliveries_refused", 0),
            "window_hours": int(HEALTH_WINDOW.total_seconds() // 3600),
        }


class ConnectionWriteSerializer(serializers.ModelSerializer):
    config = serializers.DictField(required=False)
    assignment_map = serializers.DictField(required=False)
    subscribed_events = serializers.ListField(child=serializers.CharField(), required=False)
    credentials = serializers.DictField(write_only=True, required=False)

    class Meta:
        model = Connection
        fields = (
            "id",
            "connector",
            "label",
            "is_active",
            "config",
            "credentials",
            "subscribed_events",
            "assignment_map",
        )
        read_only_fields = ("id",)

    def validate_connector(self, value: str) -> str:
        if value not in connector_registry:
            raise serializers.ValidationError(
                f"unknown connector '{value}'. Installed: "
                f"{', '.join(sorted(connector_registry.names()))}"
            )
        if self.instance is not None and value != self.instance.connector:
            raise serializers.ValidationError(
                "a connection cannot change connector - create a new one instead"
            )
        return value

    def _validate_lti(self, config, subscribed):
        from gradellm.submissions.models import Learner

        scope = config.get("delivery_assignments")
        if subscribed and (not isinstance(scope, list) or len(scope) != 1):
            raise serializers.ValidationError(
                {"config": "Choose exactly one assignment for this LTI line item."}
            )
        mapping = config.get("learner_map", {})
        if not isinstance(mapping, dict) or (subscribed and not mapping):
            raise serializers.ValidationError(
                {
                    "config": "Set learner_map to a mapping of workspace learner IDs to LTI user IDs."
                }
            )
        cleaned = {}
        users = set()
        for local, remote in mapping.items():
            try:
                learner = UUID(str(local))
            except ValueError as exc:
                raise serializers.ValidationError(
                    {"config": "Every LTI mapping needs a workspace learner UUID."}
                ) from exc
            if (
                learner in cleaned
                or not isinstance(remote, str)
                or not remote
                or len(remote) > 255
                or not remote.isprintable()
                or remote.strip() != remote
                or remote in users
            ):
                raise serializers.ValidationError(
                    {
                        "config": "Use each learner once with a unique, nonblank LTI user ID of at most 255 characters."
                    }
                )
            cleaned[learner] = remote
            users.add(remote)
        tenant = self.context["request"].tenant
        if cleaned and Learner.objects.filter(
            tenant=tenant, pk__in=list(cleaned)
        ).count() != len(cleaned):
            raise serializers.ValidationError(
                {"config": "Choose learners from this workspace for LTI delivery."}
            )
        if mapping:
            config["learner_map"] = {str(pk): user for pk, user in cleaned.items()}

    def validate(self, attrs: dict) -> dict:
        name = attrs.get("connector") or getattr(self.instance, "connector", "")
        connector = connector_registry.try_get(name)
        if connector is None:  # pragma: no cover
            return attrs

        label = attrs.get("label")
        if label and (self.instance is None or label != self.instance.label):
            tenant = self.context["request"].tenant
            if Connection.objects.filter(tenant=tenant, connector=name, label=label).exists():
                raise serializers.ValidationError(
                    {"label": f"this tenant already has a {name} connection labelled '{label}'"}
                )

        existing_config = getattr(self.instance, "config", None) or {}
        incoming_config = attrs.get("config", {})
        config = (
            {**existing_config, **incoming_config}
            if self.partial
            else dict(attrs.get("config", existing_config))
        )
        credentials = {
            **(getattr(self.instance, "credentials", None) or {}),
            **attrs.get("credentials", {}),
        }

        tenant = self.context["request"].tenant
        if connector.is_sink and "delivery_assignments" in incoming_config:
            from gradellm.submissions.models import Assignment

            values = incoming_config["delivery_assignments"]
            error = {
                "config": "Choose a list of assignment IDs from this workspace for delivery."
            }
            if not isinstance(values, list) or any(not isinstance(v, str) for v in values):
                raise serializers.ValidationError(error)
            try:
                ids = list(dict.fromkeys(UUID(v) for v in values))
            except ValueError as exc:
                raise serializers.ValidationError(error) from exc
            if Assignment.objects.filter(tenant=tenant, pk__in=ids).count() != len(ids):
                raise serializers.ValidationError(error)
            config["delivery_assignments"] = [str(pk) for pk in ids]

        if name in FIXED_GRADEBOOKS and (
            self.instance is None
            or "config" in attrs
            or attrs.get("is_active")
            or attrs.get("subscribed_events")
        ):
            error = _fixed_gradebook_error(tenant, config)
            if error:
                raise serializers.ValidationError({"config": error})

        if name == "lti_ags" and (
            self.instance is None or "config" in attrs or attrs.get("subscribed_events")
        ):
            self._validate_lti(
                config,
                attrs.get("subscribed_events", getattr(self.instance, "subscribed_events", [])),
            )

        if connector.is_source:
            mapping = attrs.get("assignment_map", {})
            default = incoming_config.get("default_assignment", "")
            if not isinstance(default, str):
                raise serializers.ValidationError({"config": "Choose a default assignment."})
            targets = assignment_targets(tenant, [*mapping.values(), default])
            if "default_assignment" in incoming_config:
                if default.strip() and default.strip() not in targets:
                    raise serializers.ValidationError(
                        {"config": "Choose a default assignment from this workspace."}
                    )
                config["default_assignment"] = (
                    targets[default.strip()].slug if default.strip() else ""
                )
            if "assignment_map" in attrs:
                cleaned = {}
                for raw, target in mapping.items():
                    ref = raw.strip()
                    if (
                        not ref
                        or ref in cleaned
                        or not isinstance(target, str)
                        or target.strip() not in targets
                    ):
                        raise serializers.ValidationError(
                            {
                                "assignment_map": "Each unique platform reference needs an assignment from this workspace."
                            }
                        )
                    cleaned[ref] = targets[target.strip()].slug
                attrs["assignment_map"] = cleaned
            if "auto_evaluate" in incoming_config and not isinstance(
                incoming_config["auto_evaluate"], bool
            ):
                raise serializers.ValidationError(
                    {"config": "Use true or false for grading on import."}
                )

        if (
            self.instance is None
            or "config" in attrs
            or "credentials" in attrs
            or (name == "s3" and attrs.get("is_active"))
        ):
            missing = connector.validate_connection(config, credentials)
            if missing:
                raise serializers.ValidationError(
                    {"config": f"{name} needs: {', '.join(sorted(missing))}"}
                )
            try:
                egress.guard_config(config, credentials=credentials, connector=name)
            except egress.EgressRefused as exc:
                raise serializers.ValidationError({"config": str(exc)}) from exc
        if "config" in attrs:
            attrs["config"] = config

        events = attrs.get("subscribed_events")
        if events:
            if not connector.is_sink:
                raise serializers.ValidationError(
                    {"subscribed_events": f"{name} only imports submissions."}
                )
            unknown = [event for event in events if event not in connector.events]
            if unknown:
                raise serializers.ValidationError(
                    {
                        "subscribed_events": (
                            f"{name} does not emit: {', '.join(sorted(unknown))}. "
                            f"It emits: {', '.join(connector.events)}"
                        )
                    }
                )
        return attrs

    def _merge_credentials(self, instance: Connection, incoming: dict) -> None:
        merged = dict(instance.credentials or {})
        for key, value in incoming.items():
            if value is None:
                merged.pop(key, None)
            else:
                merged[key] = value
        instance.credentials = merged

    def create(self, validated_data: dict) -> Connection:
        credentials = validated_data.pop("credentials", {})
        connection = Connection(tenant=self.context["request"].tenant, **validated_data)
        self._merge_credentials(connection, credentials)
        try:
            connection.save()
        except IntegrityError as exc:
            raise serializers.ValidationError(
                {
                    "label": (
                        f"this tenant already has a {connection.connector} connection "
                        f"labelled '{connection.label}'"
                    )
                }
            ) from exc
        return connection

    def update(self, instance: Connection, validated_data: dict) -> Connection:
        credentials = validated_data.pop("credentials", None)
        for field, value in validated_data.items():
            setattr(instance, field, value)
        if credentials is not None:
            self._merge_credentials(instance, credentials)
        try:
            instance.save()
        except IntegrityError as exc:
            raise serializers.ValidationError(
                {"label": "another connection of this connector already uses that label"}
            ) from exc
        return instance


class ConnectorManifestSerializer(serializers.Serializer):
    name = serializers.CharField()
    title = serializers.CharField()
    version = serializers.CharField()
    is_source = serializers.BooleanField()
    is_sink = serializers.BooleanField()
    events = serializers.ListField(child=serializers.CharField())
    required_config = serializers.ListField(child=serializers.CharField())
    secret_config = serializers.ListField(
        child=serializers.CharField(),
        help_text="Field names only. Connection credentials are never returned here.",
    )
    supports_webhook = serializers.BooleanField()


class ConnectorCatalogueSerializer(serializers.Serializer):
    connectors = ConnectorManifestSerializer(many=True)


class ConnectorCatalogueView(APIView):
    permission_classes = [HasTenant, RequirePermission("analytics.read")]

    @extend_schema(responses=ConnectorCatalogueSerializer)
    def get(self, request):
        connectors = []
        for name in sorted(connector_registry.names()):
            connector = connector_registry.get(name)
            described = connector.describe()
            described["secret_config"] = list(connector.secret_config)
            connectors.append(described)
        return Response({"connectors": connectors})


class ConnectionViewSet(viewsets.ModelViewSet):
    queryset = Connection.objects.none()
    serializer_class = ConnectionSerializer
    permission_classes = [HasTenant, RequirePermission("analytics.read")]

    WRITE_ACTIONS = frozenset({"create", "update", "partial_update", "destroy", "test", "sync"})

    def get_permissions(self):
        if self.action in self.WRITE_ACTIONS:
            return [HasTenant(), RequirePermission("integration.manage")()]
        return super().get_permissions()

    def get_serializer_class(self):
        if self.action in {"create", "update", "partial_update"}:
            return ConnectionWriteSerializer
        return ConnectionSerializer

    def create(self, request, *args, **kwargs):
        write = ConnectionWriteSerializer(
            data=request.data, context=self.get_serializer_context()
        )
        write.is_valid(raise_exception=True)
        connection = write.save()
        self._audit(request, "integration.connection.created", connection, request.data)
        return Response(
            ConnectionSerializer(
                self.get_queryset().get(pk=connection.pk), context=self.get_serializer_context()
            ).data,
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        write = ConnectionWriteSerializer(
            instance,
            data=request.data,
            partial=kwargs.pop("partial", False),
            context=self.get_serializer_context(),
        )
        write.is_valid(raise_exception=True)
        connection = write.save()
        self._audit(request, "integration.connection.updated", connection, request.data)
        return Response(
            ConnectionSerializer(
                self.get_queryset().get(pk=connection.pk), context=self.get_serializer_context()
            ).data
        )

    def destroy(self, request, *args, **kwargs):
        connection = self.get_object()
        self._audit(
            request,
            "integration.connection.deleted",
            connection,
            {"connector": connection.connector, "label": connection.label},
        )
        connection.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    def _audit(self, request, action_name: str, connection, payload: dict) -> None:
        safe = {
            key: value
            for key, value in (payload or {}).items()
            if key not in {"credentials", "config"}
        }
        if isinstance(payload, dict):
            if payload.get("credentials"):
                safe["credential_keys"] = sorted(payload["credentials"].keys())
            if payload.get("config"):
                safe["config_keys"] = sorted(payload["config"].keys())
        record_audit(
            tenant=request.tenant,
            action=action_name,
            actor=request.user,
            target=connection,
            payload=safe,
            ip_address=client_ip(request),
        )

    def get_queryset(self):
        since = timezone.now() - HEALTH_WINDOW

        connections = Connection.objects.filter(tenant=self.request.tenant)
        state = ""
        if self.action == "list":
            state = self.request.query_params.get("state", "")
            if state in {"active", "paused"}:
                connections = connections.filter(is_active=state == "active")
            term = self.request.query_params.get("search", "").strip()[:100]
            if term:
                connections = connections.filter(
                    Q(label__icontains=term) | Q(connector__icontains=term)
                )

        def recent_count(model, **filters):
            counts = (
                model.objects.filter(
                    connection_id=OuterRef("pk"),
                    tenant=self.request.tenant,
                    created_at__gte=since,
                    **filters,
                )
                .order_by()
                .values("connection_id")
                .annotate(total=Count("*"))
                .values("total")
            )
            return Coalesce(Subquery(counts), 0)

        connections = connections.annotate(
            syncs_ok=recent_count(SyncLog, succeeded=True),
            syncs_failed=recent_count(SyncLog, succeeded=False),
            inbound_ok=recent_count(SyncLog, direction="inbound", succeeded=True),
            inbound_failed=recent_count(SyncLog, direction="inbound", succeeded=False),
            outbound_ok=recent_count(SyncLog, direction="outbound", succeeded=True),
            outbound_failed=recent_count(SyncLog, direction="outbound", succeeded=False),
            deliveries_accepted=recent_count(
                WebhookDelivery, status=WebhookDelivery.Status.ACCEPTED
            ),
            deliveries_refused=recent_count(
                WebhookDelivery,
                status__in=(
                    WebhookDelivery.Status.REJECTED,
                    WebhookDelivery.Status.RATE_LIMITED,
                    WebhookDelivery.Status.FAILED,
                ),
            ),
        )
        if state == "failing":
            connections = connections.filter(
                Q(syncs_failed__gt=0) | Q(deliveries_refused__gt=0)
            )
        return connections.order_by("connector", "label")

    @action(detail=True, methods=["get"])
    def activity(self, request, pk=None):
        connection = self.get_object()
        limit = bounded_int(request.query_params.get("limit"), default=25, maximum=100)
        return Response(
            {
                "syncs": SyncLogSerializer(connection.sync_logs.all()[:limit], many=True).data,
                "deliveries": WebhookDeliverySerializer(
                    connection.webhook_deliveries.order_by("-created_at")[:limit], many=True
                ).data,
            }
        )

    @action(detail=True, methods=["post"])
    def test(self, request, pk=None):
        connection = self.get_object()
        connector = connector_registry.try_get(connection.connector)
        if connector is None:
            return Response(
                {
                    "ok": False,
                    "stage": "installed",
                    "detail": f"no connector named '{connection.connector}' is installed here",
                }
            )

        missing = connector.validate_connection(
            connection.config or {}, connection.credentials or {}
        )
        if missing:
            return Response(
                {
                    "ok": False,
                    "stage": "config",
                    "detail": f"missing config: {', '.join(sorted(missing))}",
                }
            )

        if connection.connector in FIXED_GRADEBOOKS:
            error = _fixed_gradebook_error(request.tenant, connection.config)
            if error:
                return Response({"ok": False, "stage": "config", "detail": error})

        if not connector.is_source:
            return Response(
                {
                    "ok": True,
                    "stage": "config",
                    "detail": (
                        f"{connector.title or connector.name} is a sink; its configuration is "
                        "complete and it is not probed live so that a test cannot deliver a "
                        "real grade"
                    ),
                }
            )

        started = timezone.now()
        try:
            from gradellm.integrations.tasks import fetch_pending, process_fetched

            egress.guard_config(
                connection.config, credentials=connection.credentials, connector=connector.name
            )
            if connector.name == "telegram_bot":
                connector.check(connection)
                return Response(
                    {
                        "ok": True,
                        "stage": "config",
                        "detail": "Bot credentials verified. No messages were read or sent.",
                    }
                )
            fetched, _state = fetch_pending(connection, connector, preview=True)
            report = process_fetched(connection, fetched, preview=True)
        except Exception as exc:
            detail = scrub(f"{type(exc).__name__}: {exc}", connection)
            SyncLog.objects.create(
                tenant=connection.tenant,
                connection=connection,
                direction="inbound",
                event="test",
                succeeded=False,
                items=0,
                detail=detail[:2000],
                duration_ms=int((timezone.now() - started).total_seconds() * 1000),
            )
            return Response({"ok": False, "stage": "fetch", "detail": detail[:500]})

        SyncLog.objects.create(
            tenant=connection.tenant,
            connection=connection,
            direction="inbound",
            event="test",
            succeeded=True,
            items=len(fetched),
            detail="probe only - nothing was ingested",
            duration_ms=int((timezone.now() - started).total_seconds() * 1000),
        )
        return Response(
            {
                "ok": True,
                "stage": "fetch",
                "available": len(fetched),
                "mapped": report.mapped,
                "unchanged": report.unchanged,
                "unmapped": report.unmapped,
                "unmapped_refs": report.unmapped_refs,
                "detail": (
                    f"Reached {connector.title or connector.name}. "
                    f"{report.mapped - report.unchanged} ready to import, "
                    f"{report.unchanged} unchanged, {report.unmapped} unmapped. Nothing was imported."
                ),
            }
        )

    @action(detail=True, methods=["post"])
    def sync(self, request, pk=None):
        connection = self.get_object()
        if not connection.is_active:
            return Response(
                {"detail": "resume the connection before syncing"},
                status=status.HTTP_409_CONFLICT,
            )
        connector = connector_registry.try_get(connection.connector)
        if connector is None or not connector.is_source:
            return Response(
                {"detail": "only a source connector can be synced"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from gradellm.integrations.tasks import poll_connection

        result = poll_connection.delay(str(connection.id))
        self._audit(request, "integration.connection.synced", connection, {})
        return Response(
            {"task_id": getattr(result, "id", ""), "connection": str(connection.id)},
            status=status.HTTP_202_ACCEPTED,
        )
