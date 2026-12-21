"""Month boundaries in the Jalali or the Gregorian calendar."""

from datetime import timedelta

from . import jalali


def month_span(anchor, use_jalali):
    """(first, last, previous_start, next_start) around the month of `anchor`.

    first and last are the first and last day of the month; previous_start
    and next_start are the first days of the neighbouring months.
    """
    if use_jalali:
        first, last = jalali.month_bounds(anchor)
        previous_start = jalali.previous_month_start(anchor)
    else:
        first = anchor.replace(day=1)
        last = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        previous_start = (first - timedelta(days=1)).replace(day=1)
    return first, last, previous_start, last + timedelta(days=1)
