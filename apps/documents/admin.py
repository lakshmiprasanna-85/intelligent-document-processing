from django.contrib import admin

from .models import Document


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    """Uploads go through the app's validated upload service, so the admin site is read-only."""

    list_display = ("original_name", "owner", "file_type", "size_bytes", "uploaded_at")
    list_filter = ("file_type",)
    search_fields = ("original_name", "sha256", "owner__username")
    exclude = ("file",)
    readonly_fields = ("id", "owner", "original_name", "stored_file", "file_type", "content_type", "size_bytes", "sha256", "uploaded_at")

    @admin.display(description="Stored file")
    def stored_file(self, obj):
        return obj.file.name

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
