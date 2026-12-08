from django.contrib.auth.models import User
from django.db import models


class UserSettings(models.Model):
    """Per-user preferences. Times are stored in UTC and shown in this time zone (app/middleware.py)."""

    DEFAULT_TIME_ZONE = "America/New_York"

    HOME_PAGES = [
        ("listbuilder", "Build a List"),
        ("dealnew", "Deal Analyzer"),
    ]
    PAGE_SIZES = [10, 25, 50, 100]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="app_settings")
    time_zone = models.CharField(max_length=64, default=DEFAULT_TIME_ZONE)
    pending_email = models.EmailField(max_length=254, blank=True)  # a new email waiting for its confirmation link
    THEMES = [("dark", "Dark"), ("light", "Light")]
    theme = models.CharField(max_length=10, choices=THEMES, default="dark")
    # General
    home_page = models.CharField(max_length=30, default="listbuilder")
    page_size = models.PositiveSmallIntegerField(default=25)  # rows per page, where a page lets you choose
    # Deal Analyzer default assumptions (field -> text)
    deal_type = models.CharField(max_length=20, default="flip")
    deal_defaults = models.JSONField(default=dict, blank=True)
    # Account deletion: requested, and when it happens (grace period).
    deletion_requested_at = models.DateTimeField(null=True, blank=True)
    delete_after = models.DateTimeField(null=True, blank=True)
    # The welcome tour: shown once after the first login, replayable from Settings.
    tutorial_seen = models.BooleanField(default=False)
    # Accepted Terms/Privacy version (app/legal.py asks again when it changes).
    terms_version = models.CharField(max_length=20, blank=True)
    terms_accepted_at = models.DateTimeField(null=True, blank=True)
    # Suspended by staff (abuse, fraud): can't log in or use the site until staff lift it.
    suspended_at = models.DateTimeField(null=True, blank=True)
    suspended_reason = models.CharField(max_length=300, blank=True)

    def __str__(self):
        return f"Settings for {self.user.username}"
