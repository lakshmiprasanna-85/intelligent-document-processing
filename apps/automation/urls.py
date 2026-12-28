from django.urls import path

from . import views

urlpatterns = [
    path("automation/", views.automation_home, name="automation_home"),
    path("automation/tasks/create/", views.task_create, name="task_create"),
    path("automation/tasks/<int:pk>/toggle/", views.task_toggle, name="task_toggle"),
    path("automation/tasks/<int:pk>/run/", views.task_run_now, name="task_run_now"),
    path("automation/tasks/<int:pk>/delete/", views.task_delete, name="task_delete"),
    path("automation/errors/", views.error_report, name="error_report"),
    path("automation/errors.csv", views.error_report_csv, name="error_report_csv"),
]
