from datetime import time

from django.urls import reverse

from .models import ShiftRequirement, ShiftType, Skill, SkillRequirement, Weekday
from .test_views import ViewTestCase

SAT = Weekday.SATURDAY.value
SUN = Weekday.SUNDAY.value


class RequirementViewTests(ViewTestCase):
    def setUp(self):
        super().setUp()
        self.shift = ShiftType.objects.create(
            organization=self.org, name="Morning",
            start_time=time(8, 0), end_time=time(16, 0),
        )
        self.cashier = Skill.objects.create(organization=self.org, name="Cashier")
        self.barista = Skill.objects.create(organization=self.org, name="Barista")
        self.url = reverse("scheduling:requirement_edit", args=[self.shift.pk])
        self.overview = reverse("scheduling:requirement_overview")

    def requirement(self, weekday=SAT, count=2, minimums=None):
        requirement = ShiftRequirement.objects.create(
            organization=self.org, shift_type=self.shift,
            weekday=weekday, required_count=count,
        )
        for skill, minimum in (minimums or {}).items():
            SkillRequirement.objects.create(
                requirement=requirement, skill=skill, min_count=minimum
            )
        return requirement

    def test_overview_shows_own_shifts_and_counts(self):
        self.requirement(count=3)
        ShiftType.objects.create(
            organization=self.other, name="Foreign shift",
            start_time=time(8, 0), end_time=time(16, 0),
        )
        response = self.client.get(self.overview)
        self.assertContains(response, "Morning")
        self.assertContains(response, "<strong>3</strong>")
        self.assertNotContains(response, "Foreign shift")

    def test_edit_page_shows_own_skills_and_current_values(self):
        self.requirement(count=3)
        Skill.objects.create(organization=self.other, name="Surgeon")
        response = self.client.get(self.url)
        self.assertContains(response, "Cashier")
        self.assertContains(response, 'value="3"')
        self.assertNotContains(response, "Surgeon")

    def test_save_creates_requirements_and_skill_minimums(self):
        response = self.client.post(
            self.url,
            {"count_5": 2, f"skill_5_{self.cashier.pk}": 1, "count_6": 3},
        )
        self.assertRedirects(response, self.overview)
        self.assertEqual(ShiftRequirement.objects.count(), 2)
        saturday = ShiftRequirement.objects.get(weekday=SAT)
        self.assertEqual(saturday.organization, self.org)
        self.assertEqual(saturday.required_count, 2)
        self.assertEqual(
            [(i.skill, i.min_count) for i in saturday.skill_requirements.all()],
            [(self.cashier, 1)],
        )
        self.assertEqual(ShiftRequirement.objects.get(weekday=SUN).required_count, 3)

    def test_save_updates_the_existing_row(self):
        existing = self.requirement(count=2)
        self.client.post(self.url, {"count_5": 4})
        existing.refresh_from_db()
        self.assertEqual(existing.required_count, 4)
        self.assertEqual(ShiftRequirement.objects.count(), 1)

    def test_blank_count_removes_the_requirement(self):
        self.requirement(count=2, minimums={self.cashier: 1})
        self.client.post(self.url, {})
        self.assertEqual(ShiftRequirement.objects.count(), 0)
        self.assertEqual(SkillRequirement.objects.count(), 0)

    def test_blank_skill_minimum_removes_only_that_skill(self):
        requirement = self.requirement(count=2, minimums={self.cashier: 1, self.barista: 1})
        self.client.post(self.url, {"count_5": 2, f"skill_5_{self.cashier.pk}": 1})
        self.assertEqual(
            [i.skill for i in requirement.skill_requirements.all()], [self.cashier]
        )

    def test_skill_minimum_above_staff_count_is_rejected(self):
        response = self.client.post(
            self.url, {"count_5": 1, f"skill_5_{self.cashier.pk}": 2}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(ShiftRequirement.objects.count(), 0)

    def test_other_organizations_shift_type_is_not_reachable(self):
        foreign = ShiftType.objects.create(
            organization=self.other, name="Foreign shift",
            start_time=time(8, 0), end_time=time(16, 0),
        )
        url = reverse("scheduling:requirement_edit", args=[foreign.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {"count_5": 2}).status_code, 404)
        self.assertEqual(ShiftRequirement.objects.count(), 0)

    def test_employees_are_forbidden(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.overview).status_code, 403)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        