from datetime import date, time

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from organizations.models import Organization

from .models import EmployeeProfile, Schedule, ShiftAssignment, ShiftType, Skill

PASSWORD = "Str0ng-pass-123"


class ViewTestCase(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name="Org A")
        self.other = Organization.objects.create(name="Org B")
        self.owner = User.objects.create_user(
            phone="09120000001", password=PASSWORD,
            organization=self.org, role=User.Role.OWNER,
        )
        self.staff = User.objects.create_user(
            phone="09120000002", password=PASSWORD,
            organization=self.org, role=User.Role.EMPLOYEE,
        )
        self.client.force_login(self.owner)


class SkillViewTests(ViewTestCase):
    def test_login_required(self):
        self.client.logout()
        response = self.client.get(reverse("scheduling:skill_list"))
        self.assertEqual(response.status_code, 302)

    def test_employees_are_forbidden(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("scheduling:skill_list"))
        self.assertEqual(response.status_code, 403)

    def test_list_shows_only_own_skills(self):
        Skill.objects.create(organization=self.org, name="Cashier")
        Skill.objects.create(organization=self.other, name="Surgeon")
        response = self.client.get(reverse("scheduling:skill_list"))
        self.assertContains(response, "Cashier")
        self.assertNotContains(response, "Surgeon")

    def test_create_sets_the_users_organization(self):
        response = self.client.post(reverse("scheduling:skill_create"), {"name": "Cashier"})
        self.assertRedirects(response, reverse("scheduling:skill_list"))
        self.assertEqual(Skill.objects.get().organization, self.org)

    def test_duplicate_name_is_a_form_error_not_a_crash(self):
        Skill.objects.create(organization=self.org, name="Cashier")
        response = self.client.post(reverse("scheduling:skill_create"), {"name": "Cashier"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Skill.objects.count(), 1)

    def test_same_name_is_allowed_in_another_organization(self):
        Skill.objects.create(organization=self.other, name="Cashier")
        self.client.post(reverse("scheduling:skill_create"), {"name": "Cashier"})
        self.assertEqual(Skill.objects.filter(name="Cashier").count(), 2)

    def test_update(self):
        skill = Skill.objects.create(organization=self.org, name="Cashier")
        response = self.client.post(
            reverse("scheduling:skill_update", args=[skill.pk]), {"name": "Barista"}
        )
        self.assertRedirects(response, reverse("scheduling:skill_list"))
        skill.refresh_from_db()
        self.assertEqual(skill.name, "Barista")

    def test_other_organizations_skill_is_not_reachable(self):
        foreign = Skill.objects.create(organization=self.other, name="Surgeon")
        for name in ("scheduling:skill_update", "scheduling:skill_delete"):
            response = self.client.get(reverse(name, args=[foreign.pk]))
            self.assertEqual(response.status_code, 404)
        response = self.client.post(reverse("scheduling:skill_delete", args=[foreign.pk]))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(Skill.objects.filter(pk=foreign.pk).exists())

    def test_delete(self):
        skill = Skill.objects.create(organization=self.org, name="Cashier")
        response = self.client.post(reverse("scheduling:skill_delete", args=[skill.pk]))
        self.assertRedirects(response, reverse("scheduling:skill_list"))
        self.assertEqual(Skill.objects.count(), 0)


class ShiftTypeViewTests(ViewTestCase):
    def data(self, **extra):
        data = {"name": "Morning", "start_time": "08:00", "end_time": "16:00"}
        data.update(extra)
        return data

    def make_shift(self, org=None, **extra):
        values = {"name": "Morning", "start_time": time(8, 0), "end_time": time(16, 0)}
        values.update(extra)
        return ShiftType.objects.create(organization=org or self.org, **values)

    def test_create(self):
        response = self.client.post(reverse("scheduling:shift_type_create"), self.data())
        self.assertRedirects(response, reverse("scheduling:shift_type_list"))
        shift = ShiftType.objects.get()
        self.assertEqual(shift.organization, self.org)
        self.assertEqual(shift.start_time, time(8, 0))
        self.assertFalse(shift.is_night)

    def test_create_overnight_night_shift(self):
        data = self.data(name="Night", start_time="22:00", end_time="06:00", is_night="on")
        self.client.post(reverse("scheduling:shift_type_create"), data)
        shift = ShiftType.objects.get()
        self.assertTrue(shift.is_night)
        self.assertTrue(shift.crosses_midnight)

    def test_equal_times_are_a_form_error(self):
        response = self.client.post(
            reverse("scheduling:shift_type_create"), self.data(end_time="08:00")
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(ShiftType.objects.count(), 0)

    def test_duplicate_name_is_a_form_error(self):
        self.make_shift()
        response = self.client.post(reverse("scheduling:shift_type_create"), self.data())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(ShiftType.objects.count(), 1)

    def test_other_organizations_shift_type_is_not_reachable(self):
        foreign = self.make_shift(org=self.other)
        response = self.client.get(reverse("scheduling:shift_type_update", args=[foreign.pk]))
        self.assertEqual(response.status_code, 404)

    def test_unused_shift_type_can_be_deleted(self):
        shift = self.make_shift()
        response = self.client.post(reverse("scheduling:shift_type_delete", args=[shift.pk]))
        self.assertRedirects(response, reverse("scheduling:shift_type_list"))
        self.assertEqual(ShiftType.objects.count(), 0)

    def test_used_shift_type_cannot_be_deleted(self):
        shift = self.make_shift()
        user = User.objects.create_user(
            phone="09120000009", password=PASSWORD, organization=self.org
        )
        employee = EmployeeProfile.objects.create(organization=self.org, user=user)
        schedule = Schedule.objects.create(
            organization=self.org, start_date=date(2026, 11, 14), end_date=date(2026, 11, 20)
        )
        ShiftAssignment.objects.create(
            organization=self.org, schedule=schedule, employee=employee,
            shift_type=shift, date=date(2026, 11, 14),
        )
        response = self.client.post(reverse("scheduling:shift_type_delete", args=[shift.pk]))
        self.assertRedirects(response, reverse("scheduling:shift_type_list"))
        self.assertTrue(ShiftType.objects.filter(pk=shift.pk).exists())


class SidebarTests(ViewTestCase):
    def test_sidebar_is_shown_to_managers_only(self):
        skills_url = reverse("scheduling:skill_list")
        self.assertContains(self.client.get(reverse("dashboard")), skills_url)
        self.client.force_login(self.staff)
        self.assertNotContains(self.client.get(reverse("dashboard")), skills_url)