from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from .models import AuditEvent
from .services import record_event


@receiver(user_logged_in)
def log_login(sender, request, user, **kwargs):
    record_event(user, AuditEvent.Action.LOGIN, "User", user.pk, {"username": user.get_username()})


@receiver(user_logged_out)
def log_logout(sender, request, user, **kwargs):
    if user is not None:
        record_event(user, AuditEvent.Action.LOGOUT, "User", user.pk, {"username": user.get_username()})


@receiver(user_login_failed)
def log_login_failed(sender, credentials, request=None, **kwargs):
    # Never store the password. Only the attempted username is kept.
    record_event(None, AuditEvent.Action.LOGIN_FAILED, "User", "", {"username": credentials.get("username", "")})
