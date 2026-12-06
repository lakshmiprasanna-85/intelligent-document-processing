import pytest
from django.contrib.auth import get_user_model

User = get_user_model()
PASSWORD = "Test@12345"


@pytest.fixture(autouse=True)
def fast_password_hasher(settings):
    """Hashing passwords with the production hasher makes tests slow; MD5 is fine for tests only."""
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture
def make_user(db):
    def _make(username, role=User.Role.UPLOADER, **extra):
        return User.objects.create_user(
            username=username, email=f"{username}@example.com", password=PASSWORD, role=role, **extra
        )

    return _make


@pytest.fixture
def uploader(make_user):
    return make_user("alice", User.Role.UPLOADER)


@pytest.fixture
def other_uploader(make_user):
    return make_user("bob", User.Role.UPLOADER)


@pytest.fixture
def reviewer(make_user):
    return make_user("rita", User.Role.REVIEWER)


@pytest.fixture
def admin_user(make_user):
    return make_user("boss", User.Role.ADMIN)


@pytest.fixture
def login(client):
    def _login(user):
        assert client.login(username=user.username, password=PASSWORD)
        return client

    return _login
