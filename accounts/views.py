from django.contrib.auth import login
from django.contrib.auth import views as auth_views
from django.contrib.messages.views import SuccessMessageMixin
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _
from django.views.generic import FormView, TemplateView

from organizations.mixins import OrganizationRequiredMixin
from scheduling import selectors

from .forms import SignupForm


# class SignupView(FormView):
#     template_name = "accounts/signup.html"
#     form_class = SignupForm
#     success_url = reverse_lazy("dashboard")

#     def dispatch(self, request, *args, **kwargs):
#         if request.user.is_authenticated:
#             return redirect("dashboard")
#         return super().dispatch(request, *args, **kwargs)

#     def form_valid(self, form):
#         user = form.save()
#         login(self.request, user)
#         return super().form_valid(form)


class DashboardView(OrganizationRequiredMixin, TemplateView):
    template_name = "accounts/dashboard.html"

    def dispatch(self, request, *args, **kwargs):
        # System admins (no organization) belong in the admin panel.
        if (
            request.user.is_authenticated
            and request.user.organization is None
            and request.user.is_staff
        ):
            return redirect("admin:index")
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        profile = self.request.user.employee
        if profile is not None and profile.is_active:
            context.update(selectors.dashboard_data(profile))
        return context


class PasswordChangeView(SuccessMessageMixin, auth_views.PasswordChangeView):
    """Any logged-in user can change their own password."""

    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("dashboard")
    success_message = _("Your password was changed.")    