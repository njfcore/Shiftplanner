from collections import defaultdict
from datetime import timedelta

from django.utils import timezone

from core import calendars
from core.dates import is_jalali
from .models import Holiday, LeaveRequest, Schedule, ShiftAssignment
from .solver import is_holiday, week_start


def local_now():
    """Current local time without a time zone (shift times are local)."""
    return timezone.localtime().replace(tzinfo=None)


def published_assignments(profile):
    """The employee's assignments in published schedules only."""
    return (
        ShiftAssignment.objects.for_organization(profile.organization)
        .filter(employee=profile, schedule__status=Schedule.Status.PUBLISHED)
        .select_related("shift_type")
    )


def next_shift(profile, now=None):
    """The shift in progress or the next one to start, or None."""
    now = now or local_now()
    candidates = (
        published_assignments(profile)
        .filter(date__gte=now.date() - timedelta(days=1))  # an overnight shift may have started yesterday
        .order_by("date", "shift_type__start_time")
    )
    for assignment in candidates:
        if assignment.end_at > now:
            return assignment
    return None


def _holiday_dates(organization, start, end):
    return set(
        Holiday.objects.for_organization(organization)
        .filter(date__gte=start, date__lte=end)
        .values_list("date", flat=True)
    )


def _leave_dates(profile, start, end):
    days = set()
    leaves = (
        LeaveRequest.objects.for_organization(profile.organization)
        .approved()
        .filter(employee=profile, start_date__lte=end, end_date__gte=start)
    )
    for leave in leaves:
        day = max(leave.start_date, start)
        last = min(leave.end_date, end)
        while day <= last:
            days.add(day)
            day += timedelta(days=1)
    return days


def _coworkers(profile, start, end):
    """(date, shift type id) -> names of the other employees on that shift."""
    mine = published_assignments(profile).filter(date__gte=start, date__lte=end)
    wanted = {(a.date, a.shift_type_id) for a in mine}
    result = defaultdict(list)
    if not wanted:
        return result
    others = (
        ShiftAssignment.objects.for_organization(profile.organization)
        .filter(
            schedule__status=Schedule.Status.PUBLISHED,
            date__gte=start,
            date__lte=end,
            employee__is_active=True,
        )
        .exclude(employee=profile)
        .select_related("employee__user")
        .order_by("employee__user__first_name", "employee__user__last_name")
    )
    for item in others:
        key = (item.date, item.shift_type_id)
        if key in wanted:
            result[key].append(item.employee.user.get_full_name())
    return result


def build_days(profile, start, end, today, with_coworkers=False):
    """One dict per day from start to end (inclusive) for the calendar."""
    assignments = {
        a.date: a
        for a in published_assignments(profile).filter(date__gte=start, date__lte=end)
    }
    holidays = _holiday_dates(profile.organization, start, end)
    leaves = _leave_dates(profile, start, end)
    mates = _coworkers(profile, start, end) if with_coworkers else {}
    days = []
    day = start
    while day <= end:
        assignment = assignments.get(day)
        days.append(
            {
                "date": day,
                "assignment": assignment,
                "holiday": is_holiday(day, holidays),
                "leave": day in leaves,
                "today": day == today,
                "coworkers": mates.get((day, assignment.shift_type_id), []) if assignment else [],
            }
        )
        day += timedelta(days=1)
    return days


def total_hours(days):
    return sum(d["assignment"].hours for d in days if d["assignment"])


def week_calendar(profile, anchor, today, with_coworkers=True):
    """The Saturday-based week that contains `anchor`."""
    start = week_start(anchor)
    end = start + timedelta(days=6)
    days = build_days(profile, start, end, today, with_coworkers)
    return {
        "start": start,
        "end": end,
        "days": days,
        "hours": total_hours(days),
        "previous_date": start - timedelta(days=7),
        "next_date": start + timedelta(days=7),
    }


def month_calendar(profile, anchor, today):
    """The month of `anchor` as whole Saturday-based weeks.

    The month is Jalali when Persian is active and Gregorian otherwise.
    """
    first, last, previous_start, next_start = calendars.month_span(anchor, is_jalali())
    grid_start = week_start(first)
    grid_end = week_start(last) + timedelta(days=6)
    days = build_days(profile, grid_start, grid_end, today)
    for day in days:
        day["in_month"] = first <= day["date"] <= last
    weeks = [days[i : i + 7] for i in range(0, len(days), 7)]
    return {
        "first": first,
        "weeks": weeks,
        "hours": total_hours([d for d in days if d["in_month"]]),
        "previous_date": previous_start,
        "next_date": next_start,
    }


def dashboard_data(profile, now=None):
    now = now or local_now()
    today = now.date()
    upcoming = next_shift(profile, now)
    week = week_calendar(profile, today, today, with_coworkers=False)
    return {
        "profile": profile,
        "next_shift": upcoming,
        "next_shift_current": bool(upcoming and upcoming.start_at <= now < upcoming.end_at),
        "week_days": week["days"],
        "week_hours": week["hours"],
    }