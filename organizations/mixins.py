from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied


class OrganizationRequiredMixin(LoginRequiredMixin):
    """The user must be logged in and belong to an active organization."""

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            organization = request.organization
            if organization is None or not organization.is_active:
                raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)


class OrganizationQuerysetMixin(OrganizationRequiredMixin):
    """For ListView, UpdateView, DeleteView, ...: limit the queryset to the
    user's organization. The model must inherit from TenantModel.

    Objects of other organizations are simply not found (404).
    """

    def get_queryset(self):
        return super().get_queryset().for_organization(self.request.organization)