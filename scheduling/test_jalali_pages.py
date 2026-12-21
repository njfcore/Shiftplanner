from datetime import date, time

from django.test import SimpleTestCase
from django.urls import reverse
from django.utils import translation

from .models import Holiday, LeaveRequest, Schedule
from .solver import (
    Assignment,
    EmployeeInfo,
    Problem,
    Requirement,
    ShiftInfo,
    check_assignments,
)
from .test_employee_area import EmployeeAreaTestCase
from .test_employee_views import make_profile
from .test_views import ViewTestCase

# Persian text is written as escapes so that the file survives any editor.
AZAR = "\u0622\u0630\u0631"  # month 9

NOV_28 = date(2026, 11, 28)  # 7 Azar 1405
DEC_4 = date(2026, 12, 4)  # 13 Azar 1405
YALDA = date(2026, 12, 21)  # 30 Azar 1405


class JalaliFormTests(ViewTestCase):
    def post_schedule(self, **extra):
        data = {"name": "Week", "start_date": "1405/09/07", "end_date": "1405/09/13"}
        data.update(extra)
        with translation.override("fa"):
            return self.client.post(reverse("scheduling:schedule_create"), data)

    def test_a_schedule_is_created_from_jalali_dates(self):
        response = self.post_schedule()
        self.assertEqual(response.status_code, 302)
        schedule = Schedule.objects.get()
        self.assertEqual((schedule.start_date, schedule.end_date), (NOV_28, DEC_4))

    def test_gregorian_dates_are_still_accepted_in_persian(self):
        self.post_schedule(start_date="2026-11-28", end_date="2026-12-04")
        schedule = Schedule.objects.get()
        self.assertEqual((schedule.start_date, schedule.end_date), (NOV_28, DEC_4))

    def test_an_impossible_jalali_date_is_a_form_error(self):
        response = self.post_schedule(end_date="1405/12/30")  # 1405 is not a leap year
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Schedule.objects.count(), 0)
        self.assertContains(response, 'value="1405/12/30"')

    def test_period_rules_still_apply(self):
        response = self.post_schedule(start_date="1405/09/13", end_date="1405/09/07")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Schedule.objects.count(), 0)

    def test_a_holiday_is_created_and_shown_again_in_jalali(self):
        with translation.override("fa"):
            self.client.post(
                reverse("scheduling:holiday_create"), {"date": "1405/09/30", "name": "Yalda"}
            )
            holiday = Holiday.objects.get()
            self.assertEqual(holiday.date, YALDA)
            response = self.client.get(reverse("scheduling:holiday_update", args=[holiday.pk]))
        self.assertContains(response, 'value="1405/09/30"')
        self.assertContains(response, 'type="text"')

    def test_the_manager_leave_form_accepts_jalali_dates(self):
        employee = make_profile(self.org, "09130000801")
        with translation.override("fa"):
            self.client.post(
                reverse("scheduling:leave_create"),
                {"employee": employee.pk, "start_date": "1405/09/07",
                 "end_date": "1405/09/08", "reason": "", "approve_now": "on"},
            )
        leave = LeaveRequest.objects.get()
        self.assertEqual((leave.start_date, leave.end_date), (NOV_28, date(2026, 11, 29)))
        self.assertEqual(leave.status, LeaveRequest.Status.APPROVED)

    def test_english_forms_are_unchanged(self):
        with translation.override("en"):
            response = self.client.get(reverse("scheduling:schedule_create"))
        self.assertContains(response, 'type="date"')
        self.assertNotContains(response, 'type="text" name="start_date"')


class JalaliPageTests(ViewTestCase):
    def setUp(self):
        super().setUp()
        self.schedule = Schedule.objects.create(
            organization=self.org, name="Week", start_date=NOV_28, end_date=DEC_4
        )

    def test_lists_and_pages_show_jalali_dates_in_persian(self):
        with translation.override("fa"):
            listing = self.client.get(reverse("scheduling:schedule_list"))
            detail = self.client.get(
                reverse("scheduling:schedule_detail", args=[self.schedule.pk])
            )
        self.assertContains(listing, "1405-09-07 - 1405-09-13")
        self.assertNotContains(listing, "2026-11-28")
        self.assertContains(detail, "1405-09-07 - 1405-09-13")

    def test_english_pages_keep_gregorian_dates(self):
        with translation.override("en"):
            listing = self.client.get(reverse("scheduling:schedule_list"))
        self.assertContains(listing, "2026-11-28 - 2026-12-04")

    def test_grid_cell_links_keep_iso_dates_in_urls(self):
        employee = make_profile(self.org, "09130000802")
        with translation.override("fa"):
            detail = self.client.get(
                reverse("scheduling:schedule_detail", args=[self.schedule.pk])
            )
        self.assertContains(
            detail, f"/schedules/{self.schedule.pk}/cell/{employee.pk}/2026-11-28/"
        )

    def test_object_names_use_the_active_calendar(self):
        holiday = Holiday.objects.create(organization=self.org, date=YALDA, name="Yalda")
        url = reverse("scheduling:holiday_delete", args=[holiday.pk])
        with translation.override("fa"):
            persian = self.client.get(url)
        with translation.override("en"):
            english = self.client.get(url)
        self.assertContains(persian, "1405-09-30")
        self.assertContains(english, "2026-12-21")


class JalaliMonthCalendarTests(EmployeeAreaTestCase):
    def setUp(self):
        super().setUp()
        schedule = self.published(date(2026, 11, 21), date(2026, 11, 22), name="Azar start")
        self.assign(self.me, date(2026, 11, 21), schedule=schedule)  # last day of Aban
        self.assign(self.me, date(2026, 11, 22), schedule=schedule)  # 1 Azar

    def month_in(self, language, anchor=date(2026, 12, 7)):
        with translation.override(language):
            return self.client.get(
                self.calendar_url, {"mode": "month", "date": anchor.isoformat()}
            )

    def test_the_month_is_a_jalali_month_in_persian(self):
        response = self.month_in("fa")
        weeks = response.context["weeks"]
        self.assertEqual(len(weeks), 5)
        self.assertEqual(weeks[0][0]["date"], date(2026, 11, 21))
        self.assertFalse(weeks[0][0]["in_month"])
        self.assertEqual(weeks[0][1]["date"], date(2026, 11, 22))
        self.assertTrue(weeks[0][1]["in_month"])
        self.assertEqual(weeks[4][6]["date"], date(2026, 12, 25))
        self.assertContains(response, AZAR)

    def test_hours_count_only_the_jalali_month(self):
        self.assertEqual(self.month_in("fa").context["hours"], 8)

    def test_navigation_moves_by_jalali_months(self):
        response = self.month_in("fa")
        self.assertEqual(response.context["previous_url"], "?mode=month&date=2026-10-23")
        self.assertEqual(response.context["next_url"], "?mode=month&date=2026-12-22")

    def test_day_links_keep_iso_dates(self):
        self.assertContains(self.month_in("fa"), "date=2026-11-22")

    def test_the_english_month_is_still_gregorian(self):
        response = self.month_in("en")
        weeks = response.context["weeks"]
        self.assertEqual(weeks[0][0]["date"], date(2026, 11, 28))
        self.assertEqual(response.context["previous_url"], "?mode=month&date=2026-11-01")
        self.assertEqual(response.context["next_url"], "?mode=month&date=2027-01-01")
        self.assertEqual(response.context["hours"], 0)


class JalaliMessageTests(SimpleTestCase):
    def test_rule_check_messages_show_the_week_in_jalali(self):
        morning = ShiftInfo(1, "Morning", time(8, 0), time(16, 0))
        problem = Problem(
            [EmployeeInfo(1, "Ali", max_weekly_minutes=8 * 60)],
            [morning],
            [Requirement(date(2026, 11, 14), 1, 1), Requirement(date(2026, 11, 15), 1, 1)],
        )
        assignments = [Assignment(1, date(2026, 11, 14), 1), Assignment(1, date(2026, 11, 15), 1)]
        with translation.override("fa"):
            persian = check_assignments(problem, assignments)[0].message
        with translation.override("en"):
            english = check_assignments(problem, assignments)[0].message
        self.assertIn("1405-08-23", persian)
        self.assertIn("2026-11-14", english)
