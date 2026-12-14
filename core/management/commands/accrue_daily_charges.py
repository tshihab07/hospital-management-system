"""Accrue one day of IPD charges (manual/cron fallback)."""

from __future__ import annotations

import datetime as dt

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Accrue bed, nursing and doctor-visit charges for admitted patients."

    def add_arguments(self, parser):
        parser.add_argument(
            "--date",
            help="Charge date (YYYY-MM-DD). Defaults to today.",
        )

    def handle(self, *args, **options):
        from apps.ipd import services

        charge_date = None
        if options.get("date"):
            try:
                charge_date = dt.date.fromisoformat(options["date"])
            except ValueError as exc:
                raise CommandError("--date must be in YYYY-MM-DD format.") from exc
        created = services.accrue_daily_charges(charge_date=charge_date)
        self.stdout.write(
            self.style.SUCCESS(
                f"Accrued {created} daily charge row(s) for "
                f"{charge_date or 'today'}."
            )
        )
