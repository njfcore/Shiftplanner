from collections import defaultdict
from datetime import date

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.functional import cached_property
from django.utils.translation import gettext_lazy as _
from django.views.generic import (
    CreateView,
    DeleteView,
    ListView,
    TemplateView,
    UpdateView,
    View,
)
from django.views.generic.detail import SingleObjectMixin

from accounts.permissions import EmployeeRequiredMixin
from organizations.mixins import OrganizationQuerysetMixin

from . import selectors
from .forms import AvailabilityForm, MyLeaveForm
from .models import Availability, LeaveRequest, Weekday

MODES = ("week", "month")


class MyCalendarView(EmployeeRequiredMixin, TemplateView):
    template_name = "scheduling/my_calendar.html"

    @cached_property
    def mode(self):
        mode = self.request.GET.get("mode", "week")
        return mode if mode in MODES else "week"

    @cached_property
    def anchor(self):
        today = timezone.localdate()
        try:
            value = date.fromisoformat(self.request.GET.get("date", ""))
        except ValueError:
            return today
        return value if 2000 <= value.year <= 2100 else today

    def _url(self, day, mode=None):
        return f"?mode={mode or self.mode}&date={day.isoformat()}"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        profile = self.request.user.employee
        today = timezone.localdate()
        if self.mode == "week":
            calendar = selectors.week_calendar(profile, self.anchor, today)
        else:
            calendar = selectors.month_calendar(profile, self.anchor, today)
        context.update(calendar)
        context.update(
            mode=self.mode,
            anchor=self.anchor,
            today=today,
            previous_url=self._url(calendar["previous_date"]),
            next_url=self._url(calendar["next_date"]),
            today_url=self._url(today),
            week_url=self._url(self.anchor, "week"),
            month_url=self._url(self.anchor, "month"),
        )
        return context


# ---- Building blocks for pages about the employee's own objects ----


class OwnQuerysetMixin(EmployeeRequiredMixin, OrganizationQuerysetMixin):
    """Employee-only views limited to the employee's own objects (404 otherwise)."""

    def get_queryset(self):
        return super().get_queryset().filter(employee=self.request.user.employee)


class MyPageMixin:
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

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, self.success_message)
        return response


class MyFormMixin(MyPageMixin):
    template_name = "crud/form.html"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs.update(
            organization=self.request.organization,
            employee=self.request.user.employee,
        )
        return kwargs


class MyDeleteMixin(MyPageMixin):
    template_name = "crud/confirm_delete.html"


# ---- Leave requests ----


class MyLeaveListView(OwnQuerysetMixin, ListView):
    model = LeaveRequest
    template_name = "scheduling/my_leave_list.html"

    def get_queryset(self):
        return super().get_queryset().select_related("reviewed_by")


class MyLeaveCreateView(MyFormMixin, EmployeeRequiredMixin, CreateView):
    model = LeaveRequest
    form_class = MyLeaveForm
    title = _("Request leave")
    list_url_name = "me:leave_list"
    success_message = _("Leave request sent. Your manager will review it.")


class MyLeaveCancelView(OwnQuerysetMixin, SingleObjectMixin, View):
    """Withdraw one of the employee's own pending requests (POST only)."""

    model = LeaveRequest
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        leave = self.get_object()
        try:
            leave.withdraw()
            messages.success(request, _("Leave request withdrawn."))
        except ValidationError as error:
            messages.error(request, "; ".join(error.messages))
        return redirect("me:leave_list")


# ---- Availability ----


class MyAvailabilityListView(OwnQuerysetMixin, ListView):
    model = Availability
    template_name = "scheduling/my_availability.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        by_day = defaultdict(list)
        for window in context["object_list"]:
            by_day[window.weekday].append(window)
        context["days"] = [
            {"label": label, "windows": by_day.get(value, [])}
            for value, label in Weekday.choices
        ]
        return context


class MyAvailabilityCreateView(MyFormMixin, EmployeeRequiredMixin, CreateView):
    model = Availability
    form_class = AvailabilityForm
    title = _("New availability window")
    list_url_name = "me:availability_list"
    success_message = _("Window saved.")


class MyAvailabilityUpdateView(MyFormMixin, OwnQuerysetMixin, UpdateView):
    model = Availability
    form_class = AvailabilityForm
    title = _("Edit availability window")
    list_url_name = "me:availability_list"
    success_message = _("Window updated.")


class MyAvailabilityDeleteView(MyDeleteMixin, OwnQuerysetMixin, DeleteView):
    model = Availability
    title = _("Delete availability window")
    list_url_name = "me:availability_list"
    success_message = _("Window deleted.")