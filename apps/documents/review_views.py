"""The review screen: correct a job's extracted fields, then mark it completed."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from apps.processing.models import ExtractedField, JobStatus
from apps.processing.review import REQUIRED_FIELDS, review_extraction
from apps.processing.services import FIELD_NAMES, InvalidTransition

from .selectors import documents_visible_to


@login_required
@require_http_methods(["GET", "POST"])
def job_review(request, pk, job_id):
    document = get_object_or_404(documents_visible_to(request.user), pk=pk)
    job = get_object_or_404(document.jobs, pk=job_id)
    if job.status != JobStatus.NEEDS_REVIEW:
        messages.error(request, "Only jobs awaiting review can be corrected.")
        return redirect("document_detail", pk=document.pk)

    if request.method == "POST":
        values = {name: request.POST.get(name, "") for name in FIELD_NAMES}
        complete = request.POST.get("action") == "complete"
        try:
            result = review_extraction(job, values, actor=request.user, complete=complete)
        except InvalidTransition as exc:
            messages.error(request, str(exc))
            return redirect("document_detail", pk=document.pk)

        if result.blocking and complete:
            labels = ", ".join(ExtractedField.Name(name).label for name in result.blocking)
            messages.warning(request, f"Corrections saved, but these required fields still need fixing: {labels}.")
        elif complete:
            messages.success(request, "Corrections saved and the job is marked completed.")
        else:
            messages.success(request, "Corrections saved. The job is still awaiting review.")
        if result.job.status == JobStatus.NEEDS_REVIEW:
            return redirect("job_review", pk=document.pk, job_id=job.pk)
        return redirect("document_detail", pk=document.pk)

    fields = {field.name: field for field in job.extracted_fields.all()}
    rows = [
        {
            "name": name,
            "label": ExtractedField.Name(name).label,
            "field": fields.get(name),
            "required": name in REQUIRED_FIELDS,
        }
        for name in FIELD_NAMES
    ]
    return render(request, "documents/review.html", {"document": document, "job": job, "rows": rows})
