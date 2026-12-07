from django.core.exceptions import PermissionDenied

from organizations.mixins import OrganizationRequiredMixin

from .models import User


class RoleRequiredMixin(OrganizationRequiredMixin):
    """Set allowed_roles in the view, e.g. (User.Role.OWNER,)."""

    allowed_roles = ()

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and self.allowed_roles:
            if request.user.role not in self.allowed_roles:
                raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)


class ManagerRequiredMixin(RoleRequiredMixin):
    """Owners and branch managers only."""

    allowed_roles = User.MANAGER_ROLES


class EmployeeRequiredMixin(OrganizationRequiredMixin):
    """Users with an active employee profile only."""

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            profile = request.user.employee
            if profile is None or not profile.is_active:
                raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)    