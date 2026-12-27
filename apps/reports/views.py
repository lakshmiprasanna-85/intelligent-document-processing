from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.audit.models import AuditEvent
from apps.audit.services import record_event

from .models import ReportFormat
from .selectors import reports_visible_to
from .services import UnsupportedFormat, generate_report


@login_required
def report_list(request):
    return render(request, "reports/list.html", {"reports": reports_visible_to(request.user)})


@login_required
@require_POST
def report_create(request):
    try:
        report = generate_report(request.user, request.POST.get("format", ReportFormat.XLSX))
    except UnsupportedFormat:
        messages.error(request, "That report format is not supported.")
        return redirect("report_list")
    messages.success(request, f"Report '{report.original_name}' generated with {report.record_count} completed invoice(s).")
    return redirect("report_list")


@login_required
def report_download(request, pk):
    report = get_object_or_404(reports_visible_to(request.user), pk=pk)
    if not report.file.storage.exists(report.file.name):
        raise Http404("The stored report is missing.")
    record_event(request.user, AuditEvent.Action.DOWNLOAD, "Report", report.pk)
    return FileResponse(report.file.open("rb"), as_attachment=True, filename=report.original_name,
                        content_type="application/octet-stream")
