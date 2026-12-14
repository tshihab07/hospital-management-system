"""Deployment safety checks for IHMS.

Django auto-discovers this module. The checks below are *only* active when
``PRODUCTION_GUARDS`` is on (production settings with ``VERCEL_ENV=production``
or an explicit ``ENFORCE_PROD_GUARDS=1``), so local development and CI are
unaffected while a misconfigured production deploy fails loudly instead of
booting with an insecure default.
"""

from __future__ import annotations

from django.conf import settings
from django.core.checks import Error, Warning, register
from django.core.checks import Tags


def _database_is_sqlite() -> bool:
    try:
        engine = settings.DATABASES["default"]["ENGINE"]
    except KeyError:  # pragma: no cover - defensive
        return True
    return engine.endswith("sqlite3")


@register(Tags.security)
def production_guards(app_configs, **kwargs):
    """Reject insecure defaults when the production guards are enabled."""
    if not getattr(settings, "PRODUCTION_GUARDS", False):
        return []

    errors = []

    secret_key = getattr(settings, "SECRET_KEY", "") or ""
    insecure_keys = getattr(settings, "INSECURE_SECRET_KEYS", set())
    if secret_key in insecure_keys or len(secret_key) < 32:
        errors.append(
            Error(
                "SECRET_KEY is missing, too short, or a known development value.",
                hint=(
                    "Set a long random SECRET_KEY in the production environment "
                    "(>= 32 characters). Generate one with "
                    "`python -c \"from django.core.management.utils import "
                    "get_random_secret_key as k; print(k())\"`."
                ),
                id="ihms.E001",
            )
        )

    if _database_is_sqlite():
        errors.append(
            Error(
                "Production is configured to use SQLite (ephemeral on Vercel).",
                hint=(
                    "Set USE_REMOTE_DB=True with DATABASE_POOLER_URL (or set "
                    "DATABASE_URL_LOCAL) so data persists across deployments."
                ),
                id="ihms.E002",
            )
        )

    return errors


@register(Tags.security)
def production_warnings(app_configs, **kwargs):
    """Non-fatal production configuration warnings."""
    if not getattr(settings, "PRODUCTION_GUARDS", False):
        return []

    warnings = []

    password = getattr(settings, "SUPER_ADMIN_PASSWORD", "") or ""
    if password in {
        "",
        "admin",
        "password",
        "change-me",
        "change-me-to-a-long-random-string",
    } or len(password) < 8:
        warnings.append(
            Warning(
                "ADMIN_PASSWORD is unset or a known default; the super-admin "
                "seed will not reset the account to a weak password.",
                hint="Set a strong ADMIN_PASSWORD in the production environment.",
                id="ihms.W001",
            )
        )

    if settings.IHMS.get("PORTAL_VERIFICATION_SANDBOX"):  # type: ignore[attr-defined]
        warnings.append(
            Warning(
                "Patient-portal verification is running in sandbox mode in "
                "production; one-time codes may be exposed.",
                hint="Set PORTAL_VERIFICATION_SANDBOX=False and configure an "
                "email/SMS provider.",
                id="ihms.W002",
            )
        )

    return warnings
