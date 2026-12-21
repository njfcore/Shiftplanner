from datetime import date

from django.test import SimpleTestCase

from .calendars import month_span


class MonthSpanTests(SimpleTestCase):
    def test_gregorian_month(self):
        first, last, previous_start, next_start = month_span(date(2026, 11, 14), False)
        self.assertEqual(first, date(2026, 11, 1))
        self.assertEqual(last, date(2026, 11, 30))
        self.assertEqual(previous_start, date(2026, 10, 1))
        self.assertEqual(next_start, date(2026, 12, 1))

    def test_gregorian_year_ends(self):
        self.assertEqual(month_span(date(2026, 12, 15), False)[3], date(2027, 1, 1))
        self.assertEqual(month_span(date(2027, 1, 15), False)[2], date(2026, 12, 1))

    def test_jalali_month(self):
        first, last, previous_start, next_start = month_span(date(2026, 12, 7), True)
        self.assertEqual((first, last), (date(2026, 11, 22), date(2026, 12, 21)))  # Azar 1405
        self.assertEqual(previous_start, date(2026, 10, 23))  # Aban
        self.assertEqual(next_start, date(2026, 12, 22))  # Dey

    def test_jalali_new_year(self):
        # Esfand 1405 ends on 20 March 2027, Farvardin 1406 starts on the 21st.
        _first, last, _previous, next_start = month_span(date(2027, 3, 10), True)
        self.assertEqual(last, date(2027, 3, 20))
        self.assertEqual(next_start, date(2027, 3, 21))
        self.assertEqual(month_span(date(2027, 3, 25), True)[2], date(2027, 2, 20))
