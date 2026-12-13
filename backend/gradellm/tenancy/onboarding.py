from __future__ import annotations

import re

from django.conf import settings
from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from gradellm.api.params import object_body
from gradellm.api.throttling import ResilientAnonRateThrottle
from gradellm.core.requests import client_ip
from gradellm.tenancy.models import AuditLog, Membership, PlatformAccess, Role, Tenant
from gradellm.tenancy.services import record_audit

tokens = PasswordResetTokenGenerator()

SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
RESERVED_SLUGS = frozenset({"admin", "api", "static", "media", "signin", "signup", "new"})


class AuthOptionsSerializer(serializers.Serializer):
    registration = serializers.BooleanField()
    password_login = serializers.BooleanField()
    password_reset = serializers.BooleanField()
    key_login = serializers.BooleanField()


class AuthOptionsView(APIView):
    authentication_classes: list = []
    permission_classes = [AllowAny]
    throttle_classes: list = []
    serializer_class = AuthOptionsSerializer

    def get(self, request):
        return Response(PlatformAccess.options(), headers={"Cache-Control": "no-store"})


class AuthMethodEnabled(BasePermission):
    messages = {
        "registration": "Public registration is disabled on this deployment.",
        "password_login": "Password sign-in is disabled on this deployment.",
        "password_reset": "Password resets are disabled on this deployment.",
    }

    def has_permission(self, request, view):
        if request.method == "OPTIONS":
            return True
        self.message = self.messages[view.auth_method]
        return PlatformAccess.options()[view.auth_method]


class SignUpThrottle(ResilientAnonRateThrottle):
    scope = "signup"


class PasswordResetThrottle(ResilientAnonRateThrottle):
    scope = "password_reset"


class LoginThrottle(ResilientAnonRateThrottle):
    scope = "login"


class ThrottledTokenObtainPairView(TokenObtainPairView):
    auth_method = "password_login"
    permission_classes = [AuthMethodEnabled]
    throttle_classes = [LoginThrottle]


class PasswordBoundRefreshSerializer(TokenRefreshSerializer):
    def validate(self, attrs):
        JWTAuthentication().get_user(self.token_class(attrs["refresh"]))
        return super().validate(attrs)


class ThrottledTokenRefreshView(TokenRefreshView):
    auth_method = "password_login"
    permission_classes = [AuthMethodEnabled]
    serializer_class = PasswordBoundRefreshSerializer
    throttle_classes = [LoginThrottle]


class SignUpSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=12)
    organisation = serializers.CharField(max_length=200)
    slug = serializers.SlugField(max_length=64, required=False, allow_blank=True)

    def validate_password(self, value: str) -> str:
        password_validation.validate_password(value)
        return value

    def validate_email(self, value: str) -> str:
        if get_user_model().objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError(
                "an account already exists for that address - sign in, or reset the password"
            )
        return value

    def validate_slug(self, value: str) -> str:
        if not value:
            return value
        if not SLUG.match(value):
            raise serializers.ValidationError(
                "lower case letters, digits and single hyphens only"
            )
        if value in RESERVED_SLUGS:
            raise serializers.ValidationError(f"'{value}' is reserved")
        return value


def _slugify(organisation: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", organisation.lower()).strip("-")[:56] or "tenant"
    return base if base not in RESERVED_SLUGS else f"{base}-org"


def _unique_slug(base: str) -> str:
    candidate = base
    suffix = 2
    while Tenant.objects.filter(slug=candidate).exists():
        candidate = f"{base[:58]}-{suffix}"
        suffix += 1
    return candidate


def _issue(user) -> dict:
    refresh = RefreshToken.for_user(user)
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


class IssuedTokensSerializer(serializers.Serializer):
    access = serializers.CharField()
    refresh = serializers.CharField()


class RegisteredTenantSerializer(serializers.Serializer):
    slug = serializers.SlugField()
    name = serializers.CharField()


class SignUpResultSerializer(serializers.Serializer):
    tenant = RegisteredTenantSerializer()
    tokens = IssuedTokensSerializer()


class SignUpView(APIView):
    auth_method = "registration"
    permission_classes = [AuthMethodEnabled]
    authentication_classes: list = []
    throttle_classes = [SignUpThrottle]

    @extend_schema(request=SignUpSerializer, responses={201: SignUpResultSerializer})
    @transaction.atomic
    def post(self, request):
        payload = SignUpSerializer(data=object_body(request))
        payload.is_valid(raise_exception=True)
        data = payload.validated_data

        user_model = get_user_model()
        user = user_model.objects.create_user(
            username=data["email"][:150],
            email=data["email"],
            password=data["password"],
        )

        slug = _unique_slug(data.get("slug") or _slugify(data["organisation"]))
        try:
            tenant = Tenant.objects.create(slug=slug, name=data["organisation"])
        except IntegrityError:  # pragma: no cover
            raise serializers.ValidationError(
                {"slug": "that workspace name was taken while you were signing up"}
            ) from None

        Membership.objects.create(tenant=tenant, user=user, role=Role.OWNER)
        record_audit(
            tenant=tenant,
            action="tenant.created",
            actor=user,
            target=tenant,
            payload={"organisation": data["organisation"], "slug": slug},
            ip_address=client_ip(request),
        )

        return Response(
            {
                "tenant": {"slug": tenant.slug, "name": tenant.name},
                "tokens": _issue(user),
            },
            status=status.HTTP_201_CREATED,
        )


def _can_set_password(user) -> bool:
    if not user.is_active:
        return False
    if user.has_usable_password():
        return True
    local_memberships = Membership.objects.filter(user=user, tenant__is_active=True)
    membership_ids = [str(pk) for pk in local_memberships.values_list("pk", flat=True)]
    return AuditLog.objects.filter(
        action="tenant.member.added",
        target_type="Membership",
        target_id__in=membership_ids,
        payload__created_local_account=True,
    ).exists()


class PasswordResetEmailSerializer(serializers.Serializer):
    email = serializers.EmailField()


class PasswordResetAcceptedSerializer(serializers.Serializer):
    detail = serializers.CharField(
        help_text="The same message is returned whether or not an eligible account exists."
    )


class PasswordResetRequestView(APIView):
    auth_method = "password_reset"
    permission_classes = [AuthMethodEnabled]
    authentication_classes: list = []
    throttle_classes = [PasswordResetThrottle]

    ACCEPTED = {
        "detail": (
            "If an account exists for that address, a reset link is on its way. "
            "The link is good for a limited time and stops working once it is used."
        )
    }

    @extend_schema(
        request=PasswordResetEmailSerializer, responses=PasswordResetAcceptedSerializer
    )
    def post(self, request):
        email = (object_body(request).get("email") or "").strip()
        if not email:
            raise serializers.ValidationError({"email": "required"})

        user = get_user_model().objects.filter(email__iexact=email).first()
        if user is None or not _can_set_password(user):
            return Response(self.ACCEPTED)

        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = tokens.make_token(user)
        base = getattr(settings, "GRADELLM", {}).get("CONSOLE_URL", "").rstrip("/")
        link = f"{base}/signin/reset?uid={uid}&token={token}" if base else ""

        send_mail(
            subject="Reset your GradeLLM password",
            message=(
                "Somebody asked to reset the password for this address.\n\n"
                f"{link or f'uid={uid} token={token}'}\n\n"
                "If that was not you, nothing has changed and you can ignore this."
            ),
            from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@gradellm.local"),
            recipient_list=[user.email],
            fail_silently=True,
        )
        return Response(self.ACCEPTED)


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    password = serializers.CharField(write_only=True, min_length=12)

    def validate_password(self, value: str) -> str:
        password_validation.validate_password(value)
        return value


class PasswordChangedSerializer(serializers.Serializer):
    detail = serializers.CharField()
    tokens = IssuedTokensSerializer()


class PasswordResetConfirmView(APIView):
    auth_method = "password_reset"
    permission_classes = [AuthMethodEnabled]
    authentication_classes: list = []
    throttle_classes = [PasswordResetThrottle]

    @extend_schema(request=PasswordResetConfirmSerializer, responses=PasswordChangedSerializer)
    @transaction.atomic
    def post(self, request):
        payload = PasswordResetConfirmSerializer(data=object_body(request))
        payload.is_valid(raise_exception=True)
        data = payload.validated_data

        try:
            pk = force_str(urlsafe_base64_decode(data["uid"]))
            user = get_user_model().objects.select_for_update().get(pk=pk)
        except Exception:
            raise serializers.ValidationError(
                {"token": "that link is not valid. Ask for a new one."}
            ) from None

        if not _can_set_password(user) or not tokens.check_token(user, data["token"]):
            raise serializers.ValidationError(
                {
                    "token": (
                        "that link has expired or has already been used. " "Ask for a new one."
                    )
                }
            )

        user.set_password(data["password"])
        user.save(update_fields=["password"])

        membership = Membership.objects.filter(user=user).select_related("tenant").first()
        if membership is not None:
            record_audit(
                tenant=membership.tenant,
                action="tenant.password_reset",
                actor=user,
                target=user,
                payload={},
                ip_address=client_ip(request),
            )

        return Response({"detail": "Password changed.", "tokens": _issue(user)})


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True)
    password = serializers.CharField(write_only=True, min_length=12)

    def validate_password(self, value: str) -> str:
        password_validation.validate_password(value)
        return value


class ChangePasswordView(APIView):
    auth_method = "password_login"
    permission_classes = [IsAuthenticated, AuthMethodEnabled]

    @extend_schema(request=ChangePasswordSerializer, responses=PasswordChangedSerializer)
    def post(self, request):
        payload = ChangePasswordSerializer(data=object_body(request))
        payload.is_valid(raise_exception=True)
        data = payload.validated_data

        user = request.user
        if not getattr(user, "check_password", None) or not user.check_password(
            data["current_password"]
        ):
            raise serializers.ValidationError({"current_password": "that is not your password"})

        from django.contrib.auth import update_session_auth_hash

        user.set_password(data["password"])
        user.save(update_fields=["password"])
        update_session_auth_hash(request, user)
        return Response({"detail": "Password changed.", "tokens": _issue(user)})


__all__ = [
    "AuthOptionsView",
    "ChangePasswordView",
    "PasswordResetConfirmView",
    "PasswordResetRequestView",
    "SignUpView",
]
