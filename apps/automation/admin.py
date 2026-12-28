from django.contrib import admin

from .models import ScheduledTask, TaskRun


@admin.register(ScheduledTask)
class ScheduledTaskAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "task", "interval_minutes", "enabled", "next_run_at", "last_run_at")
    list_filter = ("task", "enabled")


@admin.register(TaskRun)
class TaskRunAdmin(admin.ModelAdmin):
    """Run history is a record of what happened, so it is read-only."""

    list_display = ("task", "owner", "trigger", "status", "processed", "failed", "started_at", "finished_at")
    list_filter = ("task", "status", "trigger")
    readonly_fields = [field.name for field in TaskRun._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
