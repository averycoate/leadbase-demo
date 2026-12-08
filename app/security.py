"""Two-step login, login sessions and login throttling."""

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote, urlencode

from django import forms
from django.conf import settings as django_settings
from django.contrib.auth import SESSION_KEY, get_user_model
from django.contrib.auth.forms import PasswordResetForm
from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.db.models import Q
from django.dispatch import receiver
from django.shortcuts import redirect
from django.utils import timezone

from .models import LoginSession, TwoFactor

ISSUER = "LeadBase RE"
STEP_SECONDS = 30
BACKUP_CODE_COUNT = 10
# Password guessing: after this many wrong passwords for a username (or from one address)
# in LOCK_SECONDS, logins are refused until the time is up.
MAX_FAILURES = 8
LOCK_SECONDS = 15 * 60
MAX_CODE_TRIES = 5  # wrong 2FA codes before the password is required again
PENDING_SECONDS = 5 * 60  # time to type the code after the password


def new_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _code(secret, step):
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{number % 1_000_000:06d}"


def current_step(now=None):
    return int((now if now is not None else time.time()) // STEP_SECONDS)


def check_code(secret, code, last_step=0, now=None):
    """The time step the code belongs to (one window either side, for clock drift), or None."""
    code = "".join(ch for ch in (code or "") if ch.isdigit())
    if len(code) != 6:
        return None
    step = current_step(now)
    for candidate in (step - 1, step, step + 1):
        if candidate > last_step and hmac.compare_digest(_code(secret, candidate), code):
            return candidate
    return None


def setup_uri(user, secret):
    label = quote(f"{ISSUER}:{user.username}")
    return f"otpauth://totp/{label}?" + urlencode(
        {"secret": secret, "issuer": ISSUER, "digits": 6, "period": STEP_SECONDS}
    )


def grouped(secret):
    return " ".join(secret[i : i + 4] for i in range(0, len(secret), 4))


BACKUP_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no 0/o, 1/l/i


def _hash_backup(code):
    return hashlib.sha256(("backup:" + code.replace("-", "").replace(" ", "").lower()).encode()).hexdigest()


def new_backup_codes(two_factor):
    """Make a fresh set (the old ones stop working). Returns them in plain text, to show once."""
    codes = ["".join(secrets.choice(BACKUP_ALPHABET) for _ in range(8)) for _ in range(BACKUP_CODE_COUNT)]
    codes = [f"{code[:4]}-{code[4:]}" for code in codes]
    two_factor.backup_codes = [_hash_backup(code) for code in codes]
    two_factor.save(update_fields=["backup_codes"])
    return codes


def verify(two_factor, code):
    """Check an authenticator code or a backup code. Uses it up. Returns "code", "backup" or ""."""
    step = check_code(two_factor.secret, code, two_factor.last_step)
    if step is not None:
        two_factor.last_step = step
        two_factor.save(update_fields=["last_step"])
        return "code"
    hashed = _hash_backup(code or "")
    if hashed in two_factor.backup_codes:
        two_factor.backup_codes = [backup_code for backup_code in two_factor.backup_codes if backup_code != hashed]
        two_factor.save(update_fields=["backup_codes"])
        return "backup"
    return ""


def two_factor_for(user):
    return TwoFactor.objects.filter(user=user).first() if user is not None and user.pk else None


def _lockout_keys(request, username):
    return [
        f"login-fail:user:{(username or '').lower()}",
        f"login-fail:ip:{request.META.get('REMOTE_ADDR') or 'unknown'}",
    ]


BOT_CHECK_AFTER = 3  # wrong passwords before the login page also asks for the Cloudflare bot check


def failures(request, username):
    return max((cache.get(key) or 0) for key in _lockout_keys(request, username))


def locked(request, username):
    return any((cache.get(key) or 0) >= MAX_FAILURES for key in _lockout_keys(request, username))


def record_failure(request, username):
    for key in _lockout_keys(request, username):
        cache.add(key, 0, LOCK_SECONDS)
        try:
            cache.incr(key)
        except ValueError:
            cache.set(key, 1, LOCK_SECONDS)


def clear_failures(request, username):
    cache.delete_many(_lockout_keys(request, username))


def describe_device(user_agent):
    ua = user_agent or ""
    browser = next(
        (
            name
            for key, name in (
                ("Edg/", "Edge"),
                ("OPR/", "Opera"),
                ("Firefox/", "Firefox"),
                ("Chrome/", "Chrome"),
                ("Safari/", "Safari"),
            )
            if key in ua
        ),
        "A browser",
    )
    system = next(
        (
            name
            for key, name in (
                ("iPhone", "iPhone"),
                ("iPad", "iPad"),
                ("Android", "Android"),
                ("Windows", "Windows"),
                ("Mac OS X", "Mac"),
                ("CrOS", "Chromebook"),
                ("Linux", "Linux"),
            )
            if key in ua
        ),
        "",
    )
    return f"{browser} on {system}" if system else browser


@receiver(user_logged_in)
def _remember_login(sender, request, user, **kwargs):
    if request is None or not hasattr(request, "session"):
        return
    if not request.session.session_key:
        request.session.save()
    LoginSession.objects.create(
        user=user,
        session_key=request.session.session_key,
        device=describe_device(request.headers.get("User-Agent", ""))[:120],
        ip=request.META.get("REMOTE_ADDR") or None,
    )


@receiver(user_logged_out)
def _forget_login(sender, request, user, **kwargs):
    if request is not None and getattr(request, "session", None) is not None and request.session.session_key:
        LoginSession.objects.filter(session_key=request.session.session_key).delete()


def active_logins(user):
    live = set(
        Session.objects.filter(
            expire_date__gt=timezone.now(), session_key__in=LoginSession.objects.filter(user=user).values("session_key")
        ).values_list("session_key", flat=True)
    )
    LoginSession.objects.filter(user=user).exclude(session_key__in=live).delete()
    return list(LoginSession.objects.filter(user=user))


def log_out_everywhere(user, keep_session_key=None):
    """End every login of this person except `keep_session_key` (this device). Returns how many."""
    keys = set(LoginSession.objects.filter(user=user).values_list("session_key", flat=True))
    # Logins from before this list existed: find them by looking inside the sessions.
    for session in Session.objects.filter(expire_date__gt=timezone.now()).exclude(session_key__in=keys):
        if str(session.get_decoded().get(SESSION_KEY)) == str(user.pk):
            keys.add(session.session_key)
    keys.discard(keep_session_key)
    Session.objects.filter(session_key__in=keys).delete()
    LoginSession.objects.filter(user=user, session_key__in=keys).delete()
    return len(keys)


# One login, one place at a time: logging in while logged in elsewhere asks first, then ends the other logins.
ELSEWHERE_PENDING = "elsewhere_user"
ELSEWHERE_SECONDS = 10 * 60
KICKED_DAYS = 30


def other_logins(user, current_key=None):
    return [item for item in active_logins(user) if item.session_key != current_key]


def end_other_logins(user, keep_session_key):
    keys = [item.session_key for item in other_logins(user, keep_session_key)]
    for key in keys:
        cache.set(f"kicked:{key}", 1, KICKED_DAYS * 86400)
    return log_out_everywhere(user, keep_session_key=keep_session_key)


def was_kicked(request):
    """This browser was logged out because the account logged in somewhere else (checked once)."""

    key = request.COOKIES.get(django_settings.SESSION_COOKIE_NAME, "")
    if key and cache.get(f"kicked:{key}"):
        cache.delete(f"kicked:{key}")
        return True
    return False


class KickedMiddleware:
    """A browser whose login was ended by a login somewhere else: on its next request, send it to the login page
    with the reason (the cookie is gone after this one response, so this is the only chance)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.user.is_authenticated and request.path != "/login/" and was_kicked(request):
            return redirect("/login/?" + urlencode({"elsewhere": "1", "next": request.get_full_path()}))
        return self.get_response(request)


def end_login(user, login_id, current_key):
    login = LoginSession.objects.filter(user=user, id=login_id).exclude(session_key=current_key).first()
    if login is None:
        return False
    Session.objects.filter(session_key=login.session_key).delete()
    login.delete()
    return True


class ResetForm(PasswordResetForm):
    """Django's reset form, but you can type your username too. It never says whether an account exists."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["email"] = forms.CharField(label="Email or username", max_length=254)

    def get_users(self, email):
        value = (email or "").strip()
        users = (
            get_user_model()
            ._default_manager.filter(Q(email__iexact=value) | Q(username__iexact=value), is_active=True)
            .exclude(email="")
        )
        return (user for user in users if user.has_usable_password())


# Session keys for the second step of logging in.
PENDING_USER, PENDING_BACKEND, PENDING_AT, PENDING_NEXT, PENDING_TRIES = (
    "2fa_user",
    "2fa_backend",
    "2fa_at",
    "2fa_next",
    "2fa_tries",
)
