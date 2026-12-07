from datetime import date, time, timedelta

from django.contrib.messages import constants
from django.urls import reverse
from django.utils import timezone

from .models import Availability, LeaveRequest, Schedule, ShiftRequirement, Weekday
from .services import generate_schedule
from .test_employee_area import EmployeeAreaTestCase
from .test_employee_views import make_profile
from .test_schedule_views import SAT, SUN
from .test_views import PASSWORD

PENDING = LeaveRequest.Status.PENDING
APPROVED = LeaveRequest.Status.APPROVED
REJECTED = LeaveRequest.Status.REJECTED
CANCELLED = LeaveRequest.Status.CANCELLED


class MyLeaveTestCase(EmployeeAreaTestCase):
    def setUp(self):
        super().setUp()
        self.list_url = reverse("me:leave_list")
        self.create_url = reverse("me:leave_create")
        self.today = timezone.localdate()

    def day(self, offset):
        return self.today + timedelta(days=offset)

    def make_leave(self, employee=None, start=None, end=None, status=PENDING):
        start = start or self.day(10)
        return LeaveRequest.objects.create(
            organization=self.org, employee=employee or self.me,
            start_date=start, end_date=end or start + timedelta(days=1), status=status,
        )

    def request_leave(self, start=None, end=None, **extra):
        start = start or self.day(10)
        data = {
            "start_date": start.isoformat(),
            "end_date": (end or start + timedelta(days=1)).isoformat(),
            "reason": "Trip",
        }
        data.update(extra)
        return self.client.post(self.create_url, data)

    def cancel_url(self, leave):
        return reverse("me:leave_cancel", args=[leave.pk])


class MyLeaveTests(MyLeaveTestCase):
    def test_login_and_employee_profile_are_required(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.list_url).status_code, 302)
        for user in (self.owner, self.staff):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.list_url).status_code, 403)
            self.assertEqual(self.client.get(self.create_url).status_code, 403)

    def test_list_shows_only_own_requests(self):
        mine = self.make_leave()
        self.make_leave(employee=self.friend)
        foreigner = make_profile(self.other, "09130000601")
        LeaveRequest.objects.create(
            organization=self.other, employee=foreigner,
            start_date=self.day(3), end_date=self.day(4),
        )
        response = self.client.get(self.list_url)
        self.assertEqual(list(response.context["object_list"]), [mine])

    def test_create_a_pending_request(self):
        response = self.request_leave()
        self.assertRedirects(response, self.list_url)
        leave = LeaveRequest.objects.get()
        self.assertEqual(leave.employee, self.me)
        self.assertEqual(leave.organization, self.org)
        self.assertEqual(leave.status, PENDING)
        self.assertIsNone(leave.reviewed_by)
        self.assertEqual(leave.reason, "Trip")
        self.assertEqual(self.levels(response), [constants.SUCCESS])

    def test_leave_may_start_today(self):
        self.request_leave(start=self.today, end=self.today)
        self.assertEqual(LeaveRequest.objects.count(), 1)

    def test_leave_in_the_past_is_rejected(self):
        response = self.request_leave(start=self.day(-2), end=self.day(1))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(LeaveRequest.objects.count(), 0)

    def test_end_before_start_is_rejected(self):
        response = self.request_leave(start=self.day(10), end=self.day(8))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(LeaveRequest.objects.count(), 0)

    def test_too_long_period_is_rejected(self):
        response = self.request_leave(start=self.day(10), end=self.day(10 + 61))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(LeaveRequest.objects.count(), 0)

    def test_overlapping_pending_or_approved_request_is_rejected(self):
        for status in (PENDING, APPROVED):
            LeaveRequest.objects.all().delete()
            self.make_leave(start=self.day(10), end=self.day(11), status=status)
            response = self.request_leave(start=self.day(11), end=self.day(12))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(LeaveRequest.objects.count(), 1)

    def test_rejected_and_cancelled_requests_do_not_block(self):
        self.make_leave(start=self.day(10), end=self.day(11), status=REJECTED)
        self.make_leave(start=self.day(10), end=self.day(11), status=CANCELLED)
        self.request_leave(start=self.day(10), end=self.day(11))
        self.assertEqual(LeaveRequest.objects.count(), 3)

    def test_other_employees_requests_do_not_block(self):
        self.make_leave(employee=self.friend, start=self.day(10), end=self.day(11))
        self.request_leave(start=self.day(10), end=self.day(11))
        self.assertEqual(LeaveRequest.objects.filter(employee=self.me).count(), 1)

    def test_cannot_submit_for_someone_else(self):
        self.request_leave(employee=self.friend.pk, status=APPROVED)
        leave = LeaveRequest.objects.get()
        self.assertEqual(leave.employee, self.me)
        self.assertEqual(leave.status, PENDING)

    def test_withdraw_a_pending_request(self):
        leave = self.make_leave()
        response = self.client.post(self.cancel_url(leave))
        self.assertRedirects(response, self.list_url)
        leave.refresh_from_db()
        self.assertEqual(leave.status, CANCELLED)
        self.assertIsNone(leave.reviewed_by)

    def test_an_approved_request_cannot_be_withdrawn_by_the_employee(self):
        leave = self.make_leave(status=APPROVED)
        response = self.client.post(self.cancel_url(leave))
        self.assertEqual(self.levels(response), [constants.ERROR])
        leave.refresh_from_db()
        self.assertEqual(leave.status, APPROVED)

    def test_other_employees_request_is_not_found(self):
        leave = self.make_leave(employee=self.friend)
        self.assertEqual(self.client.post(self.cancel_url(leave)).status_code, 404)
        leave.refresh_from_db()
        self.assertEqual(leave.status, PENDING)

    def test_withdraw_is_post_only(self):
        leave = self.make_leave()
        self.assertEqual(self.client.get(self.cancel_url(leave)).status_code, 405)

    def test_request_reaches_the_manager_who_can_approve_it(self):
        self.request_leave()
        leave = LeaveRequest.objects.get()
        self.client.force_login(self.owner)
        manager_list = self.client.get(reverse("scheduling:leave_list"))
        self.assertContains(manager_list, "Me Test")
        self.assertEqual(manager_list.context["pending_count"], 1)
        self.client.post(reverse("scheduling:leave_approve", args=[leave.pk]))
        self.client.force_login(self.me.user)
        listing = self.client.get(self.list_url)
        self.assertEqual(listing.context["object_list"][0].status, APPROVED)
        calendar = self.client.get(
            self.calendar_url, {"mode": "week", "date": leave.start_date.isoformat()}
        )
        days = {d["date"]: d for d in calendar.context["days"]}
        self.assertTrue(days[leave.start_date]["leave"])

    def test_approved_leave_requested_by_the_employee_blocks_generation(self):
        start = self.day(10)
        self.request_leave(start=start, end=start)
        LeaveRequest.objects.get().approve(self.owner)
        schedule = Schedule.objects.create(
            organization=self.org, name="Soon", start_date=start, end_date=start
        )
        ShiftRequirement.objects.create(
            organization=self.org, shift_type=self.shift,
            weekday=start.weekday(), required_count=1,
        )
        generate_schedule(schedule)
        assigned = list(schedule.assignments.values_list("employee_id", flat=True))
        self.assertEqual(assigned, [self.friend.id])


class MyAvailabilityTests(EmployeeAreaTestCase):
    def setUp(self):
        super().setUp()
        self.list_url = reverse("me:availability_list")
        self.create_url = reverse("me:availability_create")

    def window(self, employee=None, org=None, **extra):
        values = {
            "weekday": Weekday.SATURDAY, "start_time": time(9, 0),
            "end_time": time(13, 0), "kind": Availability.Kind.AVAILABLE,
        }
        values.update(extra)
        return Availability.objects.create(
            organization=org or self.org, employee=employee or self.me, **values
        )

    def post_window(self, **extra):
        data = {
            "weekday": Weekday.SATURDAY.value, "kind": "unavailable",
            "start_time": "09:00", "end_time": "13:00",
        }
        data.update(extra)
        return self.client.post(self.create_url, data)

    def test_list_groups_windows_by_weekday_starting_on_saturday(self):
        saturday = self.window()
        sunday = self.window(weekday=Weekday.SUNDAY)
        days = self.client.get(self.list_url).context["days"]
        self.assertEqual(len(days), 7)
        self.assertEqual(str(days[0]["label"]), "Saturday")
        self.assertEqual(days[0]["windows"], [saturday])
        self.assertEqual(days[1]["windows"], [sunday])
        self.assertEqual(days[2]["windows"], [])

    def test_list_shows_only_own_windows(self):
        mine = self.window()
        self.window(employee=self.friend)
        foreigner = make_profile(self.other, "09130000602")
        self.window(employee=foreigner, org=self.other)
        response = self.client.get(self.list_url)
        self.assertEqual(list(response.context["object_list"]), [mine])

    def test_create_a_window(self):
        response = self.post_window()
        self.assertRedirects(response, self.list_url)
        window = Availability.objects.get()
        self.assertEqual(window.employee, self.me)
        self.assertEqual(window.organization, self.org)
        self.assertEqual(window.kind, Availability.Kind.UNAVAILABLE)
        self.assertEqual(window.weekday, Weekday.SATURDAY)
        self.assertEqual((window.start_time, window.end_time), (time(9, 0), time(13, 0)))

    def test_overnight_window_is_allowed(self):
        self.post_window(start_time="22:00", end_time="06:00")
        self.assertTrue(Availability.objects.get().crosses_midnight)

    def test_equal_start_and_end_are_rejected(self):
        response = self.post_window(end_time="09:00")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Availability.objects.count(), 0)

    def test_cannot_create_a_window_for_someone_else(self):
        self.post_window(employee=self.friend.pk)
        self.assertEqual(Availability.objects.get().employee, self.me)

    def test_update_own_window(self):
        window = self.window()
        response = self.client.post(
            reverse("me:availability_update", args=[window.pk]),
            {"weekday": Weekday.MONDAY.value, "kind": "unavailable",
             "start_time": "10:00", "end_time": "12:00"},
        )
        self.assertRedirects(response, self.list_url)
        window.refresh_from_db()
        self.assertEqual(window.weekday, Weekday.MONDAY)
        self.assertEqual(window.kind, Availability.Kind.UNAVAILABLE)
        self.assertEqual(window.start_time, time(10, 0))

    def test_other_employees_window_cannot_be_edited(self):
        other = self.window(employee=self.friend)
        url = reverse("me:availability_update", args=[other.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(
            self.client.post(
                url, {"weekday": 5, "kind": "available",
                      "start_time": "01:00", "end_time": "02:00"},
            ).status_code,
            404,
        )
        other.refresh_from_db()
        self.assertEqual(other.start_time, time(9, 0))

    def test_delete_own_window(self):
        window = self.window()
        response = self.client.post(reverse("me:availability_delete", args=[window.pk]))
        self.assertRedirects(response, self.list_url)
        self.assertEqual(Availability.objects.count(), 0)

    def test_other_employees_window_cannot_be_deleted(self):
        other = self.window(employee=self.friend)
        url = reverse("me:availability_delete", args=[other.pk])
        self.assertEqual(self.client.post(url).status_code, 404)
        self.assertTrue(Availability.objects.filter(pk=other.pk).exists())

    def test_users_without_an_employee_profile_are_forbidden(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(self.list_url).status_code, 403)
        self.assertEqual(self.post_window().status_code, 403)
        self.assertEqual(Availability.objects.count(), 0)

    def test_an_unavailable_window_keeps_the_employee_off_generated_shifts(self):
        self.post_window(start_time="07:00", end_time="17:00")  # Saturday, unavailable
        draft = Schedule.objects.create(
            organization=self.org, name="Draft", start_date=SAT, end_date=SUN
        )
        ShiftRequirement.objects.create(
            organization=self.org, shift_type=self.shift,
            weekday=Weekday.SATURDAY, required_count=1,
        )
        generate_schedule(draft)
        assigned = list(draft.assignments.values_list("employee_id", flat=True))
        self.assertEqual(assigned, [self.friend.id])


class PasswordChangeTests(EmployeeAreaTestCase):
    NEW_PASSWORD = "Brand-new-pass-789"

    def setUp(self):
        super().setUp()
        self.url = reverse("accounts:password_change")

    def data(self, **extra):
        data = {
            "old_password": PASSWORD,
            "new_password1": self.NEW_PASSWORD,
            "new_password2": self.NEW_PASSWORD,
        }
        data.update(extra)
        return data

    def test_login_required(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)

    def test_change_password_and_stay_logged_in(self):
        response = self.client.post(self.url, self.data())
        self.assertRedirects(response, self.dashboard_url)
        self.me.user.refresh_from_db()
        self.assertTrue(self.me.user.check_password(self.NEW_PASSWORD))
        self.assertEqual(self.client.get(self.dashboard_url).status_code, 200)

    def test_wrong_old_password_is_rejected(self):
        response = self.client.post(self.url, self.data(old_password="not-the-password"))
        self.assertEqual(response.status_code, 200)
        self.me.user.refresh_from_db()
        self.assertTrue(self.me.user.check_password(PASSWORD))

    def test_weak_new_password_is_rejected(self):
        response = self.client.post(
            self.url, self.data(new_password1="12345678", new_password2="12345678")
        )
        self.assertEqual(response.status_code, 200)
        self.me.user.refresh_from_db()
        self.assertTrue(self.me.user.check_password(PASSWORD))

    def test_mismatched_new_passwords_are_rejected(self):
        response = self.client.post(self.url, self.data(new_password2="Different-pass-123"))
        self.assertEqual(response.status_code, 200)
        self.me.user.refresh_from_db()
        self.assertTrue(self.me.user.check_password(PASSWORD))

    def test_managers_can_change_their_password_too(self):
        self.client.force_login(self.owner)
        response = self.client.post(self.url, self.data())
        self.assertRedirects(response, self.dashboard_url)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password(self.NEW_PASSWORD))


class SidebarLinksTests(EmployeeAreaTestCase):
    def test_employee_sees_the_new_links(self):
        response = self.client.get(self.dashboard_url)
        self.assertContains(response, reverse("me:leave_list"))
        self.assertContains(response, reverse("me:availability_list"))
        self.assertContains(response, reverse("accounts:password_change"))

    def test_manager_does_not_see_employee_links(self):
        self.client.force_login(self.owner)
        response = self.client.get(self.dashboard_url)
        self.assertNotContains(response, reverse("me:leave_list"))
        self.assertContains(response, reverse("accounts:password_change"))