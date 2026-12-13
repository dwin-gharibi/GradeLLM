from __future__ import annotations

import warnings
from getpass import GetPassWarning, getpass

from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import Q

from gradellm.tenancy.models import Membership, Role, Tenant
from gradellm.tenancy.onboarding import RESERVED_SLUGS, SLUG
from gradellm.tenancy.services import record_audit


def _check_available(slug: str, email: str) -> None:
    if Tenant.objects.filter(slug__iexact=slug).exists():
        raise CommandError("That workspace slug is already in use.")
    account = Q(username__iexact=email) | Q(email__iexact=email)
    if get_user_model().objects.filter(account).exists():
        raise CommandError("An account already uses that email address or username.")


def _read_password(user) -> str:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            password = getpass("Owner password (at least 12 characters): ")
            confirmation = getpass("Confirm owner password: ")
    except (GetPassWarning, EOFError, KeyboardInterrupt):
        raise CommandError("Password entry cancelled. Use an interactive terminal.") from None
    if password != confirmation:
        raise CommandError("The passwords do not match.")
    if len(password) < 12:
        raise CommandError("The password must contain at least 12 characters.")
    try:
        password_validation.validate_password(password, user=user)
    except ValidationError as exc:
        raise CommandError(" ".join(exc.messages)) from None
    return password


class Command(BaseCommand):
    help = "Create a workspace and a new local owner without enabling public registration."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--name", required=True, help="Workspace display name.")
        parser.add_argument("--slug", required=True, help="Unique workspace slug.")
        parser.add_argument("--email", required=True, help="New owner's email and login.")

    def handle(self, *args, **options) -> None:
        name = options["name"].strip()
        slug = options["slug"].strip()
        user_model = get_user_model()
        email = user_model.normalize_username(options["email"].strip()).lower()
        if not name or len(name) > 200:
            raise CommandError("Provide a workspace name of 1 to 200 characters.")
        if len(slug) > 64 or not SLUG.fullmatch(slug):
            raise CommandError(
                "Use up to 64 lowercase letters and digits separated by single hyphens."
            )
        if slug in RESERVED_SLUGS:
            raise CommandError("That workspace slug is reserved.")
        if len(email) > 150:
            raise CommandError("The owner email must fit the 150-character login limit.")
        try:
            validate_email(email)
        except ValidationError:
            raise CommandError("Provide a valid owner email address.") from None

        _check_available(slug, email)
        password = _read_password(user_model(username=email, email=email))
        try:
            with transaction.atomic():
                _check_available(slug, email)
                tenant = Tenant.objects.create(name=name, slug=slug)
                owner = user_model.objects.create_user(
                    username=email, email=email, password=password
                )
                Membership.objects.create(tenant=tenant, user=owner, role=Role.OWNER)
                record_audit(
                    tenant=tenant,
                    actor=owner,
                    action="tenant.created",
                    target=tenant,
                    payload={"organisation": name, "slug": slug, "source": "create_workspace"},
                )
        except IntegrityError:
            raise CommandError(
                "Could not create the workspace. Check that the slug and login are available."
            ) from None

        self.stdout.write(self.style.SUCCESS(f"Created workspace '{slug}' with one owner."))
