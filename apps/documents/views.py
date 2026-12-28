from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from apps.automation.queue import try_enqueue
from apps.audit.models import AuditEvent
from apps.audit.services import record_event

from .selectors import documents_visible_to
from .services import create_document
from .validators import UploadValidationError
from apps.processing.services import (
    EXTRACTION_FAILED_MESSAGE,
    ExtractionError,
    InvalidTransition,
    extract_or_retry,
)


@login_required
def document_list(request):
    documents = documents_visible_to(request.user).prefetch_related("jobs")
    return render(request, "documents/list.html", {"documents": documents})


@login_required
@require_http_methods(["GET", "POST"])
def document_upload(request):
    if request.method == "POST":
        uploaded = request.FILES.get("file")
        if not uploaded:
            messages.error(request, "Please choose a file to upload.")
        else:
            try:
                document = create_document(request.user, uploaded)
            except UploadValidationError as exc:
                messages.error(request, exc.message)
            else:
                messages.success(request, f"'{document.original_name}' was uploaded and queued for processing.")
                return redirect("document_detail", pk=document.pk)
    return render(request, "documents/upload.html")


@login_required
def document_detail(request, pk):
    document = get_object_or_404(documents_visible_to(request.user), pk=pk)
    return render(request, "documents/detail.html", {"document": document, "jobs": document.jobs.all()})


@login_required
@require_http_methods(["POST"])
def document_extract(request, pk):
    document = get_object_or_404(documents_visible_to(request.user), pk=pk)
    job = document.jobs.first()
    if not job:
        messages.error(request, "No processing job exists for this document.")
        return redirect("document_detail", pk=document.pk)
    try:
        if try_enqueue(job, actor=request.user):
            messages.success(request, "The document was queued for background processing. Refresh this page in a moment.")
            return redirect("document_detail", pk=document.pk)
        extract_or_retry(job, actor=request.user)
    except InvalidTransition as exc:
        messages.error(request, str(exc))
    except ExtractionError:
        messages.error(request, EXTRACTION_FAILED_MESSAGE)
    else:
        messages.success(request, "Extraction completed. Review flagged fields before using the data.")
    return redirect("document_detail", pk=document.pk)


@login_required
def document_download(request, pk):
    document = get_object_or_404(documents_visible_to(request.user), pk=pk)
    if not document.file.storage.exists(document.file.name):
        raise Http404("The stored file is missing.")
    record_event(request.user, AuditEvent.Action.DOWNLOAD, "Document", document.pk)
    return FileResponse(document.file.open("rb"), as_attachment=True, filename=document.original_name,
                        content_type="application/octet-stream")
