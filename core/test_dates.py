from datetime import date, datetime

from django import forms
from django.template import Context, Template
from django.test import SimpleTestCase
from django.utils import translation

from .dates import format_date
from .forms import JalaliDateField, JalaliDateInput, parse_jalali_input

# Persian text is written as escapes so that the file survives any editor.
DEY = "\u062f\u06cc"  # month 10
AZAR = "\u0622\u0630\u0631"  # month 9
TUE_SHORT = "\u0633"  # short name of Tuesday
DIGITS_1405_09_07 = "\u06f1\u06f4\u06f0\u06f5/\u06f0\u06f9/\u06f0\u06f7"

YALDA_NEXT_DAY = date(2026, 12, 22)  # 1 Dey 1405, a Tuesday


def render(source, **context):
    return Template(source).render(Context(context))


class FormatDateTests(SimpleTestCase):
    def test_jalali_when_persian_is_active(self):
        with translation.override("fa"):
            self.assertEqual(format_date(YALDA_NEXT_DAY, "Y-m-d"), "1405-10-01")
            self.assertEqual(format_date(YALDA_NEXT_DAY, "Y/n/j"), "1405/10/1")
            self.assertEqual(format_date(YALDA_NEXT_DAY, "y"), "05")
            self.assertEqual(format_date(YALDA_NEXT_DAY, "F"), DEY)
            self.assertEqual(format_date(YALDA_NEXT_DAY, "D"), TUE_SHORT)

    def test_default_format_is_day_month_name_year(self):
        with translation.override("fa"):
            self.assertEqual(format_date(YALDA_NEXT_DAY), f"1 {DEY} 1405")

    def test_literals_and_escapes(self):
        with translation.override("fa"):
            self.assertEqual(format_date(YALDA_NEXT_DAY, "j F, Y"), f"1 {DEY}, 1405")
            self.assertEqual(format_date(YALDA_NEXT_DAY, r"\Y Y"), "Y 1405")

    def test_datetimes_keep_their_time(self):
        value = datetime(2026, 12, 22, 15, 30)
        with translation.override("fa"):
            self.assertEqual(format_date(value, "Y/m/d H:i"), "1405/10/01 15:30")

    def test_a_plain_date_has_no_time_to_show(self):
        with translation.override("fa"):
            self.assertEqual(format_date(YALDA_NEXT_DAY, "Y H:i"), "1405 :")

    def test_empty_and_invalid_values(self):
        with translation.override("fa"):
            self.assertEqual(format_date(None, "Y"), "")
            self.assertEqual(format_date("", "Y"), "")
            self.assertEqual(format_date("not a date", "Y"), "")

    def test_gregorian_for_other_languages(self):
        with translation.override("en"):
            self.assertEqual(format_date(YALDA_NEXT_DAY, "Y-m-d"), "2026-12-22")
            self.assertEqual(format_date(YALDA_NEXT_DAY, "j F Y"), "22 December 2026")
            self.assertEqual(format_date(None, "Y"), "")


class TemplateFilterTests(SimpleTestCase):
    def test_the_date_filter_follows_the_language_without_loading_anything(self):
        with translation.override("fa"):
            self.assertEqual(render("{{ d|date:'Y-m-d' }}", d=YALDA_NEXT_DAY), "1405-10-01")
            self.assertEqual(render("{{ d|date }}", d=YALDA_NEXT_DAY), f"1 {DEY} 1405")
        with translation.override("en"):
            self.assertEqual(render("{{ d|date:'Y-m-d' }}", d=YALDA_NEXT_DAY), "2026-12-22")

    def test_the_time_filter_is_untouched(self):
        with translation.override("fa"):
            self.assertEqual(render("{{ t|time:'H:i' }}", t=datetime(2026, 1, 1, 9, 5)), "09:05")

    def test_isodate_is_always_iso(self):
        for language in ("fa", "en"):
            with translation.override(language):
                self.assertEqual(render("{{ d|isodate }}", d=YALDA_NEXT_DAY), "2026-12-22")
                self.assertEqual(
                    render("{{ d|isodate }}", d=datetime(2026, 12, 22, 23, 59)), "2026-12-22"
                )
                self.assertEqual(render("{{ d|isodate }}", d=None), "")


class ParseTests(SimpleTestCase):
    def test_jalali_text(self):
        expected = date(2026, 11, 28)
        for text in ("1405/09/07", "1405-9-7", "1405.09.07", " 1405 / 09 / 07 ", DIGITS_1405_09_07):
            with self.subTest(text=text):
                self.assertEqual(parse_jalali_input(text), expected)

    def test_gregorian_text_with_a_large_year(self):
        self.assertEqual(parse_jalali_input("2026-11-28"), date(2026, 11, 28))

    def test_invalid_text(self):
        for text in ("1405/13/01", "1405/12/30", "1405/07/31", "1405/09", "abc", "1405/09/07/1",
                     "1100/01/01", "2026/02/30", ""):
            with self.subTest(text=text):
                self.assertIsNone(parse_jalali_input(text))


class DemoForm(forms.Form):
    when = JalaliDateField()


class FieldAndWidgetTests(SimpleTestCase):
    def test_persian_field_reads_jalali(self):
        with translation.override("fa"):
            form = DemoForm({"when": "1405/09/07"})
            self.assertTrue(form.is_valid(), form.errors)
            self.assertEqual(form.cleaned_data["when"], date(2026, 11, 28))

    def test_persian_field_also_accepts_a_gregorian_iso_date(self):
        with translation.override("fa"):
            form = DemoForm({"when": "2026-11-28"})
            self.assertTrue(form.is_valid(), form.errors)
            self.assertEqual(form.cleaned_data["when"], date(2026, 11, 28))

    def test_persian_field_rejects_impossible_dates(self):
        with translation.override("fa"):
            for text in ("1405/12/30", "1405/13/01", "nonsense"):
                form = DemoForm({"when": text})
                self.assertFalse(form.is_valid(), text)
                self.assertIn("when", form.errors)

    def test_required_field_still_reports_empty_values(self):
        with translation.override("fa"):
            self.assertIn("when", DemoForm({"when": ""}).errors)

    def test_english_field_reads_iso_and_rejects_jalali(self):
        with translation.override("en"):
            good = DemoForm({"when": "2026-11-28"})
            self.assertTrue(good.is_valid(), good.errors)
            self.assertEqual(good.cleaned_data["when"], date(2026, 11, 28))
            self.assertFalse(DemoForm({"when": "1405/09/07"}).is_valid())

    def test_persian_widget_shows_a_jalali_text_box(self):
        with translation.override("fa"):
            html = DemoForm(initial={"when": date(2026, 11, 28)}).as_p()
        self.assertIn('value="1405/09/07"', html)
        self.assertIn('type="text"', html)
        self.assertIn('inputmode="numeric"', html)
        self.assertIn('dir="ltr"', html)
        self.assertIn("placeholder=", html)
        self.assertNotIn('type="date"', html)

    def test_english_widget_is_a_date_picker(self):
        with translation.override("en"):
            html = DemoForm(initial={"when": date(2026, 11, 28)}).as_p()
        self.assertIn('type="date"', html)
        self.assertIn('value="2026-11-28"', html)

    def test_wrong_input_is_shown_again_exactly_as_typed(self):
        with translation.override("fa"):
            html = DemoForm({"when": "1405/12/30"}).as_p()
        self.assertIn('value="1405/12/30"', html)

    def test_datetime_initial_values_are_shown_as_dates(self):
        with translation.override("fa"):
            html = DemoForm(initial={"when": datetime(2026, 11, 28, 10, 0)}).as_p()
        self.assertIn('value="1405/09/07"', html)

    def test_the_widget_can_be_used_on_its_own(self):
        with translation.override("fa"):
            self.assertIn('value="1405/09/07"', JalaliDateInput().render("d", date(2026, 11, 28)))
