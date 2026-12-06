from datetime import date, timedelta

from django.contrib.messages import constants
from django.urls import reverse
from django.utils import timezone

from .models import Holiday, LeaveRequest, ShiftAssignment, Weekday
from .test_employee_views import make_profile
from .test_schedule_views import SAT, SUN, ScheduleTestCase

APPROVED = LeaveRequest.Status.APPROVED
PENDING = LeaveRequest.Status.PENDING
REJECTED = LeaveRequest.Status.REJECTED
CANCELLED = LeaveRequest.Status.CANCELLED


class LeaveTestCase(ScheduleTestCase):
    def setUp(self):
        super().setUp()
        self.employee = make_profile(self.org, "09130000401")
        self.leave_list_url = reverse("scheduling:leave_list")
        self.create_url = reverse("scheduling:leave_create")

    def make_leave(self, employee=None, start=SAT, end=SUN, status=PENDING, org=None):
        return LeaveRequest.objects.create(
            organization=org or self.org, employee=employee or self.employee,
            start_date=start, end_date=end, status=status,
        )

    def action_url(self, name, leave):
        return reverse(f"scheduling:leave_{name}", args=[leave.pk])

    def assign(self, employee=None, day=SAT):
        return ShiftAssignment.objects.create(
            organization=self.org, schedule=self.schedule,
            employee=employee or self.employee, shift_type=self.shift, date=day,
        )


class LeaveListTests(LeaveTestCase):
    def test_employees_are_forbidden(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.leave_list_url).status_code, 403)

    def test_shows_only_own_requests(self):
        foreign = make_profile(self.other, "09130000402", first_name="Foreigner")
        self.make_leave()
        self.make_leave(employee=foreign, org=self.other)
        response = self.client.get(self.leave_list_url)
        self.assertContains(response, "Ali Test")
        self.assertNotContains(response, "Foreigner")

    def test_pending_requests_come_first(self):
        self.make_leave(start=date(2026, 11, 20), end=date(2026, 11, 21), status=APPROVED)
        self.make_leave(start=date(2026, 11, 1), end=date(2026, 11, 2))
        response = self.client.get(self.leave_list_url)
        statuses = [leave.status for leave in response.context["object_list"]]
        self.assertEqual(statuses, ["pending", "approved"])

    def test_status_filter(self):
        self.make_leave(status=APPROVED)
        self.make_leave(start=date(2026, 12, 1), end=date(2026, 12, 2))
        response = self.client.get(self.leave_list_url, {"status": "approved"})
        statuses = [leave.status for leave in response.context["object_list"]]
        self.assertEqual(statuses, ["approved"])
        self.assertEqual(response.context["status"], "approved")

    def test_unknown_status_is_ignored(self):
        self.make_leave(status=APPROVED)
        self.make_leave(start=date(2026, 12, 1), end=date(2026, 12, 2))
        response = self.client.get(self.leave_list_url, {"status": "bogus"})
        self.assertEqual(len(response.context["object_list"]), 2)
        self.assertEqual(response.context["status"], "")

    def test_pending_count(self):
        self.make_leave(status=APPROVED)
        self.make_leave(start=date(2026, 12, 1), end=date(2026, 12, 2))
        response = self.client.get(self.leave_list_url)
        self.assertEqual(response.context["pending_count"], 1)


class LeaveCreateTests(LeaveTestCase):
    def post(self, employee=None, **extra):
        data = {
            "employee": (employee or self.employee).pk,
            "start_date": "2026-11-14",
            "end_date": "2026-11-15",
            "reason": "Trip",
            "approve_now": "on",
        }
        data.update(extra)
        data = {key: value for key, value in data.items() if value is not None}
        return self.client.post(self.create_url, data)

    def test_create_and_approve_immediately(self):
        response = self.post()
        self.assertRedirects(response, self.leave_list_url)
        leave = LeaveRequest.objects.get()
        self.assertEqual(leave.status, APPROVED)
        self.assertEqual(leave.reviewed_by, self.owner)
        self.assertEqual(leave.organization, self.org)
        self.assertEqual(leave.reason, "Trip")
        self.assertEqual(self.levels(response), [constants.SUCCESS])

    def test_create_as_pending(self):
        response = self.post(approve_now=None)
        leave = LeaveRequest.objects.get()
        self.assertEqual(leave.status, PENDING)
        self.assertIsNone(leave.reviewed_by)
        self.assertEqual(self.levels(response), [constants.SUCCESS])

    def test_end_before_start_is_rejected(self):
        response = self.post(end_date="2026-11-10")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(LeaveRequest.objects.count(), 0)

    def test_overlapping_request_is_rejected(self):
        self.make_leave(status=APPROVED)  # Saturday and Sunday
        response = self.post(start_date="2026-11-15", end_date="2026-11-16")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(LeaveRequest.objects.count(), 1)

    def test_overlap_with_rejected_or_cancelled_requests_is_allowed(self):
        self.make_leave(status=REJECTED)
        self.make_leave(status=CANCELLED)
        self.post()
        self.assertEqual(LeaveRequest.objects.count(), 3)

    def test_employee_of_another_organization_is_rejected(self):
        foreign = make_profile(self.other, "09130000403")
        response = self.post(employee=foreign)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(LeaveRequest.objects.count(), 0)

    def test_inactive_employee_is_not_offered(self):
        inactive = make_profile(self.org, "09130000404", is_active=False)
        response = self.post(employee=inactive)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(LeaveRequest.objects.count(), 0)

    def test_warns_when_the_employee_already_has_shifts(self):
        self.assign()
        response = self.post()
        self.assertEqual(self.levels(response), [constants.SUCCESS, constants.WARNING])


class LeaveActionTests(LeaveTestCase):
    def test_approve(self):
        leave = self.make_leave()
        response = self.client.post(self.action_url("approve", leave))
        self.assertRedirects(response, self.leave_list_url)
        leave.refresh_from_db()
        self.assertEqual(leave.status, APPROVED)
        self.assertEqual(leave.reviewed_by, self.owner)
        self.assertIsNotNone(leave.reviewed_at)

    def test_reject(self):
        leave = self.make_leave()
        self.client.post(self.action_url("reject", leave))
        leave.refresh_from_db()
        self.assertEqual(leave.status, REJECTED)

    def test_cancel_an_approved_request(self):
        leave = self.make_leave(status=APPROVED)
        self.client.post(self.action_url("cancel", leave))
        leave.refresh_from_db()
        self.assertEqual(leave.status, CANCELLED)
        self.assertEqual(leave.reviewed_by, self.owner)

    def test_cannot_approve_a_rejected_request(self):
        leave = self.make_leave(status=REJECTED)
        response = self.client.post(self.action_url("approve", leave))
        self.assertEqual(self.levels(response), [constants.ERROR])
        leave.refresh_from_db()
        self.assertEqual(leave.status, REJECTED)

    def test_cannot_cancel_a_rejected_request(self):
        leave = self.make_leave(status=REJECTED)
        response = self.client.post(self.action_url("cancel", leave))
        self.assertEqual(self.levels(response), [constants.ERROR])
        leave.refresh_from_db()
        self.assertEqual(leave.status, REJECTED)

    def test_get_is_not_allowed(self):
        leave = self.make_leave()
        self.assertEqual(self.client.get(self.action_url("approve", leave)).status_code, 405)

    def test_other_organizations_request_is_not_found(self):
        foreign_employee = make_profile(self.other, "09130000405")
        foreign = self.make_leave(employee=foreign_employee, org=self.other)
        for name in ("approve", "reject", "cancel"):
            response = self.client.post(self.action_url(name, foreign))
            self.assertEqual(response.status_code, 404)
        foreign.refresh_from_db()
        self.assertEqual(foreign.status, PENDING)

    def test_employees_are_forbidden(self):
        leave = self.make_leave()
        self.client.force_login(self.staff)
        self.assertEqual(self.client.post(self.action_url("approve", leave)).status_code, 403)
        leave.refresh_from_db()
        self.assertEqual(leave.status, PENDING)

    def test_approving_warns_about_existing_shifts(self):
        self.assign()
        leave = self.make_leave()
        response = self.client.post(self.action_url("approve", leave))
        self.assertEqual(self.levels(response), [constants.SUCCESS, constants.WARNING])

    def test_approved_leave_blocks_generation(self):
        leave = self.make_leave()
        self.client.post(self.action_url("approve", leave))
        self.require(Weekday.SATURDAY)
        self.generate()
        self.assertEqual(self.schedule.assignments.count(), 0)
        self.assertEqual(self.schedule.unfilled_slots.count(), 1)

    def test_cancelled_leave_does_not_block_generation(self):
        leave = self.make_leave()
        self.client.post(self.action_url("approve", leave))
        self.client.post(self.action_url("cancel", leave))
        self.require(Weekday.SATURDAY)
        self.generate()
        self.assertEqual(self.schedule.assignments.count(), 1)


class HolidayTests(ScheduleTestCase):
    def setUp(self):
        super().setUp()
        self.holiday_list_url = reverse("scheduling:holiday_list")

    def make_holiday(self, day, name="Holiday", org=None):
        return Holiday.objects.create(organization=org or self.org, date=day, name=name)

    def test_employees_are_forbidden(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.holiday_list_url).status_code, 403)

    def test_list_is_split_into_upcoming_and_past_and_isolated(self):
        today = timezone.localdate()
        self.make_holiday(today + timedelta(days=10), "Future day")
        self.make_holiday(today - timedelta(days=10), "Past day")
        self.make_holiday(today + timedelta(days=5), "Foreign day", org=self.other)
        response = self.client.get(self.holiday_list_url)
        self.assertEqual([h.name for h in response.context["upcoming"]], ["Future day"])
        self.assertEqual([h.name for h in response.context["past"]], ["Past day"])
        self.assertNotContains(response, "Foreign day")

    def test_create_sets_the_organization(self):
        response = self.client.post(
            reverse("scheduling:holiday_create"), {"date": "2026-12-21", "name": "Yalda"}
        )
        self.assertRedirects(response, self.holiday_list_url)
        holiday = Holiday.objects.get()
        self.assertEqual(holiday.organization, self.org)
        self.assertEqual(holiday.date, date(2026, 12, 21))

    def test_duplicate_date_is_a_form_error(self):
        self.make_holiday(date(2026, 12, 21))
        response = self.client.post(
            reverse("scheduling:holiday_create"), {"date": "2026-12-21", "name": "Again"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Holiday.objects.count(), 1)

    def test_same_date_is_allowed_in_another_organization(self):
        self.make_holiday(date(2026, 12, 21), org=self.other)
        self.client.post(
            reverse("scheduling:holiday_create"), {"date": "2026-12-21", "name": "Yalda"}
        )
        self.assertEqual(Holiday.objects.filter(date=date(2026, 12, 21)).count(), 2)

    def test_update(self):
        holiday = self.make_holiday(date(2026, 12, 21), "Old")
        response = self.client.post(
            reverse("scheduling:holiday_update", args=[holiday.pk]),
            {"date": "2026-12-22", "name": "Renamed"},
        )
        self.assertRedirects(response, self.holiday_list_url)
        holiday.refresh_from_db()
        self.assertEqual(holiday.name, "Renamed")
        self.assertEqual(holiday.date, date(2026, 12, 22))

    def test_delete(self):
        holiday = self.make_holiday(date(2026, 12, 21))
        response = self.client.post(reverse("scheduling:holiday_delete", args=[holiday.pk]))
        self.assertRedirects(response, self.holiday_list_url)
        self.assertEqual(Holiday.objects.count(), 0)

    def test_other_organizations_holiday_is_not_found(self):
        foreign = self.make_holiday(date(2026, 12, 21), org=self.other)
        for name in ("scheduling:holiday_update", "scheduling:holiday_delete"):
            self.assertEqual(self.client.get(reverse(name, args=[foreign.pk])).status_code, 404)
        self.assertTrue(Holiday.objects.filter(pk=foreign.pk).exists())

    def test_registered_holiday_is_highlighted_on_the_schedule_grid(self):
        self.make_holiday(SUN, "Test holiday")
        response = self.client.get(self.detail_url)
        columns = response.context["columns"]
        self.assertFalse(columns[0]["holiday"])  # Saturday
        self.assertTrue(columns[1]["holiday"])  # Sunday

    def test_sidebar_links(self):
        response = self.client.get(reverse("dashboard"))
        self.assertContains(response, reverse("scheduling:leave_list"))
        self.assertContains(response, self.holiday_list_url)