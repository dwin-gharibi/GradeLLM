from __future__ import annotations

from rest_framework import serializers

from gradellm.spend import catalog, services
from gradellm.spend.models import SpendRecord, VirtualKey
from gradellm.spend.windows import BudgetWindow


class VirtualKeySerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="api_key.name", max_length=128)
    prefix = serializers.CharField(source="api_key.prefix", read_only=True)
    expires_at = serializers.DateTimeField(
        source="api_key.expires_at", required=False, allow_null=True
    )
    scopes = serializers.ListField(
        source="api_key.scopes", child=serializers.CharField(), required=False
    )
    revoked_at = serializers.DateTimeField(source="api_key.revoked_at", read_only=True)
    is_enabled = serializers.BooleanField(read_only=True)
    spend = serializers.SerializerMethodField()

    class Meta:
        model = VirtualKey
        fields = (
            "id",
            "name",
            "prefix",
            "scopes",
            "expires_at",
            "revoked_at",
            "disabled_at",
            "is_enabled",
            "max_budget_usd",
            "budget_window",
            "allowed_model_groups",
            "rpm_limit",
            "tpm_limit",
            "owner",
            "team",
            "purpose",
            "metadata",
            "spend",
            "created_at",
        )
        read_only_fields = ("id", "created_at")

    def get_spend(self, key: VirtualKey) -> dict:
        totals = (self.context.get("spend_by_key") or {}).get(str(key.id))
        return {
            "window": key.budget_window,
            "cost_usd": services.usd(totals.cost_usd if totals else 0),
            "calls": totals.calls if totals else 0,
            "tokens": totals.total_tokens if totals else 0,
            "budget_usd": (
                services.usd(key.max_budget_usd) if key.max_budget_usd is not None else None
            ),
        }

    def validate_allowed_model_groups(self, value):
        return services.validate_model_groups(value)

    def validate_budget_window(self, value):
        if value not in BudgetWindow.values:
            raise serializers.ValidationError(
                f"must be one of: {', '.join(BudgetWindow.values)}"
            )
        return value


class VirtualKeyCreateSerializer(VirtualKeySerializer):
    class Meta(VirtualKeySerializer.Meta):
        pass


class SpendRecordSerializer(serializers.ModelSerializer):
    key_id = serializers.CharField(source="virtual_key_id", read_only=True)
    key_name = serializers.SerializerMethodField()
    run_id = serializers.CharField(read_only=True)
    total_tokens = serializers.IntegerField(read_only=True)

    class Meta:
        model = SpendRecord
        fields = (
            "id",
            "created_at",
            "key_id",
            "key_name",
            "run_id",
            "judge",
            "model_group",
            "model",
            "prompt_tokens",
            "completion_tokens",
            "total_tokens",
            "cost_usd",
            "latency_ms",
            "outcome",
            "refusal_code",
        )

    def get_key_name(self, record: SpendRecord) -> str:
        if record.virtual_key_id is None:
            return "unattributed"
        return record.virtual_key.api_key.name


def catalogue() -> dict:
    return {group: catalog.judges_in(group) for group in catalog.known_groups()}
