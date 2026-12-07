from datetime import date

from django.utils import timezone
from django.utils.functional import cached_property
from django.views.generic import TemplateView

from accounts.permissions import EmployeeRequiredMixin

from . import selectors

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