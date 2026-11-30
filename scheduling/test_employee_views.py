from django.urls import reverse

from accounts.models import User

from .models import EmployeeProfile, Skill
from .test_views import PASSWORD, ViewTestCase

NEW_PASSWORD = "Another-pass-456"
PERSIAN_PHONE = "\u06f0\u06f9\u06f1\u06f3\u06f0\u06f0\u06f0\u06f0\u06f0\u06f1\u06f0"  # 09130000010


def make_profile(org, phone, first_name="Ali", role=User.Role.EMPLOYEE, **kwargs):
    user = User.objects.create_user(
        phone=phone, password=PASSWORD, organization=org,
        role=role, first_name=first_name, last_name="Test",
    )
    return EmployeeProfile.objects.create(organization=org, user=user, **kwargs)


def employee_data(**extra):
    data = {
        "first_name": "Sara", "last_name": "Ahmadi", "phone": "09130000010",
        "role": User.Role.EMPLOYEE.value,
        "password1": NEW_PASSWORD, "password2": NEW_PASSWORD,
        "max_weekly_hours": 44, "is_active": "on",
    }
    data.update(extra)
    return data


class EmployeeListTests(ViewTestCase):
    def test_list_shows_only_own_employees(self):
        make_profile(self.org, "09130000001", first_name="Mine")
        make_profile(self.other, "09130000002", first_name="Foreign")
        response = self.client.get(reverse("scheduling:employee_list"))
        self.assertContains(response, "Mine")
        self.assertNotContains(response, "Foreign")

    def test_employees_are_forbidden(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("scheduling:employee_list"))
        self.assertEqual(response.status_code, 403)


class EmployeeCreateTests(ViewTestCase):
    def post(self, **extra):
        return self.client.post(reverse("scheduling:employee_create"), employee_data(**extra))

    def exists(self):
        return User.objects.filter(phone="09130000010").exists()

    def test_creates_user_and_profile(self):
        cashier = Skill.objects.create(organization=self.org, name="Cashier")
        response = self.post(phone=PERSIAN_PHONE, skills=[cashier.pk], max_monthly_hours=150)
        self.assertRedirects(response, reverse("scheduling:employee_list"))
        user = User.objects.get(phone="09130000010")
        self.assertEqual(user.organization, self.org)
        self.assertEqual(user.role, User.Role.EMPLOYEE)
        self.assertTrue(user.check_password(NEW_PASSWORD))
        profile = user.employee_profile
        self.assertEqual(profile.organization, self.org)
        self.assertEqual(list(profile.skills.all()), [cashier])
        self.assertEqual(profile.max_monthly_hours, 150)

    def test_password_is_required(self):
        response = self.post(password1="", password2="")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.exists())

    def test_mismatched_passwords_are_rejected(self):
        response = self.post(password2="Different-pass-789")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.exists())

    def test_duplicate_phone_is_rejected_even_across_organizations(self):
        make_profile(self.other, "09130000010")
        response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.filter(phone="09130000010").count(), 1)

    def test_invalid_phone_is_rejected(self):
        response = self.post(phone="12345")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(EmployeeProfile.objects.count(), 0)

    def test_owner_role_cannot_be_assigned(self):
        response = self.post(role="owner")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.exists())

    def test_skills_of_other_organizations_are_rejected(self):
        foreign = Skill.objects.create(organization=self.other, name="Surgeon")
        response = self.post(skills=[foreign.pk])
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.exists())


class EmployeeUpdateTests(ViewTestCase):
    def setUp(self):
        super().setUp()
        self.profile = make_profile(self.org, "09130000020")
        self.url = reverse("scheduling:employee_update", args=[self.profile.pk])

    def edit_data(self, **extra):
        data = employee_data(phone="09130000020", password1="", password2="")
        data.update(extra)
        return data

    def current_user(self):
        return User.objects.get(pk=self.profile.user_id)

    def test_update_changes_user_and_profile_but_keeps_password(self):
        skill = Skill.objects.create(organization=self.org, name="Cashier")
        response = self.client.post(
            self.url,
            self.edit_data(
                first_name="Neda", role=User.Role.PART_TIME.value, skills=[skill.pk],
                max_weekly_hours=20, max_monthly_hours=80,
            ),
        )
        self.assertRedirects(response, reverse("scheduling:employee_list"))
        user = self.current_user()
        self.assertEqual(user.first_name, "Neda")
        self.assertEqual(user.role, User.Role.PART_TIME)
        self.assertTrue(user.check_password(PASSWORD))
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.max_weekly_hours, 20)
        self.assertEqual(self.profile.max_monthly_hours, 80)
        self.assertEqual(list(self.profile.skills.all()), [skill])

    def test_new_password_is_applied(self):
        self.client.post(
            self.url, self.edit_data(password1=NEW_PASSWORD, password2=NEW_PASSWORD)
        )
        self.assertTrue(self.current_user().check_password(NEW_PASSWORD))

    def test_deactivating_disables_the_profile_and_the_login(self):
        data = self.edit_data()
        del data["is_active"]
        self.client.post(self.url, data)
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.is_active)
        self.assertFalse(self.current_user().is_active)

    def test_cannot_deactivate_own_account(self):
        manager = make_profile(self.org, "09130000030", role=User.Role.BRANCH_MANAGER)
        self.client.force_login(manager.user)
        data = employee_data(
            phone="09130000030", role=User.Role.BRANCH_MANAGER.value,
            password1="", password2="",
        )
        del data["is_active"]
        response = self.client.post(
            reverse("scheduling:employee_update", args=[manager.pk]), data
        )
        self.assertEqual(response.status_code, 200)
        manager.refresh_from_db()
        self.assertTrue(manager.is_active)

    def test_phone_of_another_user_is_rejected(self):
        make_profile(self.org, "09130000050")
        response = self.client.post(self.url, self.edit_data(phone="09130000050"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.current_user().phone, "09130000020")

    def test_other_organizations_employee_is_not_reachable(self):
        foreign = make_profile(self.other, "09130000040")
        url = reverse("scheduling:employee_update", args=[foreign.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, self.edit_data()).status_code, 404)
        