from .models import Document


def documents_visible_to(user):
    """Admins and reviewers see every document; uploaders only their own."""
    queryset = Document.objects.select_related("owner")
    return queryset if user.can_see_all_documents else queryset.filter(owner=user)
