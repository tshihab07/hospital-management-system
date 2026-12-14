"""Tests for the Vercel-Cron endpoints and daily accrual."""

from __future__ import annotations

import pytest
from django.test import override_settings

pytestmark = pytest.mark.django_db


def test_cron_rejects_missing_secret(client):
    with override_settings(CRON_SECRET="top-secret", DEBUG=False):
        response = client.get("/cron/daily-accrual/")
    assert response.status_code == 401


def test_cron_rejects_wrong_secret(client):
    with override_settings(CRON_SECRET="top-secret", DEBUG=False):
        response = client.get(
            "/cron/daily-accrual/", HTTP_AUTHORIZATION="Bearer nope"
        )
    assert response.status_code == 401


def test_cron_runs_accrual_with_bearer_secret(client):
    with override_settings(CRON_SECRET="top-secret", DEBUG=False):
        response = client.get(
            "/cron/daily-accrual/", HTTP_AUTHORIZATION="Bearer top-secret"
        )
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["job"] == "daily_accrual"


def test_cron_runs_accrual_with_query_token(client):
    with override_settings(CRON_SECRET="top-secret", DEBUG=False):
        response = client.get("/cron/daily-accrual/?token=top-secret")
    assert response.status_code == 200
