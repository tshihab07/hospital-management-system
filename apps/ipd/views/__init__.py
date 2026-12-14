"""View package for the IPD module — re-exports every view class."""

from __future__ import annotations

from core.mixins import IHMSLoginRequiredMixin, IHMSPermissionRequiredMixin

from .admissions import (AdmissionApproveView, AdmissionCancelView,
                         AdmissionCreateView, AdmissionDetailView,
                         AdmissionListView, AdmissionRejectView,
                         BedAllocateView, BedTransferView)
from .care import (BedCatalogueSyncView, BedMapView, IntakeOutputCreateView,
                   MarCreateView, NursingNoteCreateView)
from .discharge import (ClearanceView, DischargeListView, DischargeRequestView,
                        DischargeSummaryPdfView, DischargeSummaryView,
                        DischargeView)

__all__ = [
    "IHMSLoginRequiredMixin",
    "IHMSPermissionRequiredMixin",
    "AdmissionListView",
    "AdmissionCreateView",
    "AdmissionDetailView",
    "AdmissionApproveView",
    "AdmissionRejectView",
    "AdmissionCancelView",
    "BedAllocateView",
    "BedTransferView",
    "BedMapView",
    "BedCatalogueSyncView",
    "NursingNoteCreateView",
    "MarCreateView",
    "IntakeOutputCreateView",
    "ClearanceView",
    "DischargeListView",
    "DischargeRequestView",
    "DischargeView",
    "DischargeSummaryView",
    "DischargeSummaryPdfView",
]
