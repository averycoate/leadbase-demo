import hashlib
import re
import urllib.request
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import logout
from django.contrib.auth.models import User
from django.contrib.auth.signals import user_logged_in
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.shortcuts import redirect, render
from django.utils import timezone

from .models import SecurityEvent

RECENT_MINUTES = 15
STAFF_IDLE_HOURS = 8
EXPORTS_PER_DAY = 30
SEARCHES_PER_DAY = 1500
BIG_EXPORT_ROWS = 2000
PASSWORD_OK_AT = "pw_ok_at"
LAST_SEEN = "last_seen_at"

EVENT_LABELS = {
    "login": "Logged in",
    "login_new_device": "Logged in from a new device",
    "login_locked": "Too many wrong passwords",
    "password_changed": "Password changed",
    "password_reset": "Password reset by email link",
    "email_changed": "Email address changed",
    "two_factor_on": "Two-step login turned on",
    "two_factor_off": "Two-step login turned off",
    "backup_codes": "New backup codes made",
    "backup_code_used": "Logged in with a backup code",
    "export": "Data exported",
    "export_blocked": "Export blocked (daily limit)",
    "search_blocked": "Searching paused (daily limit)",
    "staff_created": "Staff account created",
    "suspended": "Account suspended",
    "login_elsewhere": "Logged in on a new device (other devices logged out)",
    "unsuspended": "Suspension lifted",
}
EXPORT_PATHS = re.compile(r"^/listbuilder/export")


def _device(request):
    from .security import describe_device

    return describe_device(request.headers.get("User-Agent", ""))[:120] if request is not None else ""


def log_event(user, kind, detail="", request=None, notify_user=False, alert_staff=False):
    """Record a security event; optionally tell the person and/or staff."""
    event = SecurityEvent.objects.create(
        user=user if user is not None and user.pk else None,
        kind=kind,
        detail=detail[:300],
        ip=(request.META.get("REMOTE_ADDR") or None) if request is not None else None,
        device=_device(request),
        alerted_staff=alert_staff,
    )
    label = EVENT_LABELS.get(kind, kind)
    if notify_user and user is not None and user.pk and user.email:
        where = f" ({event.device}{', ' + event.ip if event.ip else ''})" if event.device else ""
        send_mail(
            f"LeadBase RE security: {label}",
            f"{label}{where}. {detail} If this wasn't you, change your password and turn on "
            "two-step login in Settings → Security.".replace(". .", "."),
            None,
            [user.email],
            fail_silently=True,
        )
    if alert_staff:
        username = user.username if user is not None and user.pk else "someone"
        staff = User.objects.filter(is_staff=True, is_active=True).exclude(pk=getattr(user, "pk", None))
        emails = [person.email for person in staff if person.email]
        if emails:
            send_mail(f"Security: {label} ({username})", detail, None, emails, fail_silently=True)
    return event


def mark_password_ok(request):
    if hasattr(request, "session"):
        request.session[PASSWORD_OK_AT] = timezone.now().timestamp()


def password_recent(request):
    stamp = request.session.get(PASSWORD_OK_AT, 0) if hasattr(request, "session") else 0
    return timezone.now().timestamp() - stamp < RECENT_MINUTES * 60


def confirm_url(request, next_url=None):
    return "/confirm-password/?" + urlencode({"next": next_url or request.get_full_path()})


@receiver(user_logged_in)
def _on_login(sender, request, user, **kwargs):
    if request is None:
        return
    mark_password_ok(request)
    if hasattr(request, "session"):
        request.session[LAST_SEEN] = timezone.now().timestamp()
    device = _device(request)
    seen_before = SecurityEvent.objects.filter(user=user, kind__in=("login", "login_new_device"))
    if seen_before.exists() and not seen_before.filter(device=device).exists():
        log_event(user, "login_new_device", "", request, notify_user=True)
    else:
        log_event(user, "login", "", request)


@receiver(post_save, sender=User)
def _on_staff(sender, instance, created, update_fields=None, **kwargs):
    if kwargs.get("raw") or not instance.is_staff:
        return
    if created or (update_fields and "is_staff" in update_fields):
        if not SecurityEvent.objects.filter(user=instance, kind="staff_created").exists():
            log_event(instance, "staff_created", f"{instance.username} now has staff access.", alert_staff=True)


class PasswordMixValidator:
    """Needs at least one letter and at least one number or symbol, so "lalalalalala" isn't enough."""

    def validate(self, password, user=None):
        has_letter = any(item.isalpha() for item in password or "")
        has_other = any(not item.isalpha() for item in password or "")
        if not (has_letter and has_other):
            raise ValidationError("Use letters plus at least one number or symbol (like 7 or !).", code="password_mix")

    def get_help_text(self):
        return "Your password needs letters plus at least one number or symbol."


class PwnedPasswordValidator:
    """Refuses passwords found in known data breaches (Have I Been Pwned's free range API). If the check can't be
    reached, the password is allowed (the other rules still apply)."""

    url = "https://api.pwnedpasswords.com/range/"

    def validate(self, password, user=None):
        if not getattr(settings, "PWNED_PASSWORD_CHECK", False) or not password:
            return
        digest = hashlib.sha1(password.encode("utf-8")).hexdigest().upper()
        prefix, rest = digest[:5], digest[5:]
        try:
            request = urllib.request.Request(
                self.url + prefix, headers={"Add-Padding": "true", "User-Agent": "LeadBase RE password check"}
            )
            with urllib.request.urlopen(request, timeout=3) as response:
                body = response.read().decode("utf-8", "ignore")
        except (OSError, ValueError):  # offline or blocked: don't stop people signing up
            return
        for line in body.splitlines():
            suffix, _, count = line.partition(":")
            if suffix.strip() == rest and count.strip() not in ("", "0"):
                raise ValidationError(
                    "This password has shown up in a data breach somewhere else, so it's easy to guess. "
                    "Please pick a different one.",
                    code="password_pwned",
                )

    def get_help_text(self):
        return "Your password can't be one that has been leaked in a known data breach."


TWO_FACTOR_ALLOWED = (
    "/settings/security",
    "/logout",
    "/login",
    "/legal",
    "/verify",
    "/static",
    "/confirm-password",
    "/manifest.webmanifest",
    "/sw.js",
    "/favicon.ico",
)


def _csp():
    sources = {
        "default-src": "'self'",
        "script-src": "'self' 'unsafe-inline' https://challenges.cloudflare.com https://*.googleapis.com https://*.gstatic.com https://plausible.io https://static.cloudflareinsights.com",
        "style-src": "'self' 'unsafe-inline' https://fonts.googleapis.com",
        "font-src": "'self' data: https://fonts.gstatic.com",
        "img-src": "'self' data: blob: https:",
        "connect-src": "'self' https://*.googleapis.com https://*.gstatic.com https://challenges.cloudflare.com https://plausible.io https://cloudflareinsights.com",
        "frame-src": "https://challenges.cloudflare.com https://www.youtube-nocookie.com https://player.vimeo.com",
        "media-src": "'self' blob:",
        "worker-src": "'self' blob:",
        "object-src": "'none'",
        "base-uri": "'self'",
        "form-action": "'self'",
        "frame-ancestors": "'none'",
    }
    return "; ".join(f"{key} {value}" for key, value in sources.items())


CSP = _csp()
PERMISSIONS = "camera=(self), microphone=(self), geolocation=(self), payment=(self), usb=(), interest-cohort=()"


def _day_key(prefix, user):
    return f"{prefix}:{user.pk}:{timezone.localdate().isoformat()}"


def _bump_daily_count(key):
    cache.add(key, 0, 60 * 60 * 26)
    try:
        return cache.incr(key)
    except ValueError:
        cache.set(key, 1, 60 * 60 * 26)
        return 1


class HardeningMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        early = self._before(request)
        response = early if early is not None else self.get_response(request)
        if early is None:
            self._after(request, response)
        response.headers.setdefault("Content-Security-Policy", CSP)
        response.headers.setdefault("Permissions-Policy", PERMISSIONS)
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin-allow-popups")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        return response

    def _before(self, request):
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return None
        from .models import UserSettings

        prefs = UserSettings.objects.filter(user=user).only("suspended_at", "suspended_reason").first()
        if prefs is not None and prefs.suspended_at:
            reason = prefs.suspended_reason
            logout(request)
            return render(request, "app/suspended.html", {"reason": reason}, status=403)
        now = timezone.now().timestamp()
        if user.is_staff and getattr(settings, "STAFF_SECURITY", False):
            last = request.session.get(LAST_SEEN, now)
            if now - last > STAFF_IDLE_HOURS * 3600:
                logout(request)
                return redirect("/login/?next=" + request.path)
        request.session[LAST_SEEN] = now
        if not request.path.startswith(TWO_FACTOR_ALLOWED) and self._needs_two_factor(request, user):
            return redirect("/settings/security/?required=1#twoStep")
        if EXPORT_PATHS.match(request.path) and _bump_daily_count(_day_key("exports", user)) > EXPORTS_PER_DAY:
            log_event(
                user,
                "export_blocked",
                request.path,
                request,
                alert_staff=cache.add(_day_key("export-alert", user), 1, 60 * 60 * 26),
            )
            return render(
                request,
                "app/security_notice.html",
                {
                    "title": "That's a lot of exports for one day",
                    "message": f"For everyone's data safety, exports are limited to {EXPORTS_PER_DAY} a day. Try again tomorrow, or contact us if you need more.",
                },
                status=429,
            )
        if (
            request.path == "/listbuilder/"
            and request.GET
            and _bump_daily_count(_day_key("searches", user)) > SEARCHES_PER_DAY
        ):
            if cache.add(_day_key("search-alert", user), 1, 60 * 60 * 26):
                log_event(user, "search_blocked", f"Over {SEARCHES_PER_DAY} searches today.", request, alert_staff=True)
            return render(
                request,
                "app/security_notice.html",
                {
                    "title": "Searching is paused until tomorrow",
                    "message": f"You've run over {SEARCHES_PER_DAY:,} searches today. To protect the property data, searching pauses until tomorrow. Contact us if you need more.",
                },
                status=429,
            )
        return None

    def _needs_two_factor(self, request, user):
        from .security import two_factor_for

        required = user.is_staff and getattr(settings, "STAFF_SECURITY", False)
        return required and two_factor_for(user) is None

    def _after(self, request, response):
        user = getattr(request, "user", None)
        if (
            user is None
            or not user.is_authenticated
            or response.status_code != 200
            or not EXPORT_PATHS.match(request.path)
        ):
            return
        disposition = response.headers.get("Content-Disposition", "")
        if "attachment" not in disposition:
            return
        content = getattr(response, "content", b"") if not getattr(response, "streaming", False) else b""
        rows = max(0, content.count(b"\n") - 1) if b".csv" in disposition.encode() else 0
        log_event(user, "export", f"{request.path} · {rows:,} rows", request, alert_staff=rows >= BIG_EXPORT_ROWS)
