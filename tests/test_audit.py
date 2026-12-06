from django.urls import reverse

from apps.audit.models import AuditEvent
from apps.audit.services import record_event

Action = AuditEvent.Action


def test_record_event_stores_actor_and_details(uploader):
    event = record_event(uploader, Action.CREATE, "Document", "abc", {"name": "x.pdf"})
    assert (event.actor, event.action, event.entity_id, event.changes) == (uploader, "create", "abc", {"name": "x.pdf"})


def test_anonymous_actor_is_stored_as_none(db):
    from django.contrib.auth.models import AnonymousUser

    assert record_event(AnonymousUser(), Action.LOGIN_FAILED, "User").actor is None


def test_successful_login_is_audited(client, uploader):
    client.post(reverse("login"), {"username": "alice", "password": "Test@12345"})
    event = AuditEvent.objects.get(action=Action.LOGIN)
    assert event.actor == uploader


def test_failed_login_is_audited_without_password(client, uploader):
    client.post(reverse("login"), {"username": "alice", "password": "wrong-password"})
    event = AuditEvent.objects.get(action=Action.LOGIN_FAILED)
    assert event.changes == {"username": "alice"}
    assert "wrong-password" not in str(event.changes)


def test_logout_is_audited(client, uploader, login):
    login(uploader)
    client.post(reverse("logout"))
    assert AuditEvent.objects.filter(action=Action.LOGOUT, actor=uploader).exists()


def test_audit_log_is_read_only_in_admin(client, admin_user, login):
    admin_user.is_staff = admin_user.is_superuser = True
    admin_user.save()
    login(admin_user)
    assert client.get(reverse("admin:audit_auditevent_changelist")).status_code == 200
    assert client.get(reverse("admin:audit_auditevent_add")).status_code == 403
