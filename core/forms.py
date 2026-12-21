import re
from datetime import date, datetime

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from . import jalali
from .dates import format_date, is_jalali

# Persian and Arabic-Indic digits to ASCII.
_DIGITS = {}
for _i in range(10):
    _DIGITS[0x06F0 + _i] = str(_i)
    _DIGITS[0x0660 + _i] = str(_i)

# In Persian mode a year from 1700 up is read as Gregorian, so a pasted
# ISO date still works. Jalali years are about 1300 to 1500.
GREGORIAN_FROM_YEAR = 1700
JALALI_MIN_YEAR = 1200


def parse_jalali_input(text):
    """The Gregorian date for text typed in Jalali (1405/09/07), or None."""
    cleaned = text.strip().translate(_DIGITS)
    parts = re.split(r"[/\-.\s]+", cleaned)
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        return None
    year, month, day = (int(part) for part in parts)
    try:
        if year >= GREGORIAN_FROM_YEAR:
            return date(year, month, day)
        if year >= JALALI_MIN_YEAR and jalali.is_valid(year, month, day):
            return jalali.to_gregorian(year, month, day)
    except (ValueError, OverflowError):
        return None
    return None


class JalaliDateInput(forms.DateInput):
    """A date input that shows Jalali text in Persian and a date picker otherwise."""

    input_type = "date"

    def format_value(self, value):
        if isinstance(value, datetime):
            value = value.date()
        if isinstance(value, date):
            return format_date(value, "Y/m/d") if is_jalali() else value.isoformat()
        return value  # text being shown again after an error, or None

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        if is_jalali():
            widget = context["widget"]
            widget["type"] = "text"
            widget["attrs"].update(
                {
                    "placeholder": format_date(timezone.localdate(), "Y/m/d"),
                    "inputmode": "numeric",
                    "autocomplete": "off",
                    "dir": "ltr",
                }
            )
        return context


class JalaliDateField(forms.DateField):
    """A date field that reads Jalali dates when Persian is the active language."""

    widget = JalaliDateInput

    def to_python(self, value):
        if is_jalali() and isinstance(value, str) and value.strip():
            parsed = parse_jalali_input(value)
            if parsed is None:
                raise ValidationError(self.error_messages["invalid"], code="invalid")
            return parsed
        return super().to_python(value)
