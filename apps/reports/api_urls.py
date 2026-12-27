from django.urls import path

from . import api

urlpatterns = [
    path("", api.ReportListCreateView.as_view(), name="api_reports"),
    path("<uuid:pk>/download/", api.ReportDownloadView.as_view(), name="api_report_download"),
]
