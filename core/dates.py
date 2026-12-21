"""Date formatting that follows the active language.

With Persian (fa) active, dates are shown in the Jalali calendar. With any
other language they are shown by Django as usual. Storage is always Gregorian.
"""

from datetime import date, datetime

from django.template.defaultfilters import date as django_date_filter
from django.utils import translation
from django.utils.dateformat import format as django_format

from . import jalali

# Format characters Django understands. Those handled for Jalali dates below
# are computed here; the rest (times) are passed to Django for datetimes.
DJANGO_CHARS = set("aAbBcdDeEfFgGhHiIjlLmMnNoOPrsStTUuwWyYzZ")


def is_jalali():
    return (translation.get_language() or "").startswith("fa")


def format_date(value, fmt=None):
    """Format a date or datetime like Django's date filter, in the active calendar."""
    if value in (None, ""):
        return ""
    if not is_jalali():
        return django_date_filter(value, fmt)
    day = value.date() if isinstance(value, datetime) else value
    if not isinstance(day, date):
        return ""
    jy, jm, jd = jalali.to_jalali(day)
    weekday = jalali.weekday_index(day)
    pieces = {
        "d": f"{jd:02d}",
        "j": str(jd),
        "m": f"{jm:02d}",
        "n": str(jm),
        "F": jalali.MONTH_NAMES[jm - 1],
        "M": jalali.MONTH_NAMES[jm - 1],
        "y": f"{jy % 100:02d}",
        "Y": str(jy),
        "D": jalali.WEEKDAY_SHORT[weekday],
        "l": jalali.WEEKDAY_NAMES[weekday],
    }
    out = []
    escaped = False
    for char in fmt or "j F Y":
        if escaped:
            out.append(char)
            escaped = False
        elif char == "\\":
            escaped = True
        elif char in pieces:
            out.append(pieces[char])
        elif char in DJANGO_CHARS:
            # Time characters; a plain date has no time to show.
            out.append(django_format(value, char) if isinstance(value, datetime) else "")
        else:
            out.append(char)
    return "".join(out)
