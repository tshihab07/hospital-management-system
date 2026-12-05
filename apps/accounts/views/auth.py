"""Authentication views for IHMS."""

from __future__ import annotations

from django.contrib.auth.views import LoginView, LogoutView
from django.urls import reverse

from ..forms import LoginForm


def post_login_url(user) -> str:
    """Return the appropriate landing URL for an authenticated user."""
    if (
        getattr(user, "is_staff", False)
        or getattr(user, "is_superuser", False)
        or (hasattr(user, "roles") and user.roles.exists())
    ):
        return reverse("panel:home")
    if getattr(user, "patient_profile", None) is not None:
        return reverse("portal:dashboard")
    return reverse("accounts:profile")


class IHMSLoginView(LoginView):
    """Styled login view supporting 'remember me' session control."""

    template_name = "registration/login.html"
    form_class = LoginForm
    redirect_authenticated_user = True

    def get_default_redirect_url(self):
        if self.next_page:
            return super().get_default_redirect_url()
        return post_login_url(self.request.user)

    def form_valid(self, form):
        response = super().form_valid(form)
        if not form.cleaned_data.get("remember_me"):
            self.request.session.set_expiry(0)
        return response


class IHMSLogoutView(LogoutView):
    """POST-only logout (Django 5 requirement)."""

    next_page = "accounts:login"
