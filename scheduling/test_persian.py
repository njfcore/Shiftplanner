from datetime import date, time

from django.conf import settings
from django.test import SimpleTestCase
from django.urls import reverse
from django.utils import translation

from tools import i18n

from .models import LeaveRequest
from .solver import (
    Assignment,
    EmployeeInfo,
    Problem,
    Requirement,
    ShiftInfo,
    check_assignments,
    solve,
)
from .test_employee_views import make_profile
from .test_views import ViewTestCase

SAT = date(2026, 11, 14)
MORNING = ShiftInfo(1, "Morning", time(8, 0), time(16, 0))


class EncodingGuardTests(SimpleTestCase):
    def test_this_file_is_saved_as_utf8(self):
        # An editor that saves as ANSI turns every Persian letter into "?".
        sample = "کارمندان"
        self.assertTrue(
            all(ord(char) > 127 for char in sample),
            "Save scheduling/test_persian.py with UTF-8 encoding.",
        )


class CatalogTests(SimpleTestCase):
    def test_every_message_is_translated(self):
        _header, existing = i18n.parse_po(i18n.PO_PATH)
        found = i18n.scan()
        missing = sorted(
            message.msgid
            for key, message in found.items()
            if not (key in existing and existing[key].translated)
        )
        self.assertEqual(missing, [], "Run: python tools/i18n.py update")

    def test_placeholders_match_in_every_translation(self):
        _header, existing = i18n.parse_po(i18n.PO_PATH)
        broken = [m.msgid for m in i18n.problems(existing.values())]
        self.assertEqual(broken, [])

    def test_compiled_catalog_is_up_to_date(self):
        header, existing = i18n.parse_po(i18n.PO_PATH)
        expected = i18n.build_mo(header, list(existing.values()))
        self.assertEqual(
            i18n.MO_PATH.read_bytes(), expected, "Run: python tools/i18n.py compile"
        )

    def test_locale_directory_is_configured(self):
        self.assertIn(settings.BASE_DIR / "locale", settings.LOCALE_PATHS)


class PersianInterfaceTests(ViewTestCase):
    def test_pages_are_persian_and_right_to_left(self):
        with translation.override("fa"):
            response = self.client.get(reverse("dashboard"))
        self.assertContains(response, 'lang="fa"')
        self.assertContains(response, 'dir="rtl"')

    def test_the_manager_sidebar_is_in_persian(self):
        with translation.override("fa"):
            response = self.client.get(reverse("dashboard"))
        self.assertContains(response, "کارمندان")
        self.assertNotContains(response, ">Employees<")

    def test_english_is_still_available(self):
        with translation.override("en"):
            response = self.client.get(reverse("dashboard"))
        self.assertContains(response, 'lang="en"')
        self.assertContains(response, ">Employees<")

    def test_login_page_is_persian(self):
        self.client.logout()
        with translation.override("fa"):
            response = self.client.get(reverse("accounts:login"))
        self.assertContains(response, "ورود")
        self.assertNotContains(response, ">Log in<")

    def test_flash_messages_are_translated(self):
        with translation.override("fa"):
            response = self.client.post(
                reverse("scheduling:skill_create"), {"name": "Cashier"}, follow=True
            )
        self.assertContains(response, "مهارت ایجاد شد.")

    def test_form_errors_are_translated(self):
        self.client.logout()
        data = {
            "organization_name": "Cafe", "first_name": "A", "last_name": "B",
            "phone": "09120000001", "password1": "Str0ng-pass-123",
            "password2": "Str0ng-pass-123",
        }
        with translation.override("fa"):
            response = self.client.post(reverse("accounts:signup"), data)
        self.assertContains(response, "از قبل وجود دارد")

    def test_plural_messages_are_translated(self):
        employee = make_profile(self.org, "09130000701")
        LeaveRequest.objects.create(
            organization=self.org, employee=employee,
            start_date=date(2026, 12, 20), end_date=date(2026, 12, 21),
        )
        with translation.override("fa"):
            response = self.client.get(reverse("scheduling:leave_list"))
        self.assertContains(response, "منتظر تصمیم شماست")


class PersianSolverMessageTests(SimpleTestCase):
    def test_rule_check_messages_are_translated(self):
        problem = Problem(
            [EmployeeInfo(1, "Ali")], [MORNING], [Requirement(SAT, 1, 1)],
            unavailable={(1, SAT, 1)},
        )
        with translation.override("fa"):
            violations = check_assignments(problem, [Assignment(1, SAT, 1)])
        self.assertIn("مرخصی", violations[0].message)
        self.assertNotIn("cannot work", violations[0].message)

    def test_shortage_reasons_are_translated(self):
        problem = Problem(
            [EmployeeInfo(1)], [MORNING], [Requirement(SAT, 1, 1)],
            unavailable={(1, SAT, 1)},
        )
        with translation.override("fa"):
            solution = solve(problem)
        self.assertIn("هیچ کارمندی در دسترس نیست", solution.shortages[0].reason)