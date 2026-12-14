"""Patient profile, edit, soft-delete and restore views."""

from __future__ import annotations

from django.contrib import messages
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from django.views import View
from django.views.generic import DetailView, UpdateView

from core.audit import AuditLog
from core.mixins import IHMSLoginRequiredMixin, IHMSPermissionRequiredMixin

from .. import selectors, services
from ..forms import PatientForm
from ..models import Patient


class PatientDetailView(
    IHMSLoginRequiredMixin, IHMSPermissionRequiredMixin, DetailView
):
    model = Patient
    template_name = "patients/patient_detail.html"
    context_object_name = "patient"
    permission_required = "patients.view_patient"

    def get_queryset(self):
        return Patient.all_objects.select_related("registered_by")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        patient = self.object
        context["page_title"] = patient.display_name
        documents = selectors.patient_documents(patient)
        context["documents"] = documents
        timeline_qs = AuditLog.objects.filter(
            model_name__icontains="patient",
            object_id=str(patient.pk),
        ).select_related("user")
        context["timeline"] = timeline_qs[:25]
        context["stats"] = {
            "documents": documents.count(),
            "timeline_events": timeline_qs.count(),
            "age": patient.age,
            "portal_linked": bool(patient.portal_user_id),
        }
        # Portal block: account state, recent messages, and the compose form.
        from apps.portal import selectors as portal_selectors
        from apps.portal.forms import StaffPortalMessageForm

        context["portal_user"] = patient.portal_user
        context["portal_messages"] = portal_selectors.patient_messages(patient)[:8]
        context["portal_message_form"] = StaffPortalMessageForm()
        # One-time credential slip: set by the provision view, consumed here so
        # the temporary password is never stored or re-displayed later.
        credential = self.request.session.pop("portal_credential", None)
        if credential and credential.get("patient") == patient.pk:
            context["portal_credential"] = credential
        return context


class PatientUpdateView(
    IHMSLoginRequiredMixin, IHMSPermissionRequiredMixin, UpdateView
):
    model = Patient
    form_class = PatientForm
    template_name = "patients/patient_form.html"
    permission_required = "patients.change_patient"

    def get_queryset(self):
        return Patient.objects.all()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["page_title"] = _("Edit %(name)s") % {"name": self.object.display_name}
        context["is_create"] = False
        context.setdefault("duplicates", [])
        return context

    def form_valid(self, form):
        self.object = services.update_patient(
            instance=form.instance,
            data=form.cleaned_data,
            actor=self.request.user,
            request=self.request,
        )
        messages.success(self.request, _("Patient record updated."))
        return redirect("patients:detail", pk=self.object.pk)


class PatientDeleteView(IHMSLoginRequiredMixin, IHMSPermissionRequiredMixin, View):
    """Soft-delete a patient (POST only)."""

    permission_required = "patients.delete_patient"

    def post(self, request, pk, *args, **kwargs):
        patient = Patient.objects.filter(pk=pk).first()
        if patient is None:
            messages.error(request, _("Patient not found."))
            return redirect("patients:list")
        services.soft_delete_patient(
            instance=patient, actor=request.user, request=request
        )
        messages.success(request, _("Patient archived."))
        return redirect("patients:list")


class PatientRestoreView(IHMSLoginRequiredMixin, IHMSPermissionRequiredMixin, View):
    """Restore a soft-deleted patient (POST only)."""

    permission_required = "patients.change_patient"

    def post(self, request, pk, *args, **kwargs):
        patient = Patient.all_objects.filter(pk=pk, is_deleted=True).first()
        if patient is None:
            messages.error(request, _("Archived patient not found."))
            return redirect("patients:list")
        services.restore_patient(instance=patient, actor=request.user, request=request)
        messages.success(request, _("Patient restored."))
        return redirect(reverse("patients:detail", kwargs={"pk": patient.pk}))


class PatientPortalProvisionView(
    IHMSLoginRequiredMixin, IHMSPermissionRequiredMixin, View
):
    """Create or reset a patient's portal login (POST only).

    The temporary password is shown once in the flash message so reception can
    hand it to the patient; it is never persisted in clear text.
    """

    permission_required = "patients.change_patient"

    def post(self, request, pk, *args, **kwargs):
        from apps.portal import services as portal_services

        patient = Patient.objects.filter(pk=pk).first()
        if patient is None:
            messages.error(request, _("Patient not found."))
            return redirect("patients:list")
        reset = request.POST.get("mode") == "reset"
        try:
            user, password = portal_services.provision_portal_account(
                patient=patient,
                actor=request.user,
                request=request,
                reset=reset,
            )
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            request.session["portal_credential"] = {
                "patient": patient.pk,
                "username": user.username,
                "password": password,
                "name": patient.display_name,
                "uhid": patient.uhid,
                "action": str(_("reset") if reset else _("created")),
            }
            messages.warning(
                request,
                _(
                    "Portal account %(action)s — the credential slip is shown "
                    "once on this page. Hand it to the patient now."
                )
                % {"action": _("reset") if reset else _("created")},
            )
        return redirect(reverse("patients:detail", kwargs={"pk": patient.pk}))


class PatientPortalMessageView(
    IHMSLoginRequiredMixin, IHMSPermissionRequiredMixin, View
):
    """Send an in-app portal message to a patient (POST only)."""

    permission_required = "patients.change_patient"

    def post(self, request, pk, *args, **kwargs):
        from apps.portal import services as portal_services
        from apps.portal.forms import StaffPortalMessageForm

        patient = Patient.objects.filter(pk=pk).first()
        if patient is None:
            messages.error(request, _("Patient not found."))
            return redirect("patients:list")
        form = StaffPortalMessageForm(request.POST)
        if not form.is_valid():
            messages.error(request, _("Please complete the message."))
            return redirect(reverse("patients:detail", kwargs={"pk": patient.pk}))
        portal_services.send_portal_message(
            patient=patient,
            kind=form.cleaned_data["kind"],
            subject=form.cleaned_data["subject"],
            body=form.cleaned_data["body"],
            actor=request.user,
            request=request,
            deliver=form.cleaned_data["deliver"],
        )
        messages.success(request, _("Portal message sent."))
        return redirect(reverse("patients:detail", kwargs={"pk": patient.pk}))
