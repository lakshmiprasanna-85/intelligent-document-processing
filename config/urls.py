from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/accounts/", include("apps.accounts.api_urls")),
    path("api/documents/", include("apps.documents.api_urls")),
    path("api/reports/", include("apps.reports.api_urls")),
    path("", include("apps.accounts.urls")),
    path("", include("apps.documents.urls")),
    path("", include("apps.reports.urls")),
    path("", include("apps.automation.urls")),
]
