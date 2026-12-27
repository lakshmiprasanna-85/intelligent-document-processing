from django.http import FileResponse, Http404
from rest_framework import serializers, status
from rest_framework.generics import ListAPIView, get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.models import AuditEvent
from apps.audit.services import record_event

from .models import Report, ReportFormat
from .selectors import reports_visible_to
from .services import UnsupportedFormat, generate_report


class ReportSerializer(serializers.ModelSerializer):
    owner = serializers.CharField(source="owner.username", read_only=True)

    class Meta:
        model = Report
        fields = ["id", "owner", "format", "original_name", "size_bytes", "sha256", "record_count", "generated_at"]
        read_only_fields = fields


class ReportListCreateView(ListAPIView):
    serializer_class = ReportSerializer

    def get_queryset(self):
        return reports_visible_to(self.request.user)

    def post(self, request):
        report_format = request.data.get("format", ReportFormat.XLSX)
        try:
            report = generate_report(request.user, report_format)
        except UnsupportedFormat as exc:
            return Response({"code": "unsupported_format", "detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(ReportSerializer(report).data, status=status.HTTP_201_CREATED)


class ReportDownloadView(APIView):
    def get(self, request, pk):
        report = get_object_or_404(reports_visible_to(request.user), pk=pk)
        if not report.file.storage.exists(report.file.name):
            raise Http404
        record_event(request.user, AuditEvent.Action.DOWNLOAD, "Report", report.pk)
        return FileResponse(report.file.open("rb"), as_attachment=True, filename=report.original_name,
                            content_type="application/octet-stream")
