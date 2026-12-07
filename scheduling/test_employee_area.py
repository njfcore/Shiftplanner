from datetime import date, datetime, time, timedelta

from django.urls import reverse
from django.utils import timezone

from . import selectors
from .models import Holiday, LeaveRequest, Schedule, ShiftAssignment, ShiftType
from .test_employee_views import make_profile
from .test_schedule_views import SAT, SUN, ScheduleTestCase

FRI = date(2026, 11, 20)


class EmployeeAreaTestCase(ScheduleTestCase):
    def setUp(self):
        super().setUp()
        self.me = make_profile(self.org, "09130000501", first_name="Me")
        self.friend = make_profile(self.org, "09130000502", first_name="Friend")
        self.night = ShiftType.objects.create(
            organization=self.org, name="Night",
            start_time=time(22, 0), end_time=time(6, 0), is_night=True,
        )
        self.schedule.status = Schedule.Status.PUBLISHED
        self.schedule.save()
        self.client.force_login(self.me.user)
        self.calendar_url = reverse("me:calendar")
        self.dashboard_url = reverse("dashboard")

    def assign(self, employee, day=SAT, shift=None, schedule=None):
        return ShiftAssignment.objects.create(
            organization=self.org, schedule=schedule or self.schedule,
            employee=employee, shift_type=shift or self.shift, date=day,
        )

    def published(self, start, end, name="Published"):
        return Schedule.objects.create(
            organization=self.org, name=name, start_date=start, end_date=end,
            status=Schedule.Status.PUBLISHED,
        )

    def week(self, day=SAT):
        return self.client.get(self.calendar_url, {"mode": "week", "date": day.isoformat()})

    def month(self, day=SAT):
        return self.client.get(self.calendar_url, {"mode": "month", "date": day.isoformat()})


class AccessTests(EmployeeAreaTestCase):
    def test_login_required(self):
        self.client.logout()
        response = self.client.get(self.calendar_url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)

    def test_users_without_an_employee_profile_are_forbidden(self):
        for user in (self.owner, self.staff):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.calendar_url).status_code, 403)

    def test_inactive_profile_is_forbidden(self):
        self.me.is_active = False
        self.me.save()
        self.assertEqual(self.client.get(self.calendar_url).status_code, 403)


class WeekViewTests(EmployeeAreaTestCase):
    def test_shows_own_published_assignment(self):
        self.assign(self.me)
        response = self.week()
        days = response.context["days"]
        self.assertEqual(len(days), 7)
        self.assertEqual(days[0]["date"], SAT)
        self.assertEqual(days[0]["assignment"].shift_type, self.shift)
        self.assertContains(response, "Morning")

    def test_week_starts_on_saturday(self):
        response = self.week(SUN)
        self.assertEqual(response.context["days"][0]["date"], SAT)

    def test_draft_schedules_are_hidden(self):
        self.schedule.status = Schedule.Status.DRAFT
        self.schedule.save()
        self.assign(self.me)
        self.assertIsNone(self.week().context["days"][0]["assignment"])

    def test_hours_are_summed(self):
        self.assign(self.me, SAT, self.shift)
        self.assign(self.me, SUN, self.night)
        self.assertEqual(self.week().context["hours"], 16)

    def test_other_employees_shifts_are_not_shown_as_mine(self):
        self.assign(self.friend)
        response = self.week()
        self.assertTrue(all(d["assignment"] is None for d in response.context["days"]))

    def test_coworkers_of_the_same_shift_are_listed(self):
        self.assign(self.me, SAT, self.shift)
        self.assign(self.friend, SAT, self.shift)
        other = make_profile(self.org, "09130000503", first_name="Other")
        self.assign(other, SAT, self.night)  # a different shift: not a coworker
        self.assertEqual(self.week().context["days"][0]["coworkers"], ["Friend Test"])

    def test_inactive_coworkers_are_not_listed(self):
        self.assign(self.me)
        self.assign(self.friend)
        self.friend.is_active = False
        self.friend.save()
        self.assertEqual(self.week().context["days"][0]["coworkers"], [])

    def test_coworkers_come_from_published_schedules_only(self):
        self.assign(self.me)
        draft = Schedule.objects.create(
            organization=self.org, name="Draft", start_date=SAT, end_date=SUN
        )
        self.assign(self.friend, SAT, self.shift, schedule=draft)
        self.assertEqual(self.week().context["days"][0]["coworkers"], [])

    def test_other_organizations_are_invisible(self):
        self.assign(self.me)
        foreign_shift = ShiftType.objects.create(
            organization=self.other, name="Morning",
            start_time=time(8, 0), end_time=time(16, 0),
        )
        foreign_schedule = Schedule.objects.create(
            organization=self.other, name="Foreign", start_date=SAT, end_date=SUN,
            status=Schedule.Status.PUBLISHED,
        )
        foreigner = make_profile(self.other, "09130000504", first_name="Foreigner")
        ShiftAssignment.objects.create(
            organization=self.other, schedule=foreign_schedule, employee=foreigner,
            shift_type=foreign_shift, date=SAT,
        )
        response = self.week()
        self.assertEqual(response.context["days"][0]["coworkers"], [])
        self.assertNotContains(response, "Foreigner")

    def test_fridays_and_registered_holidays_are_flagged(self):
        Holiday.objects.create(organization=self.org, date=SUN, name="Test holiday")
        days = self.week(FRI).context["days"]
        self.assertEqual(days[6]["date"], FRI)
        self.assertTrue(days[6]["holiday"])
        self.assertTrue(days[1]["holiday"])  # the registered Sunday holiday
        self.assertFalse(days[0]["holiday"])

    def test_only_approved_leave_is_marked(self):
        LeaveRequest.objects.create(
            organization=self.org, employee=self.me, start_date=SAT, end_date=SAT,
            status=LeaveRequest.Status.APPROVED,
        )
        LeaveRequest.objects.create(
            organization=self.org, employee=self.me, start_date=SUN, end_date=SUN,
        )  # pending
        days = self.week().context["days"]
        self.assertTrue(days[0]["leave"])
        self.assertFalse(days[1]["leave"])

    def test_invalid_date_falls_back_to_today(self):
        response = self.client.get(self.calendar_url, {"date": "garbage"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["anchor"], timezone.localdate())

    def test_out_of_range_year_falls_back_to_today(self):
        response = self.client.get(self.calendar_url, {"date": "0001-01-01"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["anchor"], timezone.localdate())

    def test_unknown_mode_falls_back_to_week(self):
        response = self.client.get(self.calendar_url, {"mode": "bogus"})
        self.assertEqual(response.context["mode"], "week")

    def test_navigation_links_move_by_one_week(self):
        response = self.week()
        self.assertEqual(response.context["previous_url"], "?mode=week&date=2026-11-07")
        self.assertEqual(response.context["next_url"], "?mode=week&date=2026-11-21")


class MonthViewTests(EmployeeAreaTestCase):
    def test_grid_covers_whole_weeks(self):
        weeks = self.month().context["weeks"]
        self.assertEqual(len(weeks), 5)
        self.assertTrue(all(len(week) == 7 for week in weeks))
        self.assertEqual(weeks[0][0]["date"], date(2026, 10, 31))
        self.assertFalse(weeks[0][0]["in_month"])
        self.assertEqual(weeks[4][6]["date"], date(2026, 12, 4))

    def test_shows_assignments_and_hours(self):
        self.assign(self.me)
        response = self.month()
        cells = {d["date"]: d for week in response.context["weeks"] for d in week}
        self.assertIsNotNone(cells[SAT]["assignment"])
        self.assertEqual(response.context["hours"], 8)

    def test_hours_count_only_days_inside_the_month(self):
        self.assign(self.me, SAT)
        december = self.published(date(2026, 11, 29), date(2026, 12, 4), name="Next")
        self.assign(self.me, date(2026, 12, 1), schedule=december)  # shown in the grid, not in November
        self.assertEqual(self.month().context["hours"], 8)

    def test_navigation_links_move_by_one_month(self):
        response = self.month()
        self.assertEqual(response.context["previous_url"], "?mode=month&date=2026-10-01")
        self.assertEqual(response.context["next_url"], "?mode=month&date=2026-12-01")

    def test_december_wraps_to_january(self):
        response = self.month(date(2026, 12, 15))
        self.assertEqual(response.context["next_url"], "?mode=month&date=2027-01-01")
        self.assertEqual(response.context["previous_url"], "?mode=month&date=2026-11-01")


class DashboardTests(EmployeeAreaTestCase):
    def test_next_shift_is_the_upcoming_published_assignment(self):
        today = timezone.localdate()
        tomorrow = today + timedelta(days=1)
        schedule = self.published(today, today + timedelta(days=2))
        self.assign(self.me, tomorrow, schedule=schedule)
        response = self.client.get(self.dashboard_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["next_shift"].date, tomorrow)

    def test_past_assignments_are_not_the_next_shift(self):
        today = timezone.localdate()
        schedule = self.published(today - timedelta(days=5), today - timedelta(days=1))
        self.assign(self.me, today - timedelta(days=3), schedule=schedule)
        response = self.client.get(self.dashboard_url)
        self.assertIsNone(response.context["next_shift"])

    def test_draft_assignments_are_not_the_next_shift(self):
        today = timezone.localdate()
        draft = Schedule.objects.create(
            organization=self.org, name="Draft", start_date=today,
            end_date=today + timedelta(days=2),
        )
        self.assign(self.me, today + timedelta(days=1), schedule=draft)
        response = self.client.get(self.dashboard_url)
        self.assertIsNone(response.context["next_shift"])

    def test_week_overview_has_seven_days(self):
        response = self.client.get(self.dashboard_url)
        self.assertEqual(len(response.context["week_days"]), 7)

    def test_manager_dashboard_has_no_employee_section(self):
        self.client.force_login(self.owner)
        response = self.client.get(self.dashboard_url)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context.get("profile"))
        self.assertNotContains(response, self.calendar_url)


class SidebarTests(EmployeeAreaTestCase):
    def test_employee_sees_only_employee_links(self):
        response = self.client.get(self.dashboard_url)
        self.assertContains(response, self.calendar_url)
        self.assertNotContains(response, reverse("scheduling:skill_list"))

    def test_manager_sees_manager_links(self):
        self.client.force_login(self.owner)
        response = self.client.get(self.dashboard_url)
        self.assertContains(response, reverse("scheduling:skill_list"))
        self.assertNotContains(response, self.calendar_url)


class NextShiftSelectorTests(EmployeeAreaTestCase):
    def test_shift_in_progress_and_finished(self):
        assignment = self.assign(self.me, SAT)  # 08:00-16:00
        self.assertEqual(selectors.next_shift(self.me, datetime(2026, 11, 14, 9, 0)), assignment)
        self.assertIsNone(selectors.next_shift(self.me, datetime(2026, 11, 14, 17, 0)))

    def test_overnight_shift_started_yesterday_is_still_current(self):
        assignment = self.assign(self.me, SAT, self.night)  # 22:00 -> 06:00
        found = selectors.next_shift(self.me, datetime(2026, 11, 15, 3, 0))
        self.assertEqual(found, assignment)

    def test_picks_the_earliest_upcoming_shift(self):
        self.assign(self.me, SAT)
        sunday = self.assign(self.me, SUN)
        found = selectors.next_shift(self.me, datetime(2026, 11, 14, 17, 0))
        self.assertEqual(found, sunday)