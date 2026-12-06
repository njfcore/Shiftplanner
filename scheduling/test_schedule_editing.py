from datetime import date, time

from django.contrib.messages import constants, get_messages
from django.urls import reverse

from .models import (
    LeaveRequest,
    Schedule,
    ShiftAssignment,
    ShiftType,
    Weekday,
)
from .test_employee_views import make_profile
from .test_schedule_views import SAT, SUN, ScheduleTestCase


class CellTestCase(ScheduleTestCase):
    def setUp(self):
        super().setUp()
        self.employee = make_profile(self.org, "09130000201")
        self.night = ShiftType.objects.create(
            organization=self.org, name="Night",
            start_time=time(23, 0), end_time=time(7, 0), is_night=True,
        )

    def cell_url(self, employee=None, day="2026-11-14", schedule=None):
        schedule = schedule or self.schedule
        employee = employee or self.employee
        return reverse("scheduling:schedule_cell", args=[schedule.pk, employee.pk, day])

    def save_cell(self, shift, **kwargs):
        return self.client.post(self.cell_url(**kwargs), {"shift": shift.pk if shift else ""})

    def existing(self, shift=None, manual=False, day=SAT):
        return ShiftAssignment.objects.create(
            organization=self.org, schedule=self.schedule, employee=self.employee,
            shift_type=shift or self.shift, date=day, is_manual=manual,
        )

    def publish_schedule_directly(self):
        self.schedule.status = Schedule.Status.PUBLISHED
        self.schedule.save()


class CellEditTests(CellTestCase):
    def test_form_shows_the_current_shift(self):
        self.existing(self.night)
        response = self.client.get(self.cell_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Night")
        self.assertContains(response, "checked")

    def test_assigning_creates_a_manual_assignment(self):
        response = self.save_cell(self.shift)
        self.assertRedirects(response, self.detail_url)
        assignment = ShiftAssignment.objects.get()
        self.assertEqual(assignment.employee, self.employee)
        self.assertEqual(assignment.shift_type, self.shift)
        self.assertEqual(assignment.date, SAT)
        self.assertEqual(assignment.organization, self.org)
        self.assertTrue(assignment.is_manual)
        self.assertEqual(
            [m.level for m in get_messages(response.wsgi_request)], [constants.SUCCESS]
        )

    def test_changing_the_shift_updates_the_same_row(self):
        assignment = self.existing(self.night)
        self.save_cell(self.shift)
        assignment.refresh_from_db()
        self.assertEqual(assignment.shift_type, self.shift)
        self.assertTrue(assignment.is_manual)
        self.assertEqual(ShiftAssignment.objects.count(), 1)

    def test_choosing_off_removes_the_assignment(self):
        self.existing()
        self.save_cell(None)
        self.assertEqual(ShiftAssignment.objects.count(), 0)

    def test_choosing_off_on_an_empty_cell_is_harmless(self):
        response = self.save_cell(None)
        self.assertRedirects(response, self.detail_url)
        self.assertEqual(
            [m.level for m in get_messages(response.wsgi_request)], [constants.INFO]
        )
        self.assertEqual(ShiftAssignment.objects.count(), 0)

    def test_date_outside_the_schedule_is_not_found(self):
        self.assertEqual(self.client.get(self.cell_url(day="2026-12-25")).status_code, 404)

    def test_invalid_date_is_not_found(self):
        self.assertEqual(self.client.get(self.cell_url(day="not-a-date")).status_code, 404)

    def test_employee_of_another_organization_is_not_found(self):
        foreign = make_profile(self.other, "09130000202")
        self.assertEqual(self.client.get(self.cell_url(employee=foreign)).status_code, 404)
        self.assertEqual(self.save_cell(self.shift, employee=foreign).status_code, 404)
        self.assertEqual(ShiftAssignment.objects.count(), 0)

    def test_schedule_of_another_organization_is_not_found(self):
        foreign = self.foreign_schedule()
        self.assertEqual(self.client.get(self.cell_url(schedule=foreign)).status_code, 404)

    def test_shift_type_of_another_organization_is_rejected(self):
        foreign_shift = ShiftType.objects.create(
            organization=self.other, name="Foreign shift",
            start_time=time(8, 0), end_time=time(16, 0),
        )
        response = self.client.post(self.cell_url(), {"shift": foreign_shift.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(ShiftAssignment.objects.count(), 0)

    def test_published_schedule_cannot_be_edited(self):
        self.publish_schedule_directly()
        self.assertRedirects(self.client.get(self.cell_url()), self.detail_url)
        response = self.save_cell(self.shift)
        self.assertRedirects(response, self.detail_url)
        self.assertEqual(
            [m.level for m in get_messages(response.wsgi_request)], [constants.ERROR]
        )
        self.assertEqual(ShiftAssignment.objects.count(), 0)

    def test_employees_are_forbidden(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.cell_url()).status_code, 403)
        self.assertEqual(self.save_cell(self.shift).status_code, 403)
        self.assertEqual(ShiftAssignment.objects.count(), 0)

    def test_assignment_during_leave_is_allowed_but_flagged(self):
        LeaveRequest.objects.create(
            organization=self.org, employee=self.employee, start_date=SAT, end_date=SAT,
            status=LeaveRequest.Status.APPROVED,
        )
        self.save_cell(self.shift)
        self.assertEqual(ShiftAssignment.objects.count(), 1)
        response = self.client.get(self.detail_url)
        self.assertContains(response, "cannot work")
        self.assertGreaterEqual(response.context["error_count"], 1)

    def test_grid_cells_link_to_the_edit_page_only_for_drafts(self):
        self.assertContains(self.client.get(self.detail_url), self.cell_url())
        self.publish_schedule_directly()
        self.assertNotContains(self.client.get(self.detail_url), self.cell_url())

    def test_manual_edit_survives_regeneration(self):
        self.require(Weekday.SUNDAY)
        self.save_cell(self.shift)  # Saturday, manual
        self.generate()
        dates = set(self.schedule.assignments.values_list("date", flat=True))
        self.assertEqual(dates, {SAT, SUN})
        self.assertTrue(self.schedule.assignments.get(date=SAT).is_manual)


class PublishTests(ScheduleTestCase):
    def setUp(self):
        super().setUp()
        self.employee = make_profile(self.org, "09130000301")
        self.publish_url = reverse("scheduling:schedule_publish", args=[self.schedule.pk])
        self.unpublish_url = reverse("scheduling:schedule_unpublish", args=[self.schedule.pk])

    def ready(self, count=1):
        self.require(Weekday.SATURDAY, count=count)
        self.generate()
        # Render the page so the "generated" message is consumed and does
        # not mix with the messages of the action under test.
        self.client.get(self.detail_url)

    def publish(self, **extra):
        return self.client.post(self.publish_url, extra)

    def reload(self):
        self.schedule.refresh_from_db()
        return self.schedule

    def manual_assignment_during_leave(self):
        LeaveRequest.objects.create(
            organization=self.org, employee=self.employee, start_date=SAT, end_date=SAT,
            status=LeaveRequest.Status.APPROVED,
        )
        ShiftAssignment.objects.create(
            organization=self.org, schedule=self.schedule, employee=self.employee,
            shift_type=self.shift, date=SAT, is_manual=True,
        )

    def test_publishing_a_complete_schedule(self):
        self.ready()
        response = self.publish()
        self.assertRedirects(response, self.detail_url)
        schedule = self.reload()
        self.assertEqual(schedule.status, Schedule.Status.PUBLISHED)
        self.assertIsNotNone(schedule.published_at)
        self.assertEqual(self.levels(response), [constants.SUCCESS])

    def test_empty_schedule_cannot_be_published(self):
        response = self.publish()
        self.assertEqual(self.reload().status, Schedule.Status.DRAFT)
        self.assertEqual(self.levels(response), [constants.ERROR])

    def test_rule_errors_block_publishing_unless_forced(self):
        self.manual_assignment_during_leave()
        response = self.publish()
        self.assertEqual(self.reload().status, Schedule.Status.DRAFT)
        self.assertEqual(self.levels(response), [constants.ERROR])
        self.publish(force="1")
        self.assertEqual(self.reload().status, Schedule.Status.PUBLISHED)

    def test_coverage_warnings_do_not_block_publishing(self):
        self.ready(count=2)  # only one employee: understaffed warning
        self.publish()
        self.assertEqual(self.reload().status, Schedule.Status.PUBLISHED)

    def test_overlapping_published_schedule_blocks_publishing(self):
        self.ready()
        Schedule.objects.create(
            organization=self.org, name="Other", start_date=SUN,
            end_date=date(2026, 11, 20), status=Schedule.Status.PUBLISHED,
        )
        response = self.publish()
        self.assertEqual(self.reload().status, Schedule.Status.DRAFT)
        self.assertEqual(self.levels(response), [constants.ERROR])

    def test_reverting_to_a_draft(self):
        self.ready()
        self.publish()
        response = self.client.post(self.unpublish_url)
        self.assertRedirects(response, self.detail_url)
        schedule = self.reload()
        self.assertEqual(schedule.status, Schedule.Status.DRAFT)
        self.assertIsNone(schedule.published_at)

    def test_a_draft_cannot_be_reverted(self):
        response = self.client.post(self.unpublish_url)
        self.assertEqual(self.levels(response), [constants.ERROR])
        self.assertEqual(self.reload().status, Schedule.Status.DRAFT)

    def test_get_is_not_allowed(self):
        self.assertEqual(self.client.get(self.publish_url).status_code, 405)
        self.assertEqual(self.client.get(self.unpublish_url).status_code, 405)

    def test_other_organizations_schedule_is_not_found(self):
        foreign = self.foreign_schedule()
        for name in ("scheduling:schedule_publish", "scheduling:schedule_unpublish"):
            url = reverse(name, args=[foreign.pk])
            self.assertEqual(self.client.post(url).status_code, 404)

    def test_employees_are_forbidden(self):
        self.ready()
        self.client.force_login(self.staff)
        self.assertEqual(self.publish().status_code, 403)
        self.assertEqual(self.reload().status, Schedule.Status.DRAFT)

    def test_buttons_follow_the_status(self):
        self.ready()
        response = self.client.get(self.detail_url)
        self.assertContains(response, self.publish_url)
        self.assertNotContains(response, self.unpublish_url)
        self.publish()
        response = self.client.get(self.detail_url)
        self.assertContains(response, self.unpublish_url)
        self.assertNotContains(response, self.publish_url)