from django.contrib import admin

from .models import Report


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    """Reports are produced by the app's generation service, so the admin site is read-only."""

    list_display = ("original_name", "owner", "format", "record_count", "size_bytes", "generated_at")
    list_filter = ("format",)
    exclude = ("file",)
    readonly_fields = ("id", "owner", "format", "original_name", "size_bytes", "sha256", "record_count", "generated_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
