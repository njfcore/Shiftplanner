from django.contrib import messages
from django.db.models import ProtectedError, RestrictedError
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.functional import cached_property
from django.utils.translation import gettext_lazy as _
from django.views.generic import (
    CreateView,
    DeleteView,
    FormView,
    ListView,
    TemplateView,
    UpdateView,
)

from accounts.permissions import ManagerRequiredMixin
from organizations.mixins import OrganizationQuerysetMixin

from .forms import EmployeeForm, ShiftRequirementsForm, ShiftTypeForm, SkillForm
from .models import EmployeeProfile, ShiftRequirement, ShiftType, Skill, Weekday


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


# ---- Employees ----


class EmployeeListView(ManagerQuerysetMixin, ListView):
    model = EmployeeProfile
    template_name = "scheduling/employee_list.html"

    def get_queryset(self):
        return super().get_queryset().select_related("user").prefetch_related("skills")


class EmployeeFormMixin(CrudFormMixin):
    model = EmployeeProfile
    form_class = EmployeeForm
    list_url_name = "scheduling:employee_list"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["acting_user"] = self.request.user
        return kwargs


class EmployeeCreateView(EmployeeFormMixin, CreateView):
    title = _("New employee")
    success_message = _("Employee created.")


class EmployeeUpdateView(EmployeeFormMixin, UpdateView):
    title = _("Edit employee")
    success_message = _("Employee updated.")


# ---- Staffing requirements ----


class RequirementsOverviewView(ManagerRequiredMixin, TemplateView):
    template_name = "scheduling/requirements_overview.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        organization = self.request.organization
        grid = {
            (requirement.shift_type_id, requirement.weekday): requirement
            for requirement in ShiftRequirement.objects.for_organization(
                organization
            ).prefetch_related("skill_requirements__skill")
        }
        context["weekdays"] = [label for _weekday, label in Weekday.choices]
        context["rows"] = [
            {
                "shift": shift,
                "cells": [grid.get((shift.id, weekday)) for weekday, _label in Weekday.choices],
            }
            for shift in ShiftType.objects.for_organization(organization)
        ]
        return context


class RequirementsEditView(ManagerRequiredMixin, FormView):
    template_name = "scheduling/requirements_form.html"
    form_class = ShiftRequirementsForm

    @cached_property
    def shift_type(self):
        return get_object_or_404(
            ShiftType.objects.for_organization(self.request.organization),
            pk=self.kwargs["pk"],
        )

    @cached_property
    def skills(self):
        return list(Skill.objects.for_organization(self.request.organization))

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs.update(shift_type=self.shift_type, skills=self.skills)
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["shift_type"] = self.shift_type
        context["skills"] = self.skills
        return context

    def form_valid(self, form):
        form.save()
        messages.success(self.request, _("Staffing requirements saved."))
        return redirect("scheduling:requirement_overview")
        