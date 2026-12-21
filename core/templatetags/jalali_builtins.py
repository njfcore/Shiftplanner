"""Template builtins: the date filter follows the active calendar.

Registered through TEMPLATES OPTIONS "builtins", so every template gets it
without {% load %}. English pages keep Django's own behavior.
"""

from datetime import date, datetime

from django import template
from django.template import defaultfilters

from core import dates

register = template.Library()


@register.filter("date", expects_localtime=True, is_safe=False)
def date_filter(value, arg=None):
    if not dates.is_jalali():
        return defaultfilters.date(value, arg)
    return dates.format_date(value, arg)


@register.filter(expects_localtime=True, is_safe=False)
def isodate(value):
    """The ISO form (2026-11-14), for URLs and machine-readable values."""
    if isinstance(value, datetime):
        value = value.date()
    return value.isoformat() if isinstance(value, date) else ""
