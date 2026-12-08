from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone


class TwoFactor(models.Model):
    """Two-step login with an authenticator app (6-digit codes that change every 30 seconds)."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="two_factor")
    secret = models.CharField(max_length=64)  # base32; shared with the authenticator app once, at setup
    backup_codes = models.JSONField(default=list, blank=True)  # hashed one-time codes for a lost phone
    last_step = models.BigIntegerField(default=0)  # the last code's time step, so a code can't be used twice
    enabled_at = models.DateTimeField(default=timezone.now)


class LoginSession(models.Model):
    """One login on one device."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="login_sessions")
    session_key = models.CharField(max_length=40, db_index=True)
    device = models.CharField(max_length=120, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    last_seen = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-last_seen"]


class SecurityEvent(models.Model):
    """Something security-related happened to an account (app/hardening.py): a login from a new device, a password
    or email change, two-step login turned off, a big export, too many wrong passwords, a suspension..."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True, related_name="security_events")
    kind = models.CharField(max_length=30, db_index=True)
    detail = models.CharField(max_length=300, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    device = models.CharField(max_length=120, blank=True)
    alerted_staff = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def get_label(self):
        from ..hardening import EVENT_LABELS

        return EVENT_LABELS.get(self.kind, self.kind)


class AccountVerification(models.Model):
    """New accounts prove they're real: a link in an email, or a code by text (app/verify.py).
    Accounts made before this existed have no row and count as verified."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="verification")
    verified_at = models.DateTimeField(null=True, blank=True)
    method = models.CharField(max_length=10, blank=True)
    phone = models.CharField(max_length=20, blank=True)  # +16145550100: where the code went / was confirmed
    code_hash = models.CharField(max_length=128, blank=True)
    code_sent_at = models.DateTimeField(null=True, blank=True)
    code_tries = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"{self.user.username}: {'verified by ' + self.method if self.verified_at else 'not verified'}"
