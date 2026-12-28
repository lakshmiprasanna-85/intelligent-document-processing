from django import forms

from .models import ScheduledTask, TaskKind


class ScheduledTaskForm(forms.ModelForm):
    class Meta:
        model = ScheduledTask
        fields = ["name", "task", "report_format", "interval_minutes"]
        labels = {"task": "What to run", "report_format": "Report format (for report tasks)", "interval_minutes": "How often"}

    def clean(self):
        data = super().clean()
        if data.get("task") == TaskKind.GENERATE_REPORT:
            if not data.get("report_format"):
                self.add_error("report_format", "Choose a report format.")
        else:
            data["report_format"] = ""
        return data
