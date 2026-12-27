from django.urls import path

from . import views

urlpatterns = [
    path("reports/", views.report_list, name="report_list"),
    path("reports/generate/", views.report_create, name="report_create"),
    path("reports/<uuid:pk>/download/", views.report_download, name="report_download"),
]
