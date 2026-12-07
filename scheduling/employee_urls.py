from django.urls import path

from . import employee_views

app_name = "me"

urlpatterns = [
    path("schedule/", employee_views.MyCalendarView.as_view(), name="calendar"),
]