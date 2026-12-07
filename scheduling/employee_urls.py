from django.urls import path

from . import employee_views

app_name = "me"

urlpatterns = [
    path("schedule/", employee_views.MyCalendarView.as_view(), name="calendar"),
    path("leave/", employee_views.MyLeaveListView.as_view(), name="leave_list"),
    path("leave/new/", employee_views.MyLeaveCreateView.as_view(), name="leave_create"),
    path(
        "leave/<int:pk>/cancel/",
        employee_views.MyLeaveCancelView.as_view(),
        name="leave_cancel",
    ),
    path(
        "availability/",
        employee_views.MyAvailabilityListView.as_view(),
        name="availability_list",
    ),
    path(
        "availability/new/",
        employee_views.MyAvailabilityCreateView.as_view(),
        name="availability_create",
    ),
    path(
        "availability/<int:pk>/edit/",
        employee_views.MyAvailabilityUpdateView.as_view(),
        name="availability_update",
    ),
    path(
        "availability/<int:pk>/delete/",
        employee_views.MyAvailabilityDeleteView.as_view(),
        name="availability_delete",
    ),
]