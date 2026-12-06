from django.urls import path

from . import views

app_name = "scheduling"

urlpatterns = [
    path("skills/", views.SkillListView.as_view(), name="skill_list"),
    path("skills/new/", views.SkillCreateView.as_view(), name="skill_create"),
    path("skills/<int:pk>/edit/", views.SkillUpdateView.as_view(), name="skill_update"),
    path("skills/<int:pk>/delete/", views.SkillDeleteView.as_view(), name="skill_delete"),
    path("shift-types/", views.ShiftTypeListView.as_view(), name="shift_type_list"),
    path("shift-types/new/", views.ShiftTypeCreateView.as_view(), name="shift_type_create"),
    path(
        "shift-types/<int:pk>/edit/",
        views.ShiftTypeUpdateView.as_view(),
        name="shift_type_update",
    ),
    path(
        "shift-types/<int:pk>/delete/",
        views.ShiftTypeDeleteView.as_view(),
        name="shift_type_delete",
    ),
        path("employees/", views.EmployeeListView.as_view(), name="employee_list"),
    path("employees/new/", views.EmployeeCreateView.as_view(), name="employee_create"),
    path(
        "employees/<int:pk>/edit/",
        views.EmployeeUpdateView.as_view(),
        name="employee_update",
    ),
    path(
        "requirements/",
        views.RequirementsOverviewView.as_view(),
        name="requirement_overview",
    ),
    path(
        "requirements/<int:pk>/edit/",
        views.RequirementsEditView.as_view(),
        name="requirement_edit",
    ),
    path("schedules/", views.ScheduleListView.as_view(), name="schedule_list"),
    path("schedules/new/", views.ScheduleCreateView.as_view(), name="schedule_create"),
    path(
        "schedules/<int:pk>/",
        views.ScheduleDetailView.as_view(),
        name="schedule_detail",
    ),
    path(
        "schedules/<int:pk>/generate/",
        views.ScheduleGenerateView.as_view(),
        name="schedule_generate",
    ),
    path(
        "schedules/<int:pk>/delete/",
        views.ScheduleDeleteView.as_view(),
        name="schedule_delete",
    ),
    path(
        "schedules/<int:pk>/cell/<int:employee_pk>/<slug:day>/",
        views.ScheduleCellView.as_view(),
        name="schedule_cell",
    ),
    path(
        "schedules/<int:pk>/publish/",
        views.SchedulePublishView.as_view(),
        name="schedule_publish",
    ),
    path(
        "schedules/<int:pk>/unpublish/",
        views.SchedulePublishView.as_view(action="unpublish"),
        name="schedule_unpublish",
    ),
    path("leave/", views.LeaveListView.as_view(), name="leave_list"),
    path("leave/new/", views.LeaveCreateView.as_view(), name="leave_create"),
    path(
        "leave/<int:pk>/approve/",
        views.LeaveActionView.as_view(action="approve"),
        name="leave_approve",
    ),
    path(
        "leave/<int:pk>/reject/",
        views.LeaveActionView.as_view(action="reject"),
        name="leave_reject",
    ),
    path(
        "leave/<int:pk>/cancel/",
        views.LeaveActionView.as_view(action="cancel"),
        name="leave_cancel",
    ),
    path("holidays/", views.HolidayListView.as_view(), name="holiday_list"),
    path("holidays/new/", views.HolidayCreateView.as_view(), name="holiday_create"),
    path(
        "holidays/<int:pk>/edit/",
        views.HolidayUpdateView.as_view(),
        name="holiday_update",
    ),
    path(
        "holidays/<int:pk>/delete/",
        views.HolidayDeleteView.as_view(),
        name="holiday_delete",
    ),    
]