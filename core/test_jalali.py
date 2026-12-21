from datetime import date, timedelta

from django.test import SimpleTestCase

from . import jalali

ANCHORS = [
    (date(2026, 3, 21), (1405, 1, 1)),    # Nowruz 1405
    (date(2025, 3, 21), (1404, 1, 1)),
    (date(2024, 3, 20), (1403, 1, 1)),    # after a leap year
    (date(2023, 3, 21), (1402, 1, 1)),
    (date(1979, 2, 11), (1357, 11, 22)),  # 22 Bahman 1357
    (date(2026, 11, 14), (1405, 8, 23)),
    (date(2026, 11, 22), (1405, 9, 1)),
    (date(2026, 12, 21), (1405, 9, 30)),  # Yalda night
    (date(2026, 12, 22), (1405, 10, 1)),
    (date(2027, 1, 19), (1405, 10, 29)),
    (date(2027, 3, 21), (1406, 1, 1)),
]


class ConversionTests(SimpleTestCase):
    def test_known_dates(self):
        for gregorian, expected in ANCHORS:
            with self.subTest(gregorian=gregorian):
                self.assertEqual(jalali.to_jalali(gregorian), expected)
                self.assertEqual(jalali.to_gregorian(*expected), gregorian)

    def test_every_day_round_trips(self):
        day = date(2000, 1, 1)
        while day <= date(2045, 12, 31):
            self.assertEqual(jalali.to_gregorian(*jalali.to_jalali(day)), day)
            day += timedelta(days=1)

    def test_leap_years(self):
        for year in (1399, 1403, 1408):
            self.assertTrue(jalali.is_leap(year), year)
        for year in (1404, 1405, 1406, 1407):
            self.assertFalse(jalali.is_leap(year), year)

    def test_month_lengths(self):
        self.assertEqual([jalali.month_length(1405, m) for m in range(1, 7)], [31] * 6)
        self.assertEqual([jalali.month_length(1405, m) for m in range(7, 12)], [30] * 5)
        self.assertEqual(jalali.month_length(1405, 12), 29)
        self.assertEqual(jalali.month_length(1403, 12), 30)

    def test_year_lengths_match_the_calendar(self):
        for year in range(1400, 1420):
            days = (jalali.to_gregorian(year + 1, 1, 1) - jalali.to_gregorian(year, 1, 1)).days
            total = sum(jalali.month_length(year, m) for m in range(1, 13))
            self.assertEqual(days, total, year)

    def test_validity(self):
        self.assertTrue(jalali.is_valid(1403, 12, 30))
        self.assertFalse(jalali.is_valid(1405, 12, 30))
        self.assertFalse(jalali.is_valid(1405, 13, 1))
        self.assertFalse(jalali.is_valid(1405, 7, 31))
        self.assertFalse(jalali.is_valid(1405, 1, 0))


class MonthTests(SimpleTestCase):
    def test_month_bounds(self):
        first, last = jalali.month_bounds(date(2026, 12, 7))  # 16 Azar 1405
        self.assertEqual((first, last), (date(2026, 11, 22), date(2026, 12, 21)))

    def test_bounds_of_the_first_and_last_day(self):
        self.assertEqual(jalali.month_bounds(date(2026, 11, 22))[0], date(2026, 11, 22))
        self.assertEqual(jalali.month_bounds(date(2026, 12, 21))[1], date(2026, 12, 21))

    def test_neighbouring_months(self):
        self.assertEqual(jalali.previous_month_start(date(2026, 12, 7)), date(2026, 10, 23))
        self.assertEqual(jalali.next_month_start(date(2026, 12, 7)), date(2026, 12, 22))

    def test_year_boundaries(self):
        self.assertEqual(jalali.next_month_start(date(2027, 3, 1)), date(2027, 3, 21))  # Esfand 1405
        # 5 Farvardin 1405: the previous month is Esfand 1404, which has 29 days.
        self.assertEqual(jalali.previous_month_start(date(2026, 3, 25)), date(2026, 2, 20))


class WeekdayTests(SimpleTestCase):
    def test_week_starts_on_saturday(self):
        self.assertEqual(jalali.weekday_index(date(2026, 11, 14)), 0)  # Saturday
        self.assertEqual(jalali.weekday_index(date(2026, 11, 20)), 6)  # Friday
        self.assertEqual(jalali.weekday_index(date(2026, 12, 22)), 3)  # Tuesday

    def test_names(self):
        self.assertEqual(len(jalali.MONTH_NAMES), 12)
        self.assertEqual(len(jalali.WEEKDAY_NAMES), 7)
        self.assertEqual(len(jalali.WEEKDAY_SHORT), 7)
