"""Doctor master + availability management (RULES Phase 4)."""

from __future__ import annotations

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Avg, Count
from django.shortcuts import get_object_or_404, redirect
from django.utils.translation import gettext_lazy as _
from django.views.generic import CreateView, ListView, UpdateView, View
from django.views.generic.base import TemplateResponseMixin

from core.mixins import IHMSLoginRequiredMixin, IHMSPermissionRequiredMixin

from .. import selectors
from ..forms import (WEEKDAYS, AvailabilityBulkForm, AvailabilitySlotForm,
                     DoctorForm)
from ..models import AvailabilitySlot, Doctor


class DoctorListView(IHMSLoginRequiredMixin, IHMSPermissionRequiredMixin, ListView):
    template_name = "opd/doctor_list.html"
    context_object_name = "doctors"
    paginate_by = 20
    permission_required = "opd.view_doctor"

    def get_queryset(self):
        self.search = self.request.GET.get("q", "")
        return selectors.doctor_list(search=self.search)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["page_title"] = _("Doctors")
        context["search"] = self.search
        context["stats"] = Doctor.objects.filter(is_active=True).aggregate(
            total=Count("id"),
            departments=Count("department", distinct=True),
            avg_fee=Avg("consultation_fee"),
        )
        return context


class DoctorCreateView(IHMSLoginRequiredMixin, IHMSPermissionRequiredMixin, CreateView):
    model = Doctor
    form_class = DoctorForm
    template_name = "opd/doctor_form.html"
    permission_required = "opd.add_doctor"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["page_title"] = _("Add Doctor")
        context["is_create"] = True
        return context

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, _("Doctor added."))
        return response

    def get_success_url(self):
        return reverse_doctor_availability(self.object.pk)


class DoctorUpdateView(IHMSLoginRequiredMixin, IHMSPermissionRequiredMixin, UpdateView):
    model = Doctor
    form_class = DoctorForm
    template_name = "opd/doctor_form.html"
    permission_required = "opd.change_doctor"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["page_title"] = _("Edit Doctor")
        context["is_create"] = False
        return context

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, _("Doctor updated."))
        return response

    def get_success_url(self):
        return reverse_doctor_availability(self.object.pk)


class DoctorAvailabilityView(
    IHMSLoginRequiredMixin, IHMSPermissionRequiredMixin, TemplateResponseMixin, View
):
    """List a doctor's weekly blocks and add new ones."""

    template_name = "opd/doctor_availability.html"
    permission_required = "opd.change_doctor"

    def get_doctor(self):
        return get_object_or_404(Doctor, pk=self.kwargs["pk"])

    def get_context(self, doctor, form=None, edit_slot=None):
        return {
            "page_title": _("Availability · %(doctor)s") % {"doctor": doctor.name_en},
            "doctor": doctor,
            "slots": selectors.doctor_slots(doctor),
            "form": form or AvailabilitySlotForm(doctor=doctor),
            "bulk_form": AvailabilityBulkForm(),
            "edit_slot": edit_slot,
            "weekdays": WEEKDAYS,
        }

    def get(self, request, *args, **kwargs):
        doctor = self.get_doctor()
        edit_slot = None
        edit_id = request.GET.get("edit")
        if edit_id:
            edit_slot = get_object_or_404(AvailabilitySlot, pk=edit_id, doctor=doctor)
        form = (
            AvailabilitySlotForm(instance=edit_slot, doctor=doctor)
            if edit_slot is not None
            else None
        )
        return self.render_to_response(self.get_context(doctor, form, edit_slot))

    def post(self, request, *args, **kwargs):
        doctor = self.get_doctor()
        slot_id = request.POST.get("slot_id")
        instance = None
        if slot_id:
            instance = get_object_or_404(
                AvailabilitySlot, pk=slot_id, doctor=doctor
            )
        form = AvailabilitySlotForm(request.POST, instance=instance, doctor=doctor)
        if form.is_valid():
            try:
                with transaction.atomic():
                    form.save()
            except IntegrityError:
                form.add_error(
                    None,
                    _("A block starting at this time already exists for this day."),
                )
            else:
                messages.success(
                    request,
                    _("Availability block updated.")
                    if instance is not None
                    else _("Availability block added."),
                )
                return redirect("opd:doctor_availability", pk=doctor.pk)
        return self.render_to_response(
            self.get_context(doctor, form, edit_slot=instance)
        )


class AvailabilityToggleView(IHMSLoginRequiredMixin, IHMSPermissionRequiredMixin, View):
    permission_required = "opd.change_doctor"

    def post(self, request, *args, **kwargs):
        slot = get_object_or_404(AvailabilitySlot, pk=kwargs["pk"])
        slot.is_active = not slot.is_active
        slot.save(update_fields=["is_active", "updated_at"])
        messages.success(request, _("Availability block updated."))
        return redirect("opd:doctor_availability", pk=slot.doctor_id)


class AvailabilityDeleteView(
    IHMSLoginRequiredMixin, IHMSPermissionRequiredMixin, View
):
    permission_required = "opd.change_doctor"

    def post(self, request, *args, **kwargs):
        slot = get_object_or_404(AvailabilitySlot, pk=kwargs["pk"])
        doctor_id = slot.doctor_id
        slot.delete()
        messages.success(request, _("Availability block deleted."))
        return redirect("opd:doctor_availability", pk=doctor_id)


class AvailabilityBulkCreateView(
    IHMSLoginRequiredMixin, IHMSPermissionRequiredMixin, View
):
    permission_required = "opd.change_doctor"

    def post(self, request, *args, **kwargs):
        doctor = get_object_or_404(Doctor, pk=kwargs["pk"])
        form = AvailabilityBulkForm(request.POST)
        if not form.is_valid():
            messages.error(request, _("Please review the bulk time block."))
            return redirect("opd:doctor_availability", pk=doctor.pk)

        data = form.cleaned_data
        created = skipped = 0
        for weekday in data["weekdays"]:
            slot = AvailabilitySlot(
                doctor=doctor,
                weekday=int(weekday),
                start_time=data["start_time"],
                end_time=data["end_time"],
                max_patients=data["max_patients"],
                is_active=data["is_active"],
            )
            try:
                with transaction.atomic():
                    slot.full_clean()
                    slot.save()
            except (ValidationError, IntegrityError):
                skipped += 1
            else:
                created += 1

        if created:
            messages.success(
                request,
                _("%(n)s availability block(s) added.") % {"n": created},
            )
        if skipped:
            messages.warning(
                request,
                _("%(n)s day(s) skipped because an overlapping block exists.")
                % {"n": skipped},
            )
        return redirect("opd:doctor_availability", pk=doctor.pk)


def reverse_doctor_availability(pk: int) -> str:
    from django.urls import reverse

    return reverse("opd:doctor_availability", kwargs={"pk": pk})
