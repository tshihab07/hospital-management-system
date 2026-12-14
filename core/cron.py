"""Scheduled job endpoints invoked by Vercel Cron.

Vercel calls these routes with an ``Authorization: Bearer <CRON_SECRET>``
header (``CRON_SECRET`` is configured in the project environment). The views
are deliberately small and idempotent so a missed or retried run is harmless.
"""

from __future__ import annotations

import secrets

from django.conf import settings
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET


def _authorised(request) -> bool:
    expected = getattr(settings, "CRON_SECRET", "") or ""
    if not expected:
        # Never run privileged jobs without a configured secret. In DEBUG the
        # endpoint stays reachable for local smoke tests only.
        return bool(settings.DEBUG)
    header = request.headers.get("Authorization", "")
    token = header.removeprefix("Bearer ").strip()
    if not token:
        token = request.GET.get("token", "")
    return bool(token) and secrets.compare_digest(token, expected)


@csrf_exempt
@require_GET
def daily_accrual(request):
    """Accrue one day of IPD bed/nursing/doctor charges."""
    if not _authorised(request):
        return JsonResponse({"detail": "unauthorised"}, status=401)

    from apps.ipd import services

    count = services.accrue_daily_charges()
    return JsonResponse(
        {
            "status": "ok",
            "job": "daily_accrual",
            "date": timezone.localdate().isoformat(),
            "created": count,
        }
    )
