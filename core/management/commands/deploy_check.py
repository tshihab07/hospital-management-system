"""Post-build smoke check for a production deployment.

Run after ``migrate`` and ``collectstatic`` in the Vercel build (see
``vercel.json``). It verifies the pieces that are most likely to be missing in a
serverless deploy and exits non-zero so the build fails loudly:

* database reachability and applied migrations
* a real ``SECRET_KEY`` and non-SQLite database (when guards are on)
* the static-files manifest produced by ``collectstatic``
* the pure-Python PDF renderer
* the login template

Usage::

    python manage.py deploy_check
    python manage.py deploy_check --skip-db
"""

from __future__ import annotations

import io
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import connection
from django.db.migrations.executor import MigrationExecutor


class _Result:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.passed: int = 0

    def ok(self, label: str) -> None:
        self.passed += 1
        self.info(f"PASS  {label}")

    def fail(self, label: str, detail: str = "") -> None:
        self.errors.append(f"{label}: {detail}" if detail else label)
        self.info(f"FAIL  {label}" + (f" — {detail}" if detail else ""))

    def warn(self, label: str, detail: str = "") -> None:
        self.warnings.append(f"{label}: {detail}" if detail else label)
        self.info(f"WARN  {label}" + (f" — {detail}" if detail else ""))

    @staticmethod
    def info(message: str) -> None:
        print(message)


class Command(BaseCommand):
    help = "Verify a deployed IHMS instance (DB, migrations, static, PDF, templates)."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--skip-db",
            action="store_true",
            help="Do not connect to the database.",
        )

    def handle(self, *args, **options) -> None:
        result = _Result()

        self._check_settings(result)
        if not options["skip_db"]:
            self._check_database(result)
            self._check_migrations(result)
        self._check_static(result)
        self._check_pdf(result)
        self._check_templates(result)

        self.stdout.write("")
        self.stdout.write(
            f"{result.passed} passed · {len(result.warnings)} warning(s) · "
            f"{len(result.errors)} error(s)"
        )
        for warning in result.warnings:
            self.stdout.write(self.style.WARNING(f"  • {warning}"))
        if result.errors:
            for error in result.errors:
                self.stderr.write(self.style.ERROR(f"  • {error}"))
            raise SystemExit(1)
        self.stdout.write(self.style.SUCCESS("Deployment checks passed."))

    # -- individual checks -------------------------------------------------
    def _check_settings(self, result: _Result) -> None:
        # Outside a guarded production environment (local `deploy_check`) these
        # are warnings so the command is still useful for smoke-testing.
        strict = getattr(settings, "PRODUCTION_GUARDS", False)
        report = (lambda *a, **k: result.fail(*a, **k)) if strict else (
            lambda *a, **k: result.warn(*a, **k)
        )

        if settings.DEBUG:
            report("DEBUG is False", "DEBUG=True")
        else:
            result.ok("DEBUG is False")

        secret = getattr(settings, "SECRET_KEY", "") or ""
        if secret in getattr(settings, "INSECURE_SECRET_KEYS", set()) or len(secret) < 32:
            report("SECRET_KEY is secure", "missing, short, or a dev default")
        else:
            result.ok("SECRET_KEY is secure")

        domain = getattr(settings, "PRODUCTION_DOMAIN", "")
        if domain and domain not in settings.ALLOWED_HOSTS and "*" not in settings.ALLOWED_HOSTS:
            report(
                "PRODUCTION_DOMAIN is in ALLOWED_HOSTS",
                f"{domain!r} not in {settings.ALLOWED_HOSTS}",
            )
        else:
            result.ok("PRODUCTION_DOMAIN is in ALLOWED_HOSTS")

        if strict:
            result.ok("Production guards are enabled")
        else:
            result.warn(
                "Production guards are disabled",
                "set VERCEL_ENV=production or ENFORCE_PROD_GUARDS=1",
            )

    def _check_database(self, result: _Result) -> None:
        engine = settings.DATABASES["default"]["ENGINE"]
        if engine.endswith("sqlite3"):
            result.warn("Database is not SQLite", "SQLite is ephemeral on Vercel")
        else:
            result.ok("Database is not SQLite")

        try:
            connection.ensure_connection()
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
        except Exception as exc:  # noqa: BLE001 - report, do not crash
            result.fail("Database connection", str(exc))
        else:
            result.ok("Database connection")

    def _check_migrations(self, result: _Result) -> None:
        try:
            executor = MigrationExecutor(connection)
            plan = executor.migration_plan(executor.loader.graph.leaf_nodes())
        except Exception as exc:  # noqa: BLE001
            result.fail("Migrations applied", str(exc))
            return
        if plan:
            pending = ", ".join(f"{m.app_label}.{m.name}" for m, _ in plan[:5])
            result.fail("Migrations applied", f"pending: {pending}")
        else:
            result.ok("Migrations applied")

    def _check_static(self, result: _Result) -> None:
        manifest = Path(settings.STATIC_ROOT) / "staticfiles.json"
        if manifest.exists() and manifest.stat().st_size > 0:
            result.ok("Static manifest exists")
        else:
            result.fail(
                "Static manifest exists",
                f"{manifest} missing; run collectstatic",
            )

    def _check_pdf(self, result: _Result) -> None:
        try:
            from core.pdf import render_pdf, renderer_available
        except Exception as exc:  # noqa: BLE001
            result.fail("PDF renderer available", str(exc))
            return
        if not renderer_available():
            result.fail("PDF renderer available", "xhtml2pdf is not installed")
            return
        try:
            pdf = render_pdf("<html><body><h1>IHMS</h1></body></html>")
        except Exception as exc:  # noqa: BLE001
            result.fail("PDF renderer renders", str(exc))
            return
        if pdf[:4] != b"%PDF":
            result.fail("PDF renderer renders", "output is not a PDF")
            return
        result.ok(f"PDF renderer renders ({len(pdf)} bytes)")

    def _check_templates(self, result: _Result) -> None:
        from django.template.loader import get_template

        for name in (
            "registration/login.html",
            "layouts/app.html",
            "billing/receipt_pdf.html",
            "lab/report_pdf.html",
        ):
            try:
                get_template(name)
            except Exception as exc:  # noqa: BLE001
                result.fail(f"Template {name}", str(exc))
            else:
                result.ok(f"Template {name}")
