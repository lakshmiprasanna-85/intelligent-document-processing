from django.urls import path

from . import api

urlpatterns = [
    path("", api.DocumentListCreateView.as_view(), name="api_documents"),
    path("<uuid:pk>/", api.DocumentDetailView.as_view(), name="api_document_detail"),
    path("<uuid:pk>/extract/", api.DocumentExtractView.as_view(), name="api_document_extract"),
    path("<uuid:pk>/download/", api.DocumentDownloadView.as_view(), name="api_document_download"),
]
