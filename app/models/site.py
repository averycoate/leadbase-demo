from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone


class SiteSettings(models.Model):
    """One row (id 1). Read it with SiteSettings.get()."""

    reply_time = models.CharField(
        max_length=60, default="1–2 business days"
    )  # reply-time promise shown across the site
    # How people reach us (Contact page, Terms, Privacy). Blank = not shown.
    support_email = models.EmailField(blank=True)
    business_name_address = models.CharField(max_length=300, blank=True)
    # Visitor stats on public pages (privacy-friendly, no cookies). "" = off.
    ANALYTICS = [("", "Off"), ("plausible", "Plausible"), ("cloudflare", "Cloudflare Web Analytics")]
    analytics = models.CharField(max_length=20, choices=ANALYTICS, blank=True, default="")
    analytics_id = models.CharField(max_length=120, blank=True)  # Plausible: domain; Cloudflare: site token
    # Social profiles: all six icons always show (hero, footer, Contact); blank = "Coming soon".
    social_youtube = models.URLField(max_length=300, blank=True)
    social_x = models.URLField(max_length=300, blank=True)
    social_instagram = models.URLField(max_length=300, blank=True)
    social_tiktok = models.URLField(max_length=300, blank=True)
    social_facebook = models.URLField(max_length=300, blank=True)
    social_linkedin = models.URLField(max_length=300, blank=True)

    @classmethod
    def get(cls):
        settings, _ = cls.objects.get_or_create(pk=1)
        return settings


class ContactMessage(models.Model):
    TOPICS = [
        ("question", "A question"),
        ("problem", "Something's not working"),
        ("other", "Something else"),
        ("privacy", "Privacy request"),
    ]
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="contact_messages")
    name = models.CharField(max_length=120)
    email = models.EmailField()
    topic = models.CharField(max_length=20, choices=TOPICS, default="question")
    message = models.TextField()
    seen = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]
