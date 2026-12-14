"""Service-level tests for the Patient Portal (RULES Phase 15)."""

from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

from .. import services
from ..models import (
    MedicalRecordRequestStatus,
    NotificationPreference,
    PatientPortalLog,
    PortalAction,
    VerificationChannel,
)
from . import factories

pytestmark = pytest.mark.django_db

User = get_user_model()


def test_register_creates_dormant_account_and_verification():
    patient = factories.make_patient()
    user, verification, _ = services.register_portal_account(
        uhid=patient.uhid,
        phone=patient.phone,
        email=patient.email,
        password="PortalPass123",
    )
    assert user.is_active is False
    assert user.username == patient.uhid
    patient.refresh_from_db()
    assert patient.portal_user_id == user.pk
    assert verification.is_verified is False
    assert verification.channel == VerificationChannel.EMAIL
    assert PatientPortalLog.objects.filter(
        patient=patient, action=PortalAction.REGISTER
    ).exists()


def test_register_rejects_wrong_phone():
    patient = factories.make_patient()
    with pytest.raises(ValueError):
        services.register_portal_account(
            uhid=patient.uhid,
            phone="01711111111",
            email="",
            password="PortalPass123",
        )


def test_register_rejects_unknown_uhid():
    with pytest.raises(ValueError):
        services.register_portal_account(
            uhid="NOPE-0001", phone="01700000000", email="", password="PortalPass123"
        )


def test_register_rejects_second_account():
    patient, _ = factories.make_portal_user()
    with pytest.raises(ValueError):
        services.register_portal_account(
            uhid=patient.uhid,
            phone=patient.phone,
            email="",
            password="PortalPass123",
        )


def test_register_falls_back_to_phone_channel_without_email():
    patient = factories.make_patient(email="")
    _user, verification, _ = services.register_portal_account(
        uhid=patient.uhid, phone=patient.phone, email="", password="PortalPass123"
    )
    assert verification.channel == VerificationChannel.PHONE


def test_verify_activates_account():
    patient = factories.make_patient()
    user, verification, _ = services.register_portal_account(
        uhid=patient.uhid,
        phone=patient.phone,
        email=patient.email,
        password="PortalPass123",
    )
    activated = services.verify_portal_account(
        verification=verification, code=verification.code
    )
    assert activated.pk == user.pk
    user.refresh_from_db()
    assert user.is_active is True
    assert PatientPortalLog.objects.filter(
        patient=patient, action=PortalAction.VERIFY
    ).exists()


def test_verify_rejects_wrong_code():
    patient = factories.make_patient()
    _user, verification, _ = services.register_portal_account(
        uhid=patient.uhid,
        phone=patient.phone,
        email=patient.email,
        password="PortalPass123",
    )
    with pytest.raises(ValueError):
        services.verify_portal_account(verification=verification, code="000000")
    verification.refresh_from_db()
    assert verification.attempts == 1
    assert verification.is_verified is False


def test_verify_rejects_expired_code():
    patient = factories.make_patient()
    _user, verification, _ = services.register_portal_account(
        uhid=patient.uhid,
        phone=patient.phone,
        email=patient.email,
        password="PortalPass123",
    )
    verification.expires_at = timezone.now() - timezone.timedelta(minutes=1)
    verification.save(update_fields=["expires_at"])
    with pytest.raises(ValueError):
        services.verify_portal_account(verification=verification, code=verification.code)


def test_update_profile_only_touches_contact_fields():
    patient, user = factories.make_portal_user()
    services.update_portal_profile(
        patient=patient,
        data={"phone": "01799999999", "full_name_en": "Hacked", "city": "Dhaka"},
        actor=user,
    )
    patient.refresh_from_db()
    assert patient.phone == "01799999999"
    assert patient.city == "Dhaka"
    assert patient.full_name_en != "Hacked"
    assert PatientPortalLog.objects.filter(
        patient=patient, action=PortalAction.PROFILE
    ).exists()


def test_notification_preferences_round_trip():
    patient, _ = factories.make_portal_user()
    services.save_notification_preference(
        patient=patient, data={"sms_enabled": True, "bill_due": False}
    )
    pref = NotificationPreference.objects.get(patient=patient)
    assert pref.sms_enabled is True
    assert pref.bill_due is False


def test_create_record_request_is_logged():
    patient, user = factories.make_portal_user()
    record = services.create_record_request(
        patient=patient,
        data={"purpose": "Insurance claim"},
        actor=user,
    )
    assert record.status == MedicalRecordRequestStatus.PENDING
    assert PatientPortalLog.objects.filter(
        patient=patient, action=PortalAction.RECORD_REQUEST
    ).exists()


def test_staff_provision_creates_active_account_and_message():
    from ..models import PortalMessage, PortalMessageKind

    patient = factories.make_patient()
    user, password = services.provision_portal_account(patient=patient)
    assert user.is_active is True
    assert user.check_password(password)
    patient.refresh_from_db()
    assert patient.portal_user_id == user.pk
    message = PortalMessage.objects.get(patient=patient)
    assert message.kind == PortalMessageKind.ACCOUNT
    assert user.username in message.body


def test_staff_provision_reset_changes_password_once():
    from ..models import PortalMessage

    patient, user = factories.make_portal_user()
    old_hash = user.password
    user2, password = services.provision_portal_account(patient=patient, reset=True)
    assert user2.pk == user.pk
    assert user2.password != old_hash
    assert user2.check_password(password)
    assert PortalMessage.objects.filter(patient=patient).count() == 1


def test_send_portal_message_and_mark_read():
    from ..models import PortalMessage

    patient, _user = factories.make_portal_user()
    message = services.send_portal_message(
        patient=patient,
        subject="Report ready",
        body="Your report is ready to view.",
        deliver=False,
    )
    assert PortalMessage.objects.filter(patient=patient, is_read=False).count() == 1
    assert services.mark_portal_messages_read(patient=patient) == 1
    message.refresh_from_db()
    assert message.is_read is True
    assert message.read_at is not None
