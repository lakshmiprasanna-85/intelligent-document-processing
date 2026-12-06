import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.test import RequestFactory
from django.urls import reverse

from apps.accounts.permissions import role_required

User = get_user_model()
Role = User.Role


def test_default_role_is_uploader(db):
    user = User.objects.create_user("plain", password="x")
    assert user.role == Role.UPLOADER
    assert not user.can_see_all_documents


def test_superuser_gets_admin_role(db):
    user = User.objects.create_superuser("root", "root@example.com", "x")
    assert user.role == Role.ADMIN
    assert user.can_see_all_documents


@pytest.mark.parametrize("role,sees_all", [(Role.ADMIN, True), (Role.REVIEWER, True), (Role.UPLOADER, False)])
def test_visibility_flag_by_role(make_user, role, sees_all):
    assert make_user("u1", role).can_see_all_documents is sees_all


def test_login_page_renders(client):
    assert client.get(reverse("login")).status_code == 200


def test_login_and_logout(client, uploader):
    response = client.post(reverse("login"), {"username": "alice", "password": "Test@12345"})
    assert response.status_code == 302
    assert response.url == reverse("dashboard")
    assert client.get(reverse("dashboard")).status_code == 200
    client.post(reverse("logout"))
    assert client.get(reverse("dashboard")).status_code == 302


def test_wrong_password_is_rejected(client, uploader):
    response = client.post(reverse("login"), {"username": "alice", "password": "wrong"})
    assert response.status_code == 200
    assert "_auth_user_id" not in client.session


def test_dashboard_requires_login(client):
    response = client.get(reverse("dashboard"))
    assert response.status_code == 302
    assert response.url.startswith(reverse("login"))


def test_home_redirects_to_dashboard(client, uploader, login):
    login(uploader)
    assert client.get("/").url == reverse("dashboard")


def test_me_api_requires_login(client):
    assert client.get(reverse("api-me")).status_code == 403


def test_me_api_returns_identity(client, reviewer, login):
    login(reviewer)
    data = client.get(reverse("api-me")).json()
    assert data == {"username": "rita", "email": "rita@example.com", "role": "reviewer"}


@pytest.fixture
def protected_view():
    @role_required(Role.ADMIN)
    def view(request):
        return HttpResponse("ok")

    return view


def test_role_required_allows_matching_role(protected_view, admin_user):
    request = RequestFactory().get("/x")
    request.user = admin_user
    assert protected_view(request).status_code == 200


def test_role_required_blocks_other_roles(protected_view, uploader):
    request = RequestFactory().get("/x")
    request.user = uploader
    with pytest.raises(PermissionDenied):
        protected_view(request)
