from django import forms
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from accounts.models import User
from accounts.phone import normalize_phone, validate_phone
from organizations.forms import TenantModelForm

from .models import (
    Availability,
    EmployeeProfile,
    Holiday,
    LeaveRequest,
    Schedule,
    ShiftRequirement,
    ShiftType,
    Skill,
    SkillRequirement,
    Weekday,
)

# The owner role is created by sign-up only.
STAFF_ROLE_CHOICES = [
    (value, label) for value, label in User.Role.choices if value != User.Role.OWNER
]

MAX_SCHEDULE_DAYS = 62
MAX_LEAVE_DAYS = 60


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


class EmployeeForm(TenantModelForm):
    """Creates or edits an employee: the login user and the scheduling profile."""

    first_name = forms.CharField(label=_("First name"), max_length=150)
    last_name = forms.CharField(label=_("Last name"), max_length=150)
    phone = forms.CharField(label=_("Phone number"), max_length=20)
    role = forms.ChoiceField(label=_("Role"), choices=STAFF_ROLE_CHOICES)
    password1 = forms.CharField(
        label=_("Password"), widget=forms.PasswordInput(render_value=False), required=False
    )
    password2 = forms.CharField(
        label=_("Password confirmation"),
        widget=forms.PasswordInput(render_value=False),
        required=False,
    )

    field_order = [
        "first_name", "last_name", "phone", "role", "password1", "password2",
        "skills", "max_weekly_hours", "max_monthly_hours", "is_active",
    ]

    class Meta:
        model = EmployeeProfile
        fields = ["skills", "max_weekly_hours", "max_monthly_hours", "is_active"]
        widgets = {"skills": forms.CheckboxSelectMultiple}

    def __init__(self, *args, acting_user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.acting_user = acting_user
        self.is_create = self.instance.pk is None
        if not self.is_create:
            user = self.instance.user
            self.fields["first_name"].initial = user.first_name
            self.fields["last_name"].initial = user.last_name
            self.fields["phone"].initial = user.phone
            self.fields["role"].initial = user.role
            self.fields["password1"].label = _("New password (leave blank to keep the current one)")

    def clean_phone(self):
        phone = normalize_phone(self.cleaned_data["phone"])
        validate_phone(phone)
        duplicates = User.objects.filter(phone=phone)
        if self.instance.user_id:
            duplicates = duplicates.exclude(pk=self.instance.user_id)
        if duplicates.exists():
            raise ValidationError(_("An account with this phone number already exists."))
        return phone

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get("password1")
        p2 = cleaned.get("password2")
        if self.is_create and not p1:
            self.add_error("password1", _("A password is required."))
        elif p1 or p2:
            if p1 != p2:
                self.add_error("password2", _("The two passwords do not match."))
            else:
                try:
                    validate_password(p1)
                except ValidationError as error:
                    self.add_error("password1", error)
        if (
            self.acting_user is not None
            and not self.is_create
            and self.instance.user_id == self.acting_user.id
            and cleaned.get("is_active") is False
        ):
            self.add_error("is_active", _("You cannot deactivate your own account."))
        return cleaned

    @transaction.atomic
    def save(self, commit=True):
        data = self.cleaned_data
        profile = super().save(commit=False)
        user = profile.user if profile.user_id else User(organization=self.organization)
        user.first_name = data["first_name"]
        user.last_name = data["last_name"]
        user.phone = data["phone"]
        user.role = data["role"]
        user.is_active = data["is_active"]
        if data.get("password1"):
            user.set_password(data["password1"])
        user.save()
        profile.user = user
        if commit:
            profile.save()
            self.save_m2m()
        return profile


class ShiftRequirementsForm(forms.Form):
    """All seven weekdays of one shift type: staff needed and skill minimums.

    A blank or zero staff count means the shift is not needed that day.
    """

    def __init__(self, *args, shift_type, skills, **kwargs):
        super().__init__(*args, **kwargs)
        self.shift_type = shift_type
        self.skills = list(skills)
        existing = {
            requirement.weekday: requirement
            for requirement in ShiftRequirement.objects.for_organization(
                shift_type.organization
            )
            .filter(shift_type=shift_type)
            .prefetch_related("skill_requirements")
        }
        self._rows = []
        for weekday, label in Weekday.choices:
            requirement = existing.get(weekday)
            minimums = (
                {item.skill_id: item.min_count for item in requirement.skill_requirements.all()}
                if requirement
                else {}
            )
            count_name = f"count_{weekday}"
            self.fields[count_name] = forms.IntegerField(
                required=False, min_value=0, max_value=100,
                initial=requirement.required_count if requirement else None,
                widget=forms.NumberInput(attrs={"class": "num", "min": 0}),
            )
            skill_names = []
            for skill in self.skills:
                name = f"skill_{weekday}_{skill.id}"
                self.fields[name] = forms.IntegerField(
                    required=False, min_value=0, max_value=100,
                    initial=minimums.get(skill.id),
                    widget=forms.NumberInput(attrs={"class": "num", "min": 0}),
                )
                skill_names.append(name)
            self._rows.append((weekday, label, count_name, skill_names))

    def get_rows(self):
        """Rows for the template: a label, the count field and the skill fields."""
        return [
            {
                "label": label,
                "count": self[count_name],
                "skills": [self[name] for name in skill_names],
            }
            for _weekday, label, count_name, skill_names in self._rows
        ]

    def clean(self):
        cleaned = super().clean()
        for weekday, _label, count_name, skill_names in self._rows:
            count = cleaned.get(count_name) or 0
            for name in skill_names:
                minimum = cleaned.get(name) or 0
                if minimum > count:
                    self.add_error(name, _("Cannot exceed the total staff."))
        return cleaned

    @transaction.atomic
    def save(self):
        organization = self.shift_type.organization
        for weekday, _label, count_name, _skill_names in self._rows:
            count = self.cleaned_data.get(count_name) or 0
            if count == 0:
                ShiftRequirement.objects.filter(
                    organization=organization, shift_type=self.shift_type, weekday=weekday
                ).delete()
                continue
            requirement, _created = ShiftRequirement.objects.update_or_create(
                organization=organization,
                shift_type=self.shift_type,
                weekday=weekday,
                defaults={"required_count": count},
            )
            wanted = {}
            for skill in self.skills:
                minimum = self.cleaned_data.get(f"skill_{weekday}_{skill.id}") or 0
                if minimum:
                    wanted[skill.id] = minimum
            requirement.skill_requirements.exclude(skill_id__in=wanted).delete()
            for skill_id, minimum in wanted.items():
                SkillRequirement.objects.update_or_create(
                    requirement=requirement, skill_id=skill_id,
                    defaults={"min_count": minimum},
                )


class ScheduleForm(TenantModelForm):
    class Meta:
        model = Schedule
        fields = ["name", "start_date", "end_date"]
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "end_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start_date")
        end = cleaned.get("end_date")
        if start and end:
            if end < start:
                self.add_error("end_date", _("The end date cannot be before the start date."))
            elif (end - start).days + 1 > MAX_SCHEDULE_DAYS:
                self.add_error(
                    "end_date",
                    _("A schedule can cover at most %(days)d days.")
                    % {"days": MAX_SCHEDULE_DAYS},
                )
        return cleaned      


class CellForm(forms.Form):
    """Choose the shift of one employee on one day (or none)."""

    shift = forms.ChoiceField(label=_("Shift"), required=False, widget=forms.RadioSelect)

    def __init__(self, *args, shift_types, current=None, **kwargs):
        super().__init__(*args, **kwargs)
        shift_types = list(shift_types)
        self.shift_types = {str(s.pk): s for s in shift_types}
        self.fields["shift"].choices = [("", _("Off (no shift)"))] + [
            (str(s.pk), str(s)) for s in shift_types
        ]
        self.initial["shift"] = str(current.shift_type_id) if current else ""

    def get_shift_type(self):
        """The chosen ShiftType, or None for Off."""
        return self.shift_types.get(self.cleaned_data.get("shift"))              


class LeaveRequestForm(TenantModelForm):
    """A manager records a leave for an employee."""

    approve_now = forms.BooleanField(
        label=_("Approve immediately"),
        required=False,
        initial=True,
        help_text=_("Untick to keep the request pending for a later decision."),
    )

    class Meta:
        model = LeaveRequest
        fields = ["employee", "start_date", "end_date", "reason"]
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "end_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "reason": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["employee"].queryset = (
            self.fields["employee"].queryset.filter(is_active=True).select_related("user")
        )

    def clean(self):
        cleaned = super().clean()
        employee = cleaned.get("employee")
        start = cleaned.get("start_date")
        end = cleaned.get("end_date")
        if start and end:
            if end < start:
                self.add_error("end_date", _("The end date cannot be before the start date."))
            elif employee is not None:
                overlapping = LeaveRequest.objects.for_organization(self.organization).filter(
                    employee=employee,
                    status__in=[LeaveRequest.Status.PENDING, LeaveRequest.Status.APPROVED],
                    start_date__lte=end,
                    end_date__gte=start,
                )
                if overlapping.exists():
                    self.add_error(
                        "end_date",
                        _("This employee already has a leave request overlapping these dates."),
                    )
        return cleaned


class HolidayForm(TenantModelForm):
    class Meta:
        model = Holiday
        fields = ["date", "name"]
        widgets = {"date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}    


class MyLeaveForm(TenantModelForm):
    """An employee asks for leave; the manager decides."""

    class Meta:
        model = LeaveRequest
        fields = ["start_date", "end_date", "reason"]
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "end_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "reason": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, employee, **kwargs):
        super().__init__(*args, **kwargs)
        self.employee = employee
        self.instance.employee = employee

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start_date")
        end = cleaned.get("end_date")
        if not (start and end):
            return cleaned
        if end < start:
            self.add_error("end_date", _("The end date cannot be before the start date."))
        elif start < timezone.localdate():
            self.add_error("start_date", _("Leave cannot start in the past."))
        elif (end - start).days + 1 > MAX_LEAVE_DAYS:
            self.add_error(
                "end_date",
                _("A single request can cover at most %(days)d days.")
                % {"days": MAX_LEAVE_DAYS},
            )
        elif (
            LeaveRequest.objects.for_organization(self.organization)
            .overlapping(self.employee, start, end)
            .exists()
        ):
            self.add_error(
                "end_date", _("You already have a leave request overlapping these dates.")
            )
        return cleaned


class AvailabilityForm(TenantModelForm):
    """A weekly window in which an employee can or cannot work."""

    class Meta:
        model = Availability
        fields = ["weekday", "kind", "start_time", "end_time"]
        widgets = {
            "start_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "end_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
        }

    def __init__(self, *args, employee, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.employee_id is None:
            self.instance.employee = employee
        self.fields["kind"].help_text = _(
            "Unavailable: you are never scheduled in this window. Available: if you "
            "add available windows for a weekday, you are scheduled only inside them "
            "on that day."
        )

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start_time")
        end = cleaned.get("end_time")
        if start is not None and end is not None and start == end:
            self.add_error("end_time", _("End time must differ from the start time."))
        return cleaned        