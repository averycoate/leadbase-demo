from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from .models import UserSettings

FAIR_USE_DIAL_HOURS = 200  # the Terms describe the full version
LEGAL_VERSION = "2026-11-26"
LEGAL_UPDATED = "November 26, 2026"
WHAT_CHANGED = (
    "Unlimited Dialer hours mean fair use (about 200 hours per person per month); built-in skip tracing "
    "isn't available for owners in California or Oregon (bring your own results). Also, calling and texting: you need your own National Do Not Call Registry access, you keep records of "
    "permission to text, first texts to a new number are sent by you one at a time, known-litigator and "
    "Do Not Call numbers are never texted, state rules (including licenses or registration some states "
    "require to wholesale or telemarket) are your responsibility, and we keep records of your "
    "confirmations and messages and may share them with carriers or regulators when required."
)
ALWAYS_ALLOWED = (
    "/legal/",
    "/manifest.webmanifest",
    "/sw.js",
    "/offline/",
    "/logout",
    "/login",
    "/register",
    "/password-reset",
    "/static/",
    "/" + settings.ADMIN_URL,
    "/settings/delete-account",
    "/favicon.ico",
)


def record_acceptance(user):
    prefs, _ = UserSettings.objects.get_or_create(user=user)
    prefs.terms_version = LEGAL_VERSION
    prefs.terms_accepted_at = timezone.now()
    prefs.save(update_fields=["terms_version", "terms_accepted_at"])


def needs_acceptance(user):
    if not settings.REQUIRE_TERMS_ACCEPTANCE or not user.is_authenticated:
        return False
    version = UserSettings.objects.filter(user=user).values_list("terms_version", flat=True).first()
    return version != LEGAL_VERSION


class LegalMiddleware:
    """Pages ask you to agree to new Terms first (scripts' requests aren't interrupted)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (
            request.method == "GET"
            and not request.path.startswith(ALWAYS_ALLOWED)
            and not request.headers.get("Accept", "").startswith("application/json")
            and needs_acceptance(request.user)
        ):
            return redirect(reverse("legalaccept") + "?" + urlencode({"next": request.get_full_path()}))
        return self.get_response(request)


def _context(**extra):
    return {"updated": LEGAL_UPDATED, "version": LEGAL_VERSION, "fair_use_dial_hours": FAIR_USE_DIAL_HOURS, **extra}


def terms(request):
    return render(request, "app/legal_terms.html", _context())


def privacy(request):
    return render(request, "app/legal_privacy.html", _context())


@login_required(login_url="login")
def accept(request):
    next_url = request.POST.get("next") or request.GET.get("next", "")
    if not url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        next_url = ""
    error = ""
    if request.method == "POST":
        if request.POST.get("agree") == "on":
            record_acceptance(request.user)
            return redirect(next_url or "listbuilder")
        error = "Tick the box to agree, or log out."
    prefs = UserSettings.objects.filter(user=request.user).first()
    return render(
        request,
        "app/legal_accept.html",
        _context(next=next_url, error=error, what_changed=WHAT_CHANGED, first_time=not (prefs and prefs.terms_version)),
    )


@login_required(login_url="login")
def legal_settings(request):
    """The documents, and when you agreed."""
    prefs = UserSettings.objects.filter(user=request.user).first()
    return render(
        request,
        "app/settings_legal.html",
        _context(
            prefs=prefs, current_ok=bool(prefs and prefs.terms_version == LEGAL_VERSION), what_changed=WHAT_CHANGED
        ),
    )
