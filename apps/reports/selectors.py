from apps.accounts.models import User

from .models import Report


def reports_visible_to(user):
    """Admins see every report; everyone else sees only the reports they generated."""
    queryset = Report.objects.select_related("owner")
    return queryset if user.role == User.Role.ADMIN else queryset.filter(owner=user)
