from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from django.utils.translation import gettext as _

from core.dates import format_date
from .engine import week_start

SEVERITY_ERROR = "error"  # a hard rule is broken
SEVERITY_WARNING = "warning"  # coverage problem


@dataclass(frozen=True)
class Violation:
    code: str
    severity: str
    message: str
    day: date | None = None
    shift_id: int | None = None
    employee_id: int | None = None


def check_assignments(problem, assignments):
    """List every rule violation of a set of assignments (any origin).

    Errors: unknown or inactive employee, working while unavailable, two
    shifts on one day, weekly hour limit, minimum rest.
    Warnings: too few or too many people on a shift, missing skill, a shift
    that is not needed on that day.

    Messages are translated at call time, in the active language.
    """
    shifts = {s.id: s for s in problem.shifts}
    employees = {e.id: e for e in problem.employees}
    violations = []

    def who(employee_id):
        return employees[employee_id].name or _("employee #%(id)s") % {"id": employee_id}

    valid = []
    for a in assignments:
        if a.shift_id not in shifts:
            violations.append(
                Violation("unknown_shift", SEVERITY_ERROR,
                          _("Unknown shift #%(id)s.") % {"id": a.shift_id},
                          a.day, a.shift_id, a.employee_id)
            )
        elif a.employee_id not in employees:
            violations.append(
                Violation("unknown_employee", SEVERITY_ERROR,
                          _("The assigned employee is inactive or unknown."),
                          a.day, a.shift_id, a.employee_id)
            )
        else:
            valid.append(a)

    for a in valid:
        if (a.employee_id, a.day, a.shift_id) in problem.unavailable:
            violations.append(
                Violation("unavailable", SEVERITY_ERROR,
                          _("%(who)s cannot work %(shift)s on this day (leave or unavailable).")
                          % {"who": who(a.employee_id), "shift": shifts[a.shift_id].name},
                          a.day, a.shift_id, a.employee_id)
            )

    by_day = defaultdict(list)
    for a in valid:
        by_day[(a.employee_id, a.day)].append(a)
    for (employee_id, day), items in by_day.items():
        if len(items) > 1:
            names = ", ".join(sorted(shifts[i.shift_id].name for i in items))
            violations.append(
                Violation("double_booking", SEVERITY_ERROR,
                          _("%(who)s has more than one shift on the same day (%(shifts)s).")
                          % {"who": who(employee_id), "shifts": names},
                          day, None, employee_id)
            )

    per_week = defaultdict(int)
    for a in valid:
        per_week[(a.employee_id, week_start(a.day))] += shifts[a.shift_id].minutes
    for (employee_id, week), minutes in per_week.items():
        limit = employees[employee_id].max_weekly_minutes
        if minutes > limit:
            violations.append(
                Violation("weekly_limit", SEVERITY_ERROR,
                          _("%(who)s works %(hours)s hours in the week starting %(week)s, "
                            "above the limit of %(limit)s.")
                          % {"who": who(employee_id), "hours": f"{minutes / 60:g}",
                             "week": format_date(week, "Y-m-d"), "limit": f"{limit / 60:g}"},
                          week, None, employee_id)
            )

    def start_of(a):
        return datetime.combine(a.day, shifts[a.shift_id].start_time)

    def end_of(a):
        return start_of(a) + shifts[a.shift_id].duration

    rest = timedelta(minutes=problem.min_rest_minutes)
    by_employee = defaultdict(list)
    for a in valid:
        by_employee[a.employee_id].append(a)
    for employee_id, items in by_employee.items():
        items.sort(key=start_of)
        for i in range(len(items)):
            first_end = end_of(items[i])
            for j in range(i + 1, len(items)):
                second = items[j]
                if start_of(second) - first_end >= rest:
                    break
                if items[i].day == second.day:
                    continue  # reported as a double booking
                violations.append(
                    Violation("rest", SEVERITY_ERROR,
                              _("%(who)s has less than %(hours)s hours of rest before this shift.")
                              % {"who": who(employee_id),
                                 "hours": f"{problem.min_rest_minutes / 60:g}"},
                              second.day, second.shift_id, employee_id)
                )

    assigned_by_slot = defaultdict(list)
    for a in valid:
        assigned_by_slot[(a.day, a.shift_id)].append(a)

    required_slots = set()
    for req in problem.requirements:
        slot = (req.day, req.shift_id)
        required_slots.add(slot)
        assigned = assigned_by_slot.get(slot, [])
        name = shifts[req.shift_id].name
        if len(assigned) < req.required_count:
            violations.append(
                Violation("understaffed", SEVERITY_WARNING,
                          _("%(shift)s: %(assigned)d of %(required)d staff assigned.")
                          % {"shift": name, "assigned": len(assigned),
                             "required": req.required_count},
                          req.day, req.shift_id)
            )
        elif len(assigned) > req.required_count:
            violations.append(
                Violation("overstaffed", SEVERITY_WARNING,
                          _("%(shift)s: %(assigned)d staff assigned, only %(required)d needed.")
                          % {"shift": name, "assigned": len(assigned),
                             "required": req.required_count},
                          req.day, req.shift_id)
            )
        for skill_id, minimum in req.skill_minimums.items():
            have = sum(1 for a in assigned if skill_id in employees[a.employee_id].skill_ids)
            if have < minimum:
                violations.append(
                    Violation("missing_skill", SEVERITY_WARNING,
                              _("%(shift)s: %(have)d of %(minimum)d required staff with skill #%(skill)s.")
                              % {"shift": name, "have": have, "minimum": minimum,
                                 "skill": skill_id},
                              req.day, req.shift_id)
                )

    for (day, shift_id) in assigned_by_slot:
        if (day, shift_id) not in required_slots:
            violations.append(
                Violation("unrequired_shift", SEVERITY_WARNING,
                          _("%(shift)s is not needed on this day.")
                          % {"shift": shifts[shift_id].name},
                          day, shift_id)
            )

    violations.sort(key=lambda v: (v.severity != SEVERITY_ERROR, v.day or date.min, v.code))
    return violations