from datetime import timedelta

from django.conf import settings
from django.db import DatabaseError, connection
from django.http import HttpResponse, JsonResponse
from django.utils import timezone

from .models import SiteSettings

PUBLIC_PATHS = [
    "/",
    "/about/",
    "/contact/",
    "/register/",
    "/legal/terms/",
    "/legal/privacy/",
]


def sitemap(request):
    urls = "".join(f"<url><loc>{settings.SITE_URL}{path}</loc></url>" for path in PUBLIC_PATHS)
    xml = f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>'
    return HttpResponse(xml, content_type="application/xml")


def security_txt(request):
    """/.well-known/security.txt: how to report a security problem (securitytxt.org)."""

    site = SiteSettings.get()
    contacts = ([f"Contact: mailto:{site.support_email}"] if site.support_email else []) + [
        f"Contact: {settings.SITE_URL}/contact/"
    ]
    expires = (timezone.now() + timedelta(days=365)).strftime("%Y-%m-%dT00:00:00.000Z")
    lines = [
        *contacts,
        f"Expires: {expires}",
        "Preferred-Languages: en",
        f"Canonical: {settings.SITE_URL}/.well-known/security.txt",
        "# Found a security problem? Please tell us privately first. We'll reply as fast as we can and credit you if you like.",
        "",
    ]
    return HttpResponse("\n".join(lines), content_type="text/plain")


def robots(request):
    private = [
        "/deals/",
        "/listbuilder/",
        "/property/",
        "/settings/",
        "/full/",
        "/verify/",
    ]
    lines = [
        "User-agent: *",
        *[f"Disallow: {path}" for path in private],
        "",
        f"Sitemap: {settings.SITE_URL}/sitemap.xml",
        "",
    ]
    return HttpResponse("\n".join(lines), content_type="text/plain")


def health(request):
    """/health/: for an uptime monitor (UptimeRobot). 200 when the site and its database answer, 503 when not."""

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except DatabaseError:
        return JsonResponse({"ok": False, "database": "down"}, status=503)
    return JsonResponse({"ok": True})
