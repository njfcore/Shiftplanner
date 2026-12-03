from datetime import date, time

from django.contrib.messages import constants, get_messages
from django.urls import reverse

from .models import (
    LeaveRequest,
    Schedule,
    ShiftAssignment,
    ShiftRequirement,
    ShiftType,
    UnfilledSlot,
    Weekday,
)
from .test_employee_views import make_profile
from .test_views import ViewTestCase

SAT = date(2026, 11, 14)
SUN = date(2026, 11, 15)


class ScheduleTestCase(ViewTestCase):
    def setUp(self):
        super().setUp()
        self.shift = ShiftType.objects.create(
            organization=self.org, name="Morning",
            start_time=time(8, 0), end_time=time(16, 0),
        )
        self.schedule = Schedule.objects.create(
            organization=self.org, name="Week 1", start_date=SAT, end_date=SUN
        )
        self.list_url = reverse("scheduling:schedule_list")
        self.detail_url = reverse("scheduling:schedule_detail", args=[self.schedule.pk])
        self.generate_url = reverse("scheduling:schedule_generate", args=[self.schedule.pk])
        self.delete_url = reverse("scheduling:schedule_delete", args=[self.schedule.pk])

    def require(self, weekday, count=1):
        return ShiftRequirement.objects.create(
            organization=self.org, shift_type=self.shift,
            weekday=weekday, required_count=count,
        )

    def generate(self, mode="keep"):
        return self.client.post(self.generate_url, {"mode": mode})

    def levels(self, response):
        return [m.level for m in get_messages(response.wsgi_request)]

    def foreign_schedule(self):
        return Schedule.objects.create(
            organization=self.other, name="Foreign plan", start_date=SAT, end_date=SUN
        )


class ScheduleListTests(ScheduleTestCase):
    def test_login_required(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.list_url).status_code, 302)

    def test_employees_are_forbidden(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.list_url).status_code, 403)

    def test_shows_only_own_schedules(self):
        self.foreign_schedule()
        response = self.client.get(self.list_url)
        self.assertContains(response, "Week 1")
        self.assertNotContains(response, "Foreign plan")

    def test_counts_assignments(self):
        make_profile(self.org, "09130000101")
        self.require(Weekday.SATURDAY)
        self.generate()
        response = self.client.get(self.list_url)
        listed = {s.pk: s for s in response.context["object_list"]}
        self.assertEqual(listed[self.schedule.pk].assignment_count, 1)
        self.assertEqual(listed[self.schedule.pk].unfilled_count, 0)


class ScheduleCreateTests(ScheduleTestCase):
    url_name = "scheduling:schedule_create"

    def post(self, **extra):
        data = {"name": "Next week", "start_date": "2026-11-21", "end_date": "2026-11-27"}
        data.update(extra)
        return self.client.post(reverse(self.url_name), data)

    def test_create_sets_organization_creator_and_opens_the_schedule(self):
        response = self.post()
        created = Schedule.objects.exclude(pk=self.schedule.pk).get()
        self.assertRedirects(
            response, reverse("scheduling:schedule_detail", args=[created.pk])
        )
        self.assertEqual(created.organization, self.org)
        self.assertEqual(created.created_by, self.owner)
        self.assertEqual(created.status, Schedule.Status.DRAFT)
        self.assertEqual(created.days, 7)

    def test_end_before_start_is_rejected(self):
        response = self.post(end_date="2026-11-10")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Schedule.objects.count(), 1)

    def test_too_long_period_is_rejected(self):
        response = self.post(start_date="2026-11-01", end_date="2027-01-31")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Schedule.objects.count(), 1)

    def test_name_is_optional(self):
        self.post(name="")
        self.assertEqual(Schedule.objects.exclude(pk=self.schedule.pk).get().name, "")


class ScheduleDetailTests(ScheduleTestCase):
    def test_other_organizations_schedule_is_not_found(self):
        foreign = self.foreign_schedule()
        url = reverse("scheduling:schedule_detail", args=[foreign.pk])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_employees_are_forbidden(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.detail_url).status_code, 403)

    def test_grid_shows_employees_and_shifts_after_generation(self):
        make_profile(self.org, "09130000101")
        self.require(Weekday.SATURDAY)
        self.generate()
        response = self.client.get(self.detail_url)
        self.assertContains(response, "Ali Test")
        self.assertContains(response, ">Morning<")

    def test_employees_of_other_organizations_are_hidden(self):
        make_profile(self.other, "09130000102", first_name="Foreigner")
        response = self.client.get(self.detail_url)
        self.assertNotContains(response, "Foreigner")

    def test_inactive_employee_with_an_assignment_is_still_listed(self):
        gone = make_profile(self.org, "09130000103", first_name="Gone", is_active=False)
        ShiftAssignment.objects.create(
            organization=self.org, schedule=self.schedule, employee=gone,
            shift_type=self.shift, date=SAT,
        )
        response = self.client.get(self.detail_url)
        self.assertContains(response, "Gone Test")
        self.assertContains(response, "Inactive")

    def test_unfilled_slots_are_shown_with_their_reason(self):
        make_profile(self.org, "09130000101")
        self.require(Weekday.SATURDAY, count=2)
        self.generate()
        self.assertEqual(UnfilledSlot.objects.count(), 1)
        response = self.client.get(self.detail_url)
        self.assertContains(response, "Only 1 available")

    def test_rule_violations_are_listed(self):
        employee = make_profile(self.org, "09130000101")
        LeaveRequest.objects.create(
            organization=self.org, employee=employee, start_date=SAT, end_date=SAT,
            status=LeaveRequest.Status.APPROVED,
        )
        ShiftAssignment.objects.create(
            organization=self.org, schedule=self.schedule, employee=employee,
            shift_type=self.shift, date=SAT,
        )
        response = self.client.get(self.detail_url)
        self.assertContains(response, "cannot work")
        self.assertGreaterEqual(response.context["error_count"], 1)

    def test_empty_schedule_has_no_violations(self):
        response = self.client.get(self.detail_url)
        self.assertContains(response, "No rule violations.")


class ScheduleGenerateTests(ScheduleTestCase):
    def test_get_is_not_allowed(self):
        self.assertEqual(self.client.get(self.generate_url).status_code, 405)

    def test_success_message_when_everything_is_filled(self):
        make_profile(self.org, "09130000101")
        self.require(Weekday.SATURDAY)
        response = self.generate()
        self.assertRedirects(response, self.detail_url)
        self.assertEqual(self.levels(response), [constants.SUCCESS])
        self.assertEqual(self.schedule.assignments.count(), 1)

    def test_warning_message_when_something_is_missing(self):
        make_profile(self.org, "09130000101")
        self.require(Weekday.SATURDAY, count=2)
        response = self.generate()
        self.assertEqual(self.levels(response), [constants.WARNING])
        self.assertEqual(self.schedule.unfilled_slots.count(), 1)

    def test_manual_assignments_are_kept_by_default(self):
        employee = make_profile(self.org, "09130000101")
        self.require(Weekday.SUNDAY)
        ShiftAssignment.objects.create(
            organization=self.org, schedule=self.schedule, employee=employee,
            shift_type=self.shift, date=SAT, is_manual=True,
        )
        self.generate()
        dates = set(self.schedule.assignments.values_list("date", flat=True))
        self.assertEqual(dates, {SAT, SUN})
        self.assertTrue(self.schedule.assignments.get(date=SAT).is_manual)

    def test_from_scratch_discards_manual_assignments(self):
        employee = make_profile(self.org, "09130000101")
        self.require(Weekday.SUNDAY)
        ShiftAssignment.objects.create(
            organization=self.org, schedule=self.schedule, employee=employee,
            shift_type=self.shift, date=SAT, is_manual=True,
        )
        self.generate(mode="scratch")
        dates = set(self.schedule.assignments.values_list("date", flat=True))
        self.assertEqual(dates, {SUN})

    def test_published_schedule_is_rejected(self):
        make_profile(self.org, "09130000101")
        self.require(Weekday.SATURDAY)
        self.schedule.status = Schedule.Status.PUBLISHED
        self.schedule.save()
        response = self.generate()
        self.assertEqual(self.levels(response), [constants.ERROR])
        self.assertEqual(self.schedule.assignments.count(), 0)

    def test_other_organizations_schedule_is_not_found(self):
        foreign = self.foreign_schedule()
        url = reverse("scheduling:schedule_generate", args=[foreign.pk])
        self.assertEqual(self.client.post(url, {"mode": "keep"}).status_code, 404)

    def test_employees_are_forbidden(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.generate().status_code, 403)
        self.assertEqual(self.schedule.assignments.count(), 0)


class ScheduleDeleteTests(ScheduleTestCase):
    def test_draft_can_be_deleted_with_its_assignments(self):
        employee = make_profile(self.org, "09130000101")
        ShiftAssignment.objects.create(
            organization=self.org, schedule=self.schedule, employee=employee,
            shift_type=self.shift, date=SAT,
        )
        response = self.client.post(self.delete_url)
        self.assertRedirects(response, self.list_url)
        self.assertEqual(Schedule.objects.count(), 0)
        self.assertEqual(ShiftAssignment.objects.count(), 0)

    def test_published_schedule_cannot_be_deleted(self):
        self.schedule.status = Schedule.Status.PUBLISHED
        self.schedule.save()
        self.assertEqual(self.client.get(self.delete_url).status_code, 404)
        self.assertEqual(self.client.post(self.delete_url).status_code, 404)
        self.assertEqual(Schedule.objects.count(), 1)

    def test_other_organizations_schedule_is_not_found(self):
        foreign = self.foreign_schedule()
        url = reverse("scheduling:schedule_delete", args=[foreign.pk])
        self.assertEqual(self.client.post(url).status_code, 404)
        self.assertTrue(Schedule.objects.filter(pk=foreign.pk).exists())