"""Write operations for the IPD — Admission & Bed Management module (atomic + audit).

Covers the admission advice → bed allocation → care workflow (nursing notes,
MAR, intake/output, transfers) → discharge (order → clearance → summary).
The bed-allocation engine is guarded by row locks and database-level partial
unique constraints so a bed can never be double-booked. IP numbers are minted
via the per-year row-locked :class:`AdmissionSequence` counter (RULES Phase 7).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from core.audit import AuditAction, log_action, model_to_dict_safe

from .models import (Admission, AdmissionSequence, AdmissionStatus, Bed,
                     BedStatus, BedTransfer, DailyCharge, DischargeClearance,
                     DischargeSummary, IntakeOutput, MarAction,
                     MedicationAdministration, NursingNote, Ward)


def _prefix() -> str:
    return settings.IHMS.get("IP_PREFIX", "IP")


def _width() -> int:
    return int(settings.IHMS.get("IP_NUMBER_WIDTH", 5))


@transaction.atomic
def generate_ip_number(now=None) -> str:
    """Mint a ``IP-YYYY-NNNNN`` number using a row-locked per-year counter."""
    now = now or timezone.now()
    seq, _ = AdmissionSequence.objects.get_or_create(year=now.year)
    seq = AdmissionSequence.objects.select_for_update().get(pk=seq.pk)
    seq.last_number += 1
    seq.save(update_fields=["last_number", "updated_at"])
    return f"{_prefix()}-{now.year}-{seq.last_number:0{_width()}d}"


_MASTER_WARD_TYPE_MAP = {
    "general": "general",
    "cabin": "cabin",
    "icu": "icu",
    "ccu": "ccu",
    "hdu": "hdu",
}


@transaction.atomic
def sync_bed_catalogue(*, actor=None, request=None) -> dict:
    """Create/update IPD wards and beds from active Master Data definitions.

    Master Data remains the catalogue of record (definitions), while
    ``ipd.Ward``/``ipd.Bed`` remain the allocation records. The sync is strictly
    additive/upsert: it never deletes or deactivates an IPD row, and it never
    changes the live ``status`` of an existing bed (so an occupied bed stays
    occupied). Existing manual IPD rows without a master link are left alone.
    """
    from apps.masters.models import Bed as MasterBed
    from apps.masters.models import Ward as MasterWard

    created_wards = updated_wards = created_beds = updated_beds = 0
    skipped = 0

    master_wards = MasterWard.objects.filter(is_active=True).order_by("name")
    for master in master_wards:
        ward_type = _MASTER_WARD_TYPE_MAP.get(master.type, "general")
        ward = Ward.objects.filter(master_ward=master).first()
        if ward is None:
            ward, created = Ward.objects.get_or_create(
                name=master.name,
                defaults={
                    "master_ward": master,
                    "ward_type": ward_type,
                    "floor": str(master.floor or ""),
                    "is_active": True,
                },
            )
            if created:
                created_wards += 1
            else:
                # A manually-created ward with the same name: link it instead
                # of duplicating, preserving its existing configuration.
                ward.master_ward = master
                ward.save(update_fields=["master_ward", "updated_at"])
                updated_wards += 1
        else:
            ward.name = master.name
            ward.ward_type = ward_type
            ward.floor = str(master.floor or "")
            ward.is_active = True
            ward.save(
                update_fields=[
                    "name",
                    "ward_type",
                    "floor",
                    "is_active",
                    "updated_at",
                ]
            )
            updated_wards += 1

    for master in MasterBed.objects.filter(is_active=True).select_related(
        "ward", "bed_type"
    ):
        ward = Ward.objects.filter(master_ward=master.ward).first()
        if ward is None:
            skipped += 1
            continue
        rate = master.daily_rate
        if rate is None:
            rate = getattr(master.bed_type, "daily_rate", 0) or 0
        bed = Bed.objects.filter(master_bed=master).first()
        if bed is None:
            bed, created = Bed.objects.get_or_create(
                ward=ward,
                bed_no=master.bed_no,
                defaults={
                    "master_bed": master,
                    "daily_rate": rate,
                    "bed_type": ward.ward_type,
                },
            )
            if created:
                created_beds += 1
            else:
                bed.master_bed = master
                bed.daily_rate = rate
                bed.save(
                    update_fields=["master_bed", "daily_rate", "updated_at"]
                )
                updated_beds += 1
        else:
            bed.ward = ward
            bed.bed_no = master.bed_no
            bed.daily_rate = rate
            bed.bed_type = ward.ward_type
            bed.save(
                update_fields=[
                    "ward",
                    "bed_no",
                    "daily_rate",
                    "bed_type",
                    "updated_at",
                ]
            )
            updated_beds += 1

    result = {
        "wards_created": created_wards,
        "wards_updated": updated_wards,
        "beds_created": created_beds,
        "beds_updated": updated_beds,
        "skipped": skipped,
    }
    log_action(
        AuditAction.CREATE,
        model_name="ipd.Bed",
        object_repr=_("Bed catalogue sync"),
        changes={"action": "sync_bed_catalogue", **result},
        user=actor,
        request=request,
    )
    return result


def _active_admission(patient) -> Admission | None:
    return Admission.objects.filter(
        patient=patient,
        status__in=[
            AdmissionStatus.REQUESTED,
            AdmissionStatus.APPROVED,
            AdmissionStatus.ADMITTED,
            AdmissionStatus.DISCHARGE_REQUESTED,
        ],
    ).first()


@transaction.atomic
def request_admission(
    *,
    patient,
    doctor,
    admission_type=None,
    reason: str,
    admission_note: str = "",
    encounter=None,
    actor=None,
    request=None,
) -> Admission:
    """Create an admission advice (no bed allocated yet)."""
    from .models import AdmissionType

    existing = _active_admission(patient)
    if existing is not None:
        raise ValueError(_("The patient already has an active admission."))
    admission = Admission.objects.create(
        patient=patient,
        doctor=doctor,
        encounter=encounter,
        admission_type=admission_type or AdmissionType.ROUTINE,
        reason=reason,
        admission_note=admission_note,
        created_by=actor if getattr(actor, "pk", None) else None,
    )
    log_action(
        AuditAction.CREATE,
        instance=admission,
        changes=model_to_dict_safe(admission),
        user=actor,
        request=request,
    )
    return admission


@transaction.atomic
def approve_admission(
    *, admission: Admission, actor=None, request=None
) -> Admission:
    """Approve an admission advice so it can be allocated a bed.

    Approval is an explicit clinical sign-off; the patient still needs a bed
    before becoming an inpatient. ``REQUESTED`` admissions remain allocatable
    directly so existing behaviour is unchanged.
    """
    if admission.status != AdmissionStatus.REQUESTED:
        raise ValueError(_("Only requested admissions can be approved."))
    before = model_to_dict_safe(admission)
    admission.status = AdmissionStatus.APPROVED
    admission.save(update_fields=["status", "updated_at"])
    log_action(
        AuditAction.UPDATE,
        instance=admission,
        changes={"before": before, "after": model_to_dict_safe(admission)},
        user=actor,
        request=request,
    )
    return admission


@transaction.atomic
def reject_admission(
    *, admission: Admission, reason: str = "", actor=None, request=None
) -> Admission:
    """Reject a clinical admission advice (terminal, frees the patient)."""
    if admission.status not in {
        AdmissionStatus.REQUESTED,
        AdmissionStatus.APPROVED,
    }:
        raise ValueError(_("Only unapproved admissions can be rejected."))
    return _close_admission(
        admission=admission, reason=reason, actor=actor, request=request
    )


@transaction.atomic
def cancel_admission(
    *, admission: Admission, reason: str = "", actor=None, request=None
) -> Admission:
    """Cancel an admission advice that never became an inpatient.

    This is the escape hatch for a stray ``REQUESTED``/``APPROVED`` row that
    would otherwise block every future admission for the patient through the
    ``uniq_patient_active_admission`` constraint.
    """
    if admission.status not in {
        AdmissionStatus.REQUESTED,
        AdmissionStatus.APPROVED,
    }:
        raise ValueError(_("Only admissions without a bed can be cancelled."))
    return _close_admission(
        admission=admission, reason=reason, actor=actor, request=request
    )


def _close_admission(
    *, admission: Admission, reason: str, actor=None, request=None
) -> Admission:
    before = model_to_dict_safe(admission)
    now = timezone.now()
    admission.status = AdmissionStatus.CANCELLED
    admission.cancelled_at = now
    admission.cancel_reason = reason or _("Cancelled")
    # The admission never occupied a bed, but keep this defensive release so a
    # legacy row with a bed cannot leave the bed stuck as occupied.
    bed_id = admission.bed_id
    admission.bed = None
    admission.save(
        update_fields=[
            "status",
            "cancelled_at",
            "cancel_reason",
            "bed",
            "updated_at",
        ]
    )
    if bed_id:
        Bed.objects.filter(pk=bed_id).update(
            status=BedStatus.AVAILABLE, updated_at=now
        )
    log_action(
        AuditAction.UPDATE,
        instance=admission,
        changes={"before": before, "after": model_to_dict_safe(admission)},
        user=actor,
        request=request,
    )
    return admission


@transaction.atomic
def allocate_bed(
    *, admission: Admission, bed: Bed, actor=None, request=None
) -> Admission:
    """Allocate a bed, mint the IP number and admit the patient.

    Raises ``ValueError`` when the bed is unavailable; a row lock plus the
    ``uniq_bed_active_admission`` constraint guarantee no double-booking.
    """
    if admission.status not in {
        AdmissionStatus.REQUESTED,
        AdmissionStatus.APPROVED,
    }:
        raise ValueError(_("Only requested or approved admissions can be allocated a bed."))
    if admission.ip_number:
        raise ValueError(_("The admission already has a bed."))

    locked = Bed.objects.select_for_update().get(pk=bed.pk)
    if locked.status != BedStatus.AVAILABLE:
        raise ValueError(
            _("Bed %(bed)s is not available (status: %(status)s).")
            % {"bed": locked, "status": locked.get_status_display()}
        )
    locked.status = BedStatus.OCCUPIED
    locked.save(update_fields=["status", "updated_at"])
    log_action(
        AuditAction.UPDATE,
        instance=locked,
        changes={
            "before": {"status": BedStatus.AVAILABLE},
            "after": {"status": BedStatus.OCCUPIED},
        },
        user=actor,
        request=request,
    )

    admission.ip_number = generate_ip_number()
    admission.bed = locked
    admission.status = AdmissionStatus.ADMITTED
    admission.admitted_at = timezone.now()
    admission.save()
    log_action(
        AuditAction.UPDATE,
        instance=admission,
        changes=model_to_dict_safe(admission),
        user=actor,
        request=request,
    )
    return admission


@transaction.atomic
def transfer_bed(
    *,
    admission: Admission,
    to_bed: Bed,
    reason: str = "",
    actor=None,
    request=None,
) -> BedTransfer:
    """Move an admitted patient to another bed (within or across wards)."""
    from .models import BedStatus

    if not admission.is_active_admission or admission.bed_id is None:
        raise ValueError(_("Only admitted patients can be transferred."))
    if admission.bed_id == to_bed.pk:
        raise ValueError(_("The patient is already in that bed."))

    locked = Bed.objects.select_for_update().get(pk=to_bed.pk)
    if locked.status != BedStatus.AVAILABLE:
        raise ValueError(
            _("Bed %(bed)s is not available (status: %(status)s).")
            % {"bed": locked, "status": locked.get_status_display()}
        )

    from_bed = admission.bed
    old_ward = from_bed.ward.name if from_bed else ""
    new_ward = locked.ward.name

    locked.status = BedStatus.OCCUPIED
    locked.save(update_fields=["status", "updated_at"])
    if from_bed is not None:
        Bed.objects.filter(pk=from_bed.pk).update(
            status=BedStatus.AVAILABLE, updated_at=timezone.now()
        )

    transfer = BedTransfer.objects.create(
        admission=admission,
        from_bed=from_bed,
        to_bed=locked,
        from_ward=old_ward,
        to_ward=new_ward,
        reason=reason,
        transferred_by=actor if getattr(actor, "pk", None) else None,
    )
    admission.bed = locked
    admission.save(update_fields=["bed", "updated_at"])
    log_action(
        AuditAction.CREATE,
        instance=transfer,
        changes=model_to_dict_safe(transfer),
        user=actor,
        request=request,
    )
    return transfer


@transaction.atomic
def mark_discharge_request(
    *, admission: Admission, reason: str, actor=None, request=None
) -> Admission:
    """A doctor issues the discharge order for an admitted patient."""
    if (
        not admission.is_active_admission
        or admission.status != AdmissionStatus.ADMITTED
    ):
        raise ValueError(_("Only admitted patients can be ordered for discharge."))
    before = model_to_dict_safe(admission)
    admission.status = AdmissionStatus.DISCHARGE_REQUESTED
    admission.discharge_reason = reason
    admission.save(update_fields=["status", "discharge_reason", "updated_at"])
    log_action(
        AuditAction.UPDATE,
        instance=admission,
        changes={"before": before, "after": model_to_dict_safe(admission)},
        user=actor,
        request=request,
    )
    return admission


@transaction.atomic
def set_clearance(
    *,
    admission: Admission,
    department: str,
    cleared: bool,
    notes: str = "",
    actor=None,
    request=None,
) -> DischargeClearance:
    """Record a departmental no-dues clearance for a discharge."""
    clearance, created = DischargeClearance.objects.update_or_create(
        admission=admission,
        department=department,
        defaults={
            "is_cleared": cleared,
            "cleared_by": actor if cleared and getattr(actor, "pk", None) else None,
            "cleared_at": timezone.now() if cleared else None,
            "notes": notes,
        },
    )
    log_action(
        AuditAction.CREATE if created else AuditAction.UPDATE,
        instance=clearance,
        changes=model_to_dict_safe(clearance),
        user=actor,
        request=request,
    )
    return clearance


@transaction.atomic
def discharge(
    *,
    admission: Admission,
    summary_data: dict,
    actor=None,
    request=None,
) -> DischargeSummary:
    """Discharge a patient after all required clearances are obtained.

    Blocks (raises) whenever Lab, Pharmacy or Billing clearances are pending
    (RULES Phase 7 exit criterion).
    """
    from .models import BedStatus, DischargeType

    pending = admission.pending_clearance_departments
    if pending:
        raise ValueError(
            _("Discharge blocked — pending clearances: %(deps)s.")
            % {"deps": ", ".join(sorted(pending))}
        )
    if admission.status not in {
        AdmissionStatus.ADMITTED,
        AdmissionStatus.DISCHARGE_REQUESTED,
    }:
        raise ValueError(_("The admission is not in a dischargeable state."))

    now = timezone.now()
    summary = DischargeSummary.objects.create(
        admission=admission,
        discharged_at=now,
        discharge_type=summary_data.get("discharge_type", DischargeType.ROUTINE),
        diagnosis_summary=summary_data.get("diagnosis_summary", ""),
        treatment_given=summary_data.get("treatment_given", ""),
        follow_up=summary_data.get("follow_up", ""),
        discharge_advice=summary_data.get("discharge_advice", ""),
        generated_by=actor if getattr(actor, "pk", None) else None,
    )

    bed_id = admission.bed_id
    admission.status = AdmissionStatus.DISCHARGED
    admission.discharged_at = now
    admission.save()
    if bed_id:
        Bed.objects.filter(pk=bed_id).update(status=BedStatus.AVAILABLE, updated_at=now)

    log_action(
        AuditAction.CREATE,
        instance=summary,
        changes=model_to_dict_safe(summary),
        user=actor,
        request=request,
    )
    return summary


@transaction.atomic
def accrue_daily_charges(*, charge_date: date | None = None, admission=None):
    """Accrue one day of bed + nursing + doctor-visit charges (idempotent).

    ``charge_date`` defaults to today; every *admitted* admission without a
    charge row for that date gets one. Rates come from ``settings.IHMS``.
    """
    charge_date = charge_date or timezone.localdate()
    qs = Admission.objects.filter(
        status__in=[AdmissionStatus.ADMITTED, AdmissionStatus.DISCHARGE_REQUESTED],
        admitted_at__date__lte=charge_date,
    )
    if admission is not None:
        qs = qs.filter(pk=admission.pk)
    if not qs.exists():
        return 0

    existing = set(
        DailyCharge.objects.filter(charge_date=charge_date).values_list(
            "admission_id", flat=True
        )
    )
    nursing_rate = Decimal(settings.IHMS.get("IP_DAILY_NURSING_RATE", 300))
    doctor_rate = Decimal(settings.IHMS.get("IP_DAILY_DOCTOR_VISIT_RATE", 500))

    count = 0
    for adm in qs:
        if adm.bed_id is None or adm.pk in existing:
            continue
        DailyCharge.objects.create(
            admission=adm,
            charge_date=charge_date,
            bed_charge=adm.bed.daily_rate,
            nursing_charge=nursing_rate,
            doctor_visit_charge=doctor_rate,
        )
        count += 1
    return count


# ---------------------------------------------------------------------------
# Nursing documentation
# ---------------------------------------------------------------------------
@transaction.atomic
def record_nursing_note(
    *, admission: Admission, note: str, shift: str, actor=None, request=None
) -> NursingNote:
    from .models import NursingShift

    entry = NursingNote.objects.create(
        admission=admission,
        note=note,
        shift=shift or NursingShift.DAY,
        nurse=actor if getattr(actor, "pk", None) else None,
    )
    log_action(
        AuditAction.CREATE,
        instance=entry,
        changes=model_to_dict_safe(entry),
        user=actor,
        request=request,
    )
    return entry


@transaction.atomic
def record_mar(
    *,
    admission: Admission,
    drug,
    dose: str,
    route: str,
    scheduled_for,
    action: str = MarAction.GIVEN,
    prescription_item=None,
    notes: str = "",
    actor=None,
    request=None,
) -> MedicationAdministration:
    entry = MedicationAdministration.objects.create(
        admission=admission,
        prescription_item=prescription_item,
        drug=drug,
        dose=dose,
        route=route,
        scheduled_for=scheduled_for,
        action=action,
        notes=notes,
        given_by=actor if getattr(actor, "pk", None) else None,
    )
    log_action(
        AuditAction.CREATE,
        instance=entry,
        changes=model_to_dict_safe(entry),
        user=actor,
        request=request,
    )
    return entry


@transaction.atomic
def record_intake_output(
    *,
    admission: Admission,
    fluid_type: str,
    category: str,
    volume_ml: int,
    shift: str,
    actor=None,
    request=None,
) -> IntakeOutput:
    from .models import NursingShift

    entry = IntakeOutput.objects.create(
        admission=admission,
        fluid_type=fluid_type,
        category=category,
        volume_ml=volume_ml,
        shift=shift or NursingShift.DAY,
        recorded_by=actor if getattr(actor, "pk", None) else None,
    )
    log_action(
        AuditAction.CREATE,
        instance=entry,
        changes=model_to_dict_safe(entry),
        user=actor,
        request=request,
    )
    return entry
