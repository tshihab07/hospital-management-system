"""Create (or update) the IHMS Super Admin from environment variables.

Usage::

    python manage.py seed_superadmin
"""

from __future__ import annotations

import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

logger = logging.getLogger(__name__)

#: Passwords that must never be installed on a production superuser.
WEAK_PASSWORDS = {
    "",
    "admin",
    "password",
    "change-me",
    "change-me-to-a-long-random-string",
}


class Command(BaseCommand):
    """Seed the Super Admin account used to access the /admin control panel."""

    help = "Create or update the super admin account from .env (ADMIN_USERNAME, ADMIN_PASSWORD, ADMIN_EMAIL)."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--username",
            default=None,
            help="Override ADMIN_USERNAME from settings.",
        )
        parser.add_argument(
            "--password",
            default=None,
            help="Override ADMIN_PASSWORD from settings.",
        )
        parser.add_argument(
            "--email",
            default=None,
            help="Override ADMIN_EMAIL from settings.",
        )

    @transaction.atomic
    def handle(self, *args, **options) -> None:
        User = get_user_model()

        username = options["username"] or settings.SUPER_ADMIN_USERNAME
        password = options["password"] or settings.SUPER_ADMIN_PASSWORD
        email = options["email"] or settings.SUPER_ADMIN_EMAIL

        if not username:
            raise CommandError("ADMIN_USERNAME (or --username) is required.")

        existing = User.objects.filter(username=username).first()

        # Never install (or reset to) a known-weak password. If the account
        # already exists we leave its password untouched and warn; if it does
        # not exist the deploy must supply a real password, so fail loudly.
        if password in WEAK_PASSWORDS or len(password) < 8:
            if existing is None:
                raise CommandError(
                    "ADMIN_PASSWORD is missing or too weak. Set a strong "
                    "password (>= 8 characters) in the production environment "
                    "before creating the super admin."
                )
            self.stderr.write(
                self.style.WARNING(
                    f"Refusing to reset super admin '{username}' to a weak "
                    "password; existing credentials were left unchanged."
                )
            )
            logger.warning(
                "Skipped password reset for super admin '%s' (weak/default "
                "ADMIN_PASSWORD).",
                username,
            )
            return

        user, created = User.objects.get_or_create(
            username=username,
            defaults={"email": email or ""},
        )

        user.email = email or user.email
        user.is_staff = True
        user.is_superuser = True
        user.is_active = True
        user.set_password(password)
        user.save()

        self._assign_super_admin_role(user)

        verb = "Created" if created else "Updated"
        self.stdout.write(
            self.style.SUCCESS(
                f"{verb} super admin '{username}' ({email or 'no email'})."
            )
        )
        logger.info("%s super admin '%s'.", verb, username)

    @staticmethod
    def _assign_super_admin_role(user) -> None:
        """Attach the Super Admin role when it has been seeded."""
        from apps.accounts.models import Role

        role = Role.objects.filter(name="Super Admin").first()
        if role is not None:
            user.roles.add(role)
