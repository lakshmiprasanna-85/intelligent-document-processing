from django.urls import path

from . import review_views, views

urlpatterns = [
    path("documents/", views.document_list, name="document_list"),
    path("documents/upload/", views.document_upload, name="document_upload"),
    path("documents/<uuid:pk>/", views.document_detail, name="document_detail"),
    path("documents/<uuid:pk>/extract/", views.document_extract, name="document_extract"),
    path("documents/<uuid:pk>/jobs/<int:job_id>/review/", review_views.job_review, name="job_review"),
    path("documents/<uuid:pk>/download/", views.document_download, name="document_download"),
]
