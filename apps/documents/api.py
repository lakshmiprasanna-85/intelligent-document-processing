from django.http import FileResponse, Http404
from rest_framework import serializers, status
from rest_framework.generics import ListCreateAPIView, RetrieveAPIView, get_object_or_404
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.automation.queue import try_enqueue
from apps.audit.models import AuditEvent
from apps.audit.services import record_event

from .models import Document
from .selectors import documents_visible_to
from .services import DuplicateDocumentError, create_document
from .validators import UploadValidationError
from apps.processing.services import (
    EXTRACTION_FAILED_MESSAGE,
    ExtractionError,
    InvalidTransition,
    extract_or_retry,
)


class DocumentSerializer(serializers.ModelSerializer):
    owner = serializers.CharField(source="owner.username", read_only=True)
    status = serializers.SerializerMethodField()

    class Meta:
        model = Document
        fields = ["id", "owner", "original_name", "file_type", "content_type", "size_bytes", "sha256", "uploaded_at", "status"]
        read_only_fields = fields

    def get_status(self, obj):
        job = obj.jobs.first()
        return job.status if job else None


class DocumentListCreateView(ListCreateAPIView):
    serializer_class = DocumentSerializer
    parser_classes = [MultiPartParser]

    def get_queryset(self):
        return documents_visible_to(self.request.user)

    def create(self, request, *args, **kwargs):
        uploaded = request.FILES.get("file")
        if not uploaded:
            return Response({"code": "missing_file", "detail": "Send the file in a 'file' form field."}, status=400)
        try:
            document = create_document(request.user, uploaded)
        except DuplicateDocumentError as exc:
            return Response({"code": exc.code, "detail": exc.message, "existing_id": str(exc.existing.pk)}, status=exc.status_code)
        except UploadValidationError as exc:
            return Response({"code": exc.code, "detail": exc.message}, status=exc.status_code)
        return Response(DocumentSerializer(document).data, status=status.HTTP_201_CREATED)


class DocumentDetailView(RetrieveAPIView):
    serializer_class = DocumentSerializer

    def get_queryset(self):
        return documents_visible_to(self.request.user)


class DocumentExtractView(APIView):
    def post(self, request, pk):
        document = get_object_or_404(documents_visible_to(request.user), pk=pk)
        job = document.jobs.first()
        if not job:
            return Response({"detail": "No processing job exists for this document."}, status=409)
        try:
            if try_enqueue(job, actor=request.user):
                job.refresh_from_db(fields=["status"])
                return Response({"document_id": str(document.pk), "job_id": job.pk, "status": job.status}, status=202)
            job = extract_or_retry(job, actor=request.user)
        except InvalidTransition as exc:
            return Response({"code": "invalid_transition", "detail": str(exc)}, status=409)
        except ExtractionError:
            job.refresh_from_db(fields=["status"])
            return Response(
                {"code": "extraction_failed", "detail": EXTRACTION_FAILED_MESSAGE,
                 "document_id": str(document.pk), "job_id": job.pk, "status": job.status},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        return Response({"document_id": str(document.pk), "job_id": job.pk, "status": job.status,
                         "fields": [{"name": f.name, "value": f.value, "normalized_value": f.normalized_value,
                                     "confidence": str(f.confidence), "state": f.state, "source": f.source}
                                    for f in job.extracted_fields.all()]})


class DocumentDownloadView(APIView):
    def get(self, request, pk):
        document = get_object_or_404(documents_visible_to(request.user), pk=pk)
        if not document.file.storage.exists(document.file.name):
            raise Http404
        record_event(request.user, AuditEvent.Action.DOWNLOAD, "Document", document.pk)
        return FileResponse(document.file.open("rb"), as_attachment=True, filename=document.original_name,
                            content_type="application/octet-stream")
