from datetime import date

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import (
    Case,
    Count,
    IntegerField,
    ProtectedError,
    Q,
    RestrictedError,
    When,
)
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.functional import cached_property
from django.utils.translation import gettext_lazy as _
from django.views.generic import (
    CreateView,
    DeleteView,
    DetailView,
    FormView,
    ListView,
    TemplateView,
    UpdateView,
    View,
)
from django.views.generic.detail import SingleObjectMixin

from accounts.permissions import ManagerRequiredMixin
from organizations.mixins import OrganizationQuerysetMixin

from .forms import (
    CellForm,
    EmployeeForm,
    HolidayForm,
    LeaveRequestForm,
    ScheduleForm,
    ShiftRequirementsForm,
    ShiftTypeForm,
    SkillForm,
)
from .models import (
    EmployeeProfile,
    Holiday,
    LeaveRequest,
    Schedule,
    ShiftAssignment,
    ShiftRequirement,
    ShiftType,
    Skill,
    Weekday,
)
from .services import (
    check_schedule,
    generate_schedule,
    leave_conflicts,
    publish_schedule,
    unpublish_schedule,
)
from .solver import SEVERITY_ERROR, SolverError, is_holiday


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


# ---- Schedules ----


class ScheduleListView(ManagerQuerysetMixin, ListView):
    model = Schedule
    template_name = "scheduling/schedule_list.html"

    def get_queryset(self):
        return super().get_queryset().annotate(
            assignment_count=Count("assignments", distinct=True),
            unfilled_count=Count("unfilled_slots", distinct=True),
        )


class ScheduleCreateView(CrudFormMixin, CreateView):
    model = Schedule
    form_class = ScheduleForm
    title = _("New schedule")
    list_url_name = "scheduling:schedule_list"
    success_message = _("Schedule created. Use Generate to build it.")

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("scheduling:schedule_detail", args=[self.object.pk])


class ScheduleDetailView(ManagerQuerysetMixin, DetailView):
    model = Schedule
    template_name = "scheduling/schedule_detail.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        schedule = self.object
        organization = self.request.organization
        dates = schedule.dates()

        extra_holidays = set(
            Holiday.objects.for_organization(organization)
            .filter(date__gte=schedule.start_date, date__lte=schedule.end_date)
            .values_list("date", flat=True)
        )
        columns = [
            {"date": day, "holiday": is_holiday(day, extra_holidays)} for day in dates
        ]

        assignments = list(schedule.assignments.select_related("shift_type"))
        by_cell = {(a.employee_id, a.date): a for a in assignments}
        assigned_ids = {a.employee_id for a in assignments}

        # Active employees, plus anyone who still has an assignment here.
        employees = (
            EmployeeProfile.objects.for_organization(organization)
            .filter(Q(is_active=True) | Q(pk__in=assigned_ids))
            .select_related("user")
        )
        rows = []
        for employee in employees:
            cells = [
                {
                    "assignment": by_cell.get((employee.id, column["date"])),
                    "holiday": column["holiday"],
                    "date": column["date"],
                }
                for column in columns
            ]
            rows.append(
                {
                    "employee": employee,
                    "cells": cells,
                    "hours": sum(c["assignment"].hours for c in cells if c["assignment"]),
                    "inactive": not employee.is_active,
                }
            )

        violations = check_schedule(schedule)
        context.update(
            columns=columns,
            rows=rows,
            has_assignments=bool(assignments),
            unfilled_slots=schedule.unfilled_slots.select_related("shift_type", "skill"),
            violations=violations,
            error_count=sum(1 for v in violations if v.severity == SEVERITY_ERROR),
            is_draft=schedule.status == Schedule.Status.DRAFT,
        )
        return context


class ScheduleGenerateView(ManagerQuerysetMixin, SingleObjectMixin, View):
    model = Schedule
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        schedule = self.get_object()
        keep_manual = request.POST.get("mode") != "scratch"
        try:
            solution = generate_schedule(schedule, keep_manual=keep_manual)
        except ValidationError as error:
            messages.error(request, "; ".join(error.messages))
        except SolverError as error:
            messages.error(request, str(error))
        else:
            count = len(solution.assignments)
            missing = sum(s.missing_count for s in solution.shortages)
            if solution.is_complete:
                messages.success(
                    request,
                    _("Schedule generated: %(count)d assignments.") % {"count": count},
                )
            else:
                messages.warning(
                    request,
                    _("Schedule generated: %(count)d assignments, %(missing)d positions could not be filled.")
                    % {"count": count, "missing": missing},
                )
        return redirect("scheduling:schedule_detail", pk=schedule.pk)


class ScheduleDeleteView(CrudDeleteMixin, DeleteView):
    model = Schedule
    title = _("Delete schedule")
    list_url_name = "scheduling:schedule_list"
    success_message = _("Schedule deleted.")

    def get_queryset(self):
        # Published schedules are history and cannot be deleted.
        return super().get_queryset().filter(status=Schedule.Status.DRAFT)


class ScheduleCellView(ManagerRequiredMixin, FormView):
    """Edit the shift of one employee on one day of a draft schedule."""

    template_name = "scheduling/cell_form.html"
    form_class = CellForm

    @cached_property
    def schedule(self):
        return get_object_or_404(
            Schedule.objects.for_organization(self.request.organization),
            pk=self.kwargs["pk"],
        )

    @cached_property
    def employee(self):
        return get_object_or_404(
            EmployeeProfile.objects.for_organization(self.request.organization)
            .select_related("user"),
            pk=self.kwargs["employee_pk"],
        )

    @cached_property
    def day(self):
        try:
            day = date.fromisoformat(self.kwargs["day"])
        except ValueError:
            raise Http404("Invalid date.")
        if not (self.schedule.start_date <= day <= self.schedule.end_date):
            raise Http404("The date is outside the schedule.")
        return day

    @cached_property
    def assignment(self):
        return (
            ShiftAssignment.objects.for_organization(self.request.organization)
            .filter(schedule=self.schedule, employee=self.employee, date=self.day)
            .select_related("shift_type")
            .first()
        )

    def _guard(self):
        # Touch every object first so that bad input is a 404.
        self.schedule, self.employee, self.day
        if self.schedule.status != Schedule.Status.DRAFT:
            messages.error(
                self.request,
                _("Published schedules cannot be edited. Revert it to a draft first."),
            )
            return redirect("scheduling:schedule_detail", pk=self.schedule.pk)
        return None

    def get(self, request, *args, **kwargs):
        return self._guard() or super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        return self._guard() or super().post(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["shift_types"] = ShiftType.objects.for_organization(self.request.organization)
        kwargs["current"] = self.assignment
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(schedule=self.schedule, employee=self.employee, day=self.day)
        return context

    def form_valid(self, form):
        shift_type = form.get_shift_type()
        if shift_type is None:
            if self.assignment is not None:
                self.assignment.delete()
                messages.success(self.request, _("Shift removed."))
            else:
                messages.info(self.request, _("Nothing to change."))
        else:
            ShiftAssignment.objects.update_or_create(
                schedule=self.schedule,
                employee=self.employee,
                date=self.day,
                defaults={
                    "organization": self.request.organization,
                    "shift_type": shift_type,
                    "is_manual": True,
                },
            )
            messages.success(self.request, _("Shift saved."))
        return redirect("scheduling:schedule_detail", pk=self.schedule.pk)


class SchedulePublishView(ManagerQuerysetMixin, SingleObjectMixin, View):
    """Publish a draft schedule, or revert a published one to a draft."""

    model = Schedule
    http_method_names = ["post"]
    action = "publish"

    def post(self, request, *args, **kwargs):
        schedule = self.get_object()
        try:
            if self.action == "publish":
                publish_schedule(schedule, force=request.POST.get("force") == "1")
                messages.success(request, _("Schedule published."))
            else:
                unpublish_schedule(schedule)
                messages.success(request, _("Schedule reverted to a draft."))
        except ValidationError as error:
            messages.error(request, "; ".join(error.messages))
        return redirect("scheduling:schedule_detail", pk=schedule.pk)    

# ---- Leave requests ----


def warn_about_conflicts(request, leave):
    """Warn when an approved leave overlaps shifts that are already assigned."""
    count = leave_conflicts(leave).count()
    if count:
        messages.warning(
            request,
            _(
                "%(employee)s already has %(count)d assigned shift(s) during this "
                "leave. Edit or regenerate the affected schedules."
            )
            % {"employee": leave.employee.user.get_full_name(), "count": count},
        )


class LeaveListView(ManagerQuerysetMixin, ListView):
    model = LeaveRequest
    template_name = "scheduling/leave_list.html"

    @cached_property
    def status(self):
        value = self.request.GET.get("status", "")
        return value if value in LeaveRequest.Status.values else ""

    def get_queryset(self):
        queryset = super().get_queryset().select_related("employee__user", "reviewed_by")
        if self.status:
            queryset = queryset.filter(status=self.status)
        return queryset.annotate(
            pending_first=Case(
                When(status=LeaveRequest.Status.PENDING, then=0),
                default=1,
                output_field=IntegerField(),
            )
        ).order_by("pending_first", "-start_date")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["status"] = self.status
        context["statuses"] = LeaveRequest.Status.choices
        context["pending_count"] = (
            LeaveRequest.objects.for_organization(self.request.organization)
            .filter(status=LeaveRequest.Status.PENDING)
            .count()
        )
        return context


class LeaveCreateView(CrudFormMixin, CreateView):
    model = LeaveRequest
    form_class = LeaveRequestForm
    title = _("New leave")
    list_url_name = "scheduling:leave_list"

    def form_valid(self, form):
        leave = form.save()
        if form.cleaned_data["approve_now"]:
            leave.approve(self.request.user)
            messages.success(self.request, _("Leave recorded and approved."))
            warn_about_conflicts(self.request, leave)
        else:
            messages.success(self.request, _("Leave request recorded as pending."))
        return redirect(self.get_success_url())


class LeaveActionView(ManagerQuerysetMixin, SingleObjectMixin, View):
    """Approve, reject or cancel a leave request (POST only)."""

    model = LeaveRequest
    http_method_names = ["post"]
    action = "approve"

    def post(self, request, *args, **kwargs):
        leave = self.get_object()
        try:
            if self.action == "approve":
                leave.approve(request.user)
                messages.success(request, _("Leave request approved."))
                warn_about_conflicts(request, leave)
            elif self.action == "reject":
                leave.reject(request.user)
                messages.success(request, _("Leave request rejected."))
            else:
                leave.cancel(request.user)
                messages.success(request, _("Leave request cancelled."))
        except ValidationError as error:
            messages.error(request, "; ".join(error.messages))
        return redirect("scheduling:leave_list")


# ---- Holidays ----


class HolidayListView(ManagerQuerysetMixin, ListView):
    model = Holiday
    template_name = "scheduling/holiday_list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        holidays = list(context["object_list"])
        context["upcoming"] = [h for h in holidays if h.date >= today]
        context["past"] = [h for h in reversed(holidays) if h.date < today]
        return context


class HolidayCreateView(CrudFormMixin, CreateView):
    model = Holiday
    form_class = HolidayForm
    title = _("New holiday")
    list_url_name = "scheduling:holiday_list"
    success_message = _("Holiday saved.")


class HolidayUpdateView(CrudFormMixin, UpdateView):
    model = Holiday
    form_class = HolidayForm
    title = _("Edit holiday")
    list_url_name = "scheduling:holiday_list"
    success_message = _("Holiday updated.")


class HolidayDeleteView(CrudDeleteMixin, DeleteView):
    model = Holiday
    title = _("Delete holiday")
    list_url_name = "scheduling:holiday_list"
    success_message = _("Holiday deleted.")    