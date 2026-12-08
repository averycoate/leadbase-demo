"""Manifest and service worker for the installable app."""

import json

from django.http import HttpResponse
from django.shortcuts import render
from django.templatetags.static import static
from django.views.decorators.cache import cache_control, never_cache


@cache_control(max_age=3600)
def manifest(request):
    data = {
        "name": "LeadBase RE",
        "short_name": "LeadBase",
        "description": "Lead software for real estate investors.",
        "start_url": "/?source=app",
        "scope": "/",
        "display": "standalone",
        "background_color": "#171511",
        "theme_color": "#171511",
        "icons": [
            {"src": static("app/icons/icon-192.png"), "sizes": "192x192", "type": "image/png"},
            {"src": static("app/icons/icon-512.png"), "sizes": "512x512", "type": "image/png"},
            {
                "src": static("app/icons/icon-maskable-512.png"),
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "maskable",
            },
        ],
        "shortcuts": [
            {"name": "Build a List", "url": "/listbuilder/"},
            {"name": "Deal Analyzer", "url": "/deals/new/"},
        ],
    }
    return HttpResponse(json.dumps(data), content_type="application/manifest+json")


@cache_control(no_cache=True)
def service_worker(request):
    response = render(request, "app/sw.js", content_type="application/javascript")
    response["Service-Worker-Allowed"] = "/"
    return response


@never_cache
def offline(request):
    return render(request, "app/offline.html")


def get_app(request):
    return render(request, "app/get_app.html")
