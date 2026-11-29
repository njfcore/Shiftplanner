from django import forms
from django.utils.translation import gettext_lazy as _

from organizations.forms import TenantModelForm

from .models import ShiftType, Skill


class SkillForm(TenantModelForm):
    class Meta:
        model = Skill
        fields = ["name"]


class ShiftTypeForm(TenantModelForm):
    class Meta:
        model = ShiftType
        fields = ["name", "start_time", "end_time", "is_night"]
        widgets = {
            "start_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "end_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
        }

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start_time")
        end = cleaned.get("end_time")
        if start is not None and end is not None and start == end:
            self.add_error("end_time", _("End time must differ from the start time."))
        return cleaned