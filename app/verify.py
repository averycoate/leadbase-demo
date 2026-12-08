"""Confirming new accounts by email link."""

from datetime import timedelta
from urllib.parse import urlencode

from django import forms
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django.core import signing
from django.core.cache import cache
from django.core.mail import send_mail
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from .hardening import log_event
from .models import AccountVerification, UserSettings

LINK_SALT = "leadbase.verify-email"
LINK_DAYS = 3
SENDS_PER_HOUR = 5
AFTER_KEY = "verify_next"
TEST_KEY = "verify_test"  # DEBUG only: the latest link, shown on the page
OPEN_PATHS = (
    "/verify",
    "/landing",
    "/app/",
    "/manifest.webmanifest",
    "/sw.js",
    "/offline",
    "/logout",
    "/legal",
    "/static",
    "/media",
    "/favicon.ico",
    "/password-reset",
    "/about",
)


class RegisterForm(UserCreationForm):
    email = forms.EmailField(label="Email", help_text="We'll email you a link to confirm it's you.")

    class Meta(UserCreationForm.Meta):
        fields = ("username", "email")

    field_order = ["username", "email", "password1", "password2"]

    def clean_email(self):
        # (An email that already has an account is handled by the sign-up view without saying so on the page,
        # so nobody can use sign-up to find out who has an account: see auth_views.register.)
        return self.cleaned_data["email"].strip()

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        if commit:
            user.save()
        return user


def needs_verifying(user):
    if not user.is_authenticated or user.is_staff:
        return False
    return AccountVerification.objects.filter(user=user, verified_at__isnull=True).exists()


class VerifyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path
        if (
            path != "/"
            and not path.startswith(OPEN_PATHS)
            and request.user.is_authenticated
            and needs_verifying(request.user)
        ):
            if request.headers.get("Accept", "").startswith("application/json") or request.headers.get(
                "X-Requested-With"
            ):
                return JsonResponse(
                    {"ok": False, "error": "Confirm your email first.", "verify_url": "/verify/"}, status=403
                )
            if request.method == "GET" and AFTER_KEY not in request.session:
                request.session[AFTER_KEY] = request.get_full_path()
            return redirect("verify")
        return self.get_response(request)


UNCONFIRMED_DAYS = 7


def delete_unconfirmed(now=None):
    """Accounts that never confirmed their email are deleted after UNCONFIRMED_DAYS, so nobody can sit on
    someone else's email address. Never staff."""

    cutoff = (now or timezone.now()) - timedelta(days=UNCONFIRMED_DAYS)
    old = AccountVerification.objects.filter(
        verified_at__isnull=True, created_at__lt=cutoff, user__is_staff=False
    ).values_list("user_id", flat=True)
    deleted = 0
    for user in User.objects.filter(pk__in=list(old)):
        user.delete()
        deleted += 1
    return deleted


def _too_many(user):
    key = f"verify-sends:{user.pk}"
    sent = cache.get(key, 0)
    if sent >= SENDS_PER_HOUR:
        return True
    cache.set(key, sent + 1, 3600)
    return False


def send_email_link(request, user):
    token = signing.dumps({"u": user.pk, "e": user.email.lower()}, salt=LINK_SALT)
    link = settings.SITE_URL + reverse("verifyemail", args=[token])
    name = user.first_name or user.username
    send_mail(
        "Confirm your LeadBase RE account",
        f"Hi {name},\n\nClick this link to confirm your email and start using LeadBase RE:\n\n{link}\n\n"
        f"The link works for {LINK_DAYS} days. If you didn't make an account, ignore this email.",
        None,
        [user.email],
        fail_silently=True,
    )
    if settings.DEBUG:
        request.session[TEST_KEY] = {"link": link}


CHANGE_SALT = "leadbase.change-email"


def send_email_change(request, user, new_email):
    """A new email only replaces the old one once its owner clicks this link.
    The old address is told, so a stolen login can't quietly take over the account."""
    token = signing.dumps({"u": user.pk, "e": new_email.lower()}, salt=CHANGE_SALT)
    link = settings.SITE_URL + reverse("confirmemailchange", args=[token])
    name = user.first_name or user.username
    send_mail(
        "Confirm your new email for LeadBase RE",
        f"Hi {name},\n\nClick this link to use {new_email} for your LeadBase RE account:\n\n{link}\n\n"
        f"The link works for {LINK_DAYS} days. If you didn't ask for this, ignore this email.",
        None,
        [new_email],
        fail_silently=True,
    )
    if user.email and user.email.lower() != new_email.lower():
        send_mail(
            "Your LeadBase RE email is being changed",
            f"Hi {name},\n\nSomeone (hopefully you) asked to change your LeadBase RE email to {new_email}. "
            f"Nothing changes until that address confirms it.\n\nIf this wasn't you, change your password now "
            f"in Settings → Account, and turn on two-step login in Settings → Security.",
            None,
            [user.email],
            fail_silently=True,
        )
    if settings.DEBUG:
        request.session[TEST_KEY] = {"link": link}


def confirm_email_change(request, token):
    """The link from send_email_change. Works logged out too."""
    try:
        data = signing.loads(token, salt=CHANGE_SALT, max_age=LINK_DAYS * 86400)
    except signing.BadSignature:
        return render(
            request,
            "app/verify_done.html",
            {"problem": "This link has expired or isn't valid. Change your email again in Settings → Account."},
        )

    user = User.objects.filter(pk=data.get("u")).first()
    prefs = UserSettings.objects.get_or_create(user=user)[0] if user else None
    if prefs is None or prefs.pending_email.lower() != data.get("e"):
        return render(
            request, "app/verify_done.html", {"problem": "This email change was canceled or replaced by a newer one."}
        )
    if User.objects.filter(email__iexact=prefs.pending_email).exclude(pk=user.pk).exists():
        return render(
            request, "app/verify_done.html", {"problem": "Another account started using this email in the meantime."}
        )
    old_email = user.email
    user.email, prefs.pending_email = prefs.pending_email, ""
    user.save(update_fields=["email"])
    prefs.save(update_fields=["pending_email"])

    log_event(user, "email_changed", f"From {old_email or '(none)'} to {user.email}.", request, notify_user=True)
    if (
        old_email and old_email.lower() != user.email.lower()
    ):  # tell the old address too, in case someone took over the account
        send_mail(
            "LeadBase RE: your email was changed",
            f"The email on your LeadBase RE account ({user.username}) was changed to {user.email}.\n\n"
            "If you didn't do this, reply to this email or use the Contact page right away.",
            None,
            [old_email],
            fail_silently=True,
        )
    # Clicking the link also proves a brand-new account is real.
    AccountVerification.objects.filter(user=user, verified_at__isnull=True).update(
        verified_at=timezone.now(), method="email"
    )
    if request.user.is_authenticated and request.user.pk == user.pk:
        return redirect(reverse("settings") + "?" + urlencode({"message": f"Email changed to {user.email}."}))
    return render(request, "app/verify_done.html", {"problem": "", "changed": user.email})


def _verified(request, verification, method):
    verification.verified_at = timezone.now()
    verification.method = method
    verification.save(update_fields=["verified_at", "method"])
    request.session.pop(TEST_KEY, None)
    after = request.session.pop(AFTER_KEY, "") or "/listbuilder/"
    return redirect(after if after.startswith("/") and not after.startswith("//") else "/listbuilder/")


@login_required(login_url="login")
def verify_page(request):
    verification = AccountVerification.objects.filter(user=request.user).first()
    if verification is None or verification.verified_at:
        return redirect("/listbuilder/")
    error, notice = "", ""
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "resend":
            if _too_many(request.user):
                error = "That's a lot of tries. Wait an hour and try again."
            else:
                send_email_link(request, request.user)
                notice = f"Sent a new link to {request.user.email}."
        elif action == "change_email":
            email = request.POST.get("email", "").strip()
            try:
                forms.EmailField().clean(email)
            except forms.ValidationError:
                error = "Enter a valid email address."
            else:
                if User.objects.filter(email__iexact=email).exclude(pk=request.user.pk).exists():
                    error = "There's already an account with this email."
                elif _too_many(request.user):
                    error = "That's a lot of tries. Wait an hour and try again."
                else:
                    request.user.email = email
                    request.user.save(update_fields=["email"])
                    send_email_link(request, request.user)
                    notice = f"Sent a link to {email}."
    return render(
        request,
        "app/verify.html",
        {
            "email": request.user.email,
            "error": error,
            "notice": notice,
            "test": request.session.get(TEST_KEY) if settings.DEBUG else None,
            "link_days": LINK_DAYS,
        },
    )


def verify_email(request, token):
    """The link in the email. Works even if you open it logged out (or on another device)."""
    try:
        data = signing.loads(token, salt=LINK_SALT, max_age=LINK_DAYS * 86400)
    except signing.SignatureExpired:
        return render(
            request, "app/verify_done.html", {"problem": "This link has expired. Log in and we'll send a new one."}
        )
    except signing.BadSignature:
        return render(
            request, "app/verify_done.html", {"problem": "This link isn't valid. Log in and we'll send a new one."}
        )
    user = User.objects.filter(pk=data.get("u")).first()
    verification = AccountVerification.objects.filter(user=user).first() if user else None
    if user is None or user.email.lower() != data.get("e") or verification is None:
        return render(
            request,
            "app/verify_done.html",
            {"problem": "This link is for an older email address. Log in and we'll send a new one."},
        )
    if verification.verified_at is None:
        if request.user.is_authenticated and request.user.pk == user.pk:
            return _verified(request, verification, "email")
        verification.verified_at = timezone.now()
        verification.method = "email"
        verification.save(update_fields=["verified_at", "method"])
    if request.user.is_authenticated and request.user.pk == user.pk:
        return redirect("/listbuilder/")
    return render(request, "app/verify_done.html", {"problem": ""})
