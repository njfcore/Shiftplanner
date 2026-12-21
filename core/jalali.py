"""Jalali (Persian) calendar conversion, with no dependencies.

Dates are stored as Gregorian everywhere; these helpers only convert for
display and input. The leap rule is the 33-year cycle, which matches the
official calendar for the 1400s.
"""

from datetime import date, timedelta

MONTH_NAMES = (
    "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
    "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند",
)
# Saturday first, like the Iranian week.
WEEKDAY_NAMES = ("شنبه", "یکشنبه", "دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه")
WEEKDAY_SHORT = ("ش", "ی", "د", "س", "چ", "پ", "ج")

_G_DAYS_BEFORE_MONTH = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)


def to_jalali(day):
    """(year, month, day) of the Jalali date for a Gregorian date."""
    gy, gm, gd = day.year, day.month, day.day
    gy2 = gy + 1 if gm > 2 else gy
    days = (
        355666
        + 365 * gy
        + (gy2 + 3) // 4
        - (gy2 + 99) // 100
        + (gy2 + 399) // 400
        + gd
        + _G_DAYS_BEFORE_MONTH[gm - 1]
    )
    jy = -1595 + 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + days // 31
        jd = 1 + days % 31
    else:
        jm = 7 + (days - 186) // 30
        jd = 1 + (days - 186) % 30
    return jy, jm, jd


def to_gregorian(jy, jm, jd):
    """The Gregorian date for a Jalali (year, month, day)."""
    jy += 1595
    days = -355668 + 365 * jy + (jy // 33) * 8 + ((jy % 33) + 3) // 4 + jd
    if jm < 7:
        days += (jm - 1) * 31
    else:
        days += (jm - 7) * 30 + 186
    gy = 400 * (days // 146097)
    days %= 146097
    if days > 36524:
        days -= 1
        gy += 100 * (days // 36524)
        days %= 36524
        if days >= 365:
            days += 1
    gy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        gy += (days - 1) // 365
        days = (days - 1) % 365
    gd = days + 1
    leap = (gy % 4 == 0 and gy % 100 != 0) or gy % 400 == 0
    month_days = (0, 31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    gm = 0
    while gm < 13 and gd > month_days[gm]:
        gd -= month_days[gm]
        gm += 1
    return date(gy, gm, gd)


def is_leap(jy):
    """Whether a Jalali year has 366 days."""
    return (to_gregorian(jy + 1, 1, 1) - to_gregorian(jy, 1, 1)).days == 366


def month_length(jy, jm):
    if jm <= 6:
        return 31
    if jm <= 11:
        return 30
    return 30 if is_leap(jy) else 29


def is_valid(jy, jm, jd):
    return 1 <= jm <= 12 and 1 <= jd <= month_length(jy, jm)


def month_bounds(day):
    """First and last Gregorian date of the Jalali month containing `day`."""
    jy, jm, _jd = to_jalali(day)
    return to_gregorian(jy, jm, 1), to_gregorian(jy, jm, month_length(jy, jm))


def previous_month_start(day):
    first, _last = month_bounds(day)
    return month_bounds(first - timedelta(days=1))[0]


def next_month_start(day):
    _first, last = month_bounds(day)
    return last + timedelta(days=1)


def weekday_index(day):
    """0 for Saturday ... 6 for Friday."""
    return (day.weekday() + 2) % 7