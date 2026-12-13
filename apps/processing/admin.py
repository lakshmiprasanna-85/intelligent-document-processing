from django.contrib import admin

from .models import ExtractedField, JobLog, ProcessingJob


class JobLogInline(admin.TabularInline):
    model = JobLog
    extra = 0
    can_delete = False
    readonly_fields = ("level", "message", "created_at")

    def has_add_permission(self, request, obj=None):
        return False


class ExtractedFieldInline(admin.TabularInline):
    model = ExtractedField
    extra = 0
    can_delete = False
    readonly_fields = ("name", "value", "normalized_value", "confidence", "state", "source", "created_at")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(ProcessingJob)
class ProcessingJobAdmin(admin.ModelAdmin):
    list_display = ("id", "document", "status", "attempts", "created_at", "finished_at")
    list_filter = ("status",)
    inlines = [ExtractedFieldInline, JobLogInline]
    readonly_fields = ("document", "status", "attempts", "error_message", "created_at", "started_at", "finished_at")

    def has_add_permission(self, request):
        return False
