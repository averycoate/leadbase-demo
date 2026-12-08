"""Per-request time zone, the pending account deletion banner and shared template context."""

import zoneinfo

from django.conf import settings as django_settings
from django.contrib.auth import logout
from django.utils import timezone

from .contact import contact_context
from .models import UserSettings
from .settings_views import delete_user_data


def _zone_or_default(name):
    try:
        return zoneinfo.ZoneInfo(name)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        return zoneinfo.ZoneInfo(UserSettings.DEFAULT_TIME_ZONE)


class UserTimeZoneMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.account_deletion_date = None
        zone_name = UserSettings.DEFAULT_TIME_ZONE
        if request.user.is_authenticated:
            prefs = UserSettings.objects.filter(user=request.user).only("time_zone", "delete_after").first()
            if prefs:
                zone_name = prefs.time_zone
                if prefs.delete_after and prefs.delete_after <= timezone.now():
                    user = request.user
                    logout(request)
                    delete_user_data(user)
                elif prefs.delete_after:
                    request.account_deletion_date = prefs.delete_after
        timezone.activate(_zone_or_default(zone_name))
        try:
            return self.get_response(request)
        finally:
            timezone.deactivate()


def account_status(request):
    """Template context: the scheduled deletion date, if any (navbar banner), and whether the welcome tour
    should open."""

    show_tour = False
    signed_in = getattr(request, "user", None) is not None and request.user.is_authenticated
    if signed_in and request.method == "GET":
        # not on the pages a new account has to get through first: accepting the Terms and verifying
        show_tour = (
            not request.path.startswith(("/legal/", "/verify/"))
            and not UserSettings.objects.filter(user=request.user, tutorial_seen=True).exists()
        )
    return {
        "account_deletion_date": getattr(request, "account_deletion_date", None),
        "show_tour": show_tour,
        "site_url": django_settings.SITE_URL,
        "admin_url": "/" + django_settings.ADMIN_URL,
        "user_theme": _theme(request),
        **contact_context(request),
    }


def _theme(request):
    if getattr(request, "user", None) is None or not request.user.is_authenticated:
        return "dark"
    return UserSettings.objects.filter(user=request.user).values_list("theme", flat=True).first() or "dark"
