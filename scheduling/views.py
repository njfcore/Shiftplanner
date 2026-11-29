from django.contrib import messages
from django.db.models import ProtectedError, RestrictedError
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from accounts.permissions import ManagerRequiredMixin
from organizations.mixins import OrganizationQuerysetMixin

from .forms import ShiftTypeForm, SkillForm
from .models import ShiftType, Skill


class ManagerQuerysetMixin(ManagerRequiredMixin, OrganizationQuerysetMixin):
    """Managers only, and only the objects of their own organization."""


class CrudMixin(ManagerQuerysetMixin):
    title = ""
    list_url_name = ""
    success_message = ""

    def get_success_url(self):
        return reverse(self.list_url_name)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["title"] = self.title
        context["list_url"] = reverse(self.list_url_name)
        return context


class CrudFormMixin(CrudMixin):
    template_name = "crud/form.html"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["organization"] = self.request.organization
        return kwargs

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, self.success_message)
        return response


class CrudDeleteMixin(CrudMixin):
    template_name = "crud/confirm_delete.html"
    protected_message = _("This item is used elsewhere and cannot be deleted.")

    def form_valid(self, form):
        try:
            response = super().form_valid(form)
        except (ProtectedError, RestrictedError):
            messages.error(self.request, self.protected_message)
            return redirect(self.get_success_url())
        messages.success(self.request, self.success_message)
        return response


# ---- Skills ----


class SkillListView(ManagerQuerysetMixin, ListView):
    model = Skill


class SkillCreateView(CrudFormMixin, CreateView):
    model = Skill
    form_class = SkillForm
    title = _("New skill")
    list_url_name = "scheduling:skill_list"
    success_message = _("Skill created.")


class SkillUpdateView(CrudFormMixin, UpdateView):
    model = Skill
    form_class = SkillForm
    title = _("Edit skill")
    list_url_name = "scheduling:skill_list"
    success_message = _("Skill updated.")


class SkillDeleteView(CrudDeleteMixin, DeleteView):
    model = Skill
    title = _("Delete skill")
    list_url_name = "scheduling:skill_list"
    success_message = _("Skill deleted.")


# ---- Shift types ----


class ShiftTypeListView(ManagerQuerysetMixin, ListView):
    model = ShiftType


class ShiftTypeCreateView(CrudFormMixin, CreateView):
    model = ShiftType
    form_class = ShiftTypeForm
    title = _("New shift type")
    list_url_name = "scheduling:shift_type_list"
    success_message = _("Shift type created.")


class ShiftTypeUpdateView(CrudFormMixin, UpdateView):
    model = ShiftType
    form_class = ShiftTypeForm
    title = _("Edit shift type")
    list_url_name = "scheduling:shift_type_list"
    success_message = _("Shift type updated.")


class ShiftTypeDeleteView(CrudDeleteMixin, DeleteView):
    model = ShiftType
    title = _("Delete shift type")
    list_url_name = "scheduling:shift_type_list"
    success_message = _("Shift type deleted.")
    protected_message = _("This shift type is used in schedules and cannot be deleted.")