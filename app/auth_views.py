from django.conf import settings
from django.contrib.auth import authenticate, login
from django.contrib.auth.models import User
from django.core.mail import send_mail
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from . import botcheck, security
from .hardening import log_event
from .legal import record_acceptance
from .models import AccountVerification
from .ratelimit import client_ip, over_limit
from .security import BOT_CHECK_AFTER, failures
from .settings_views import user_prefs
from .verify import AFTER_KEY as VERIFY_NEXT, RegisterForm, send_email_link

SIGNUPS_PER_HOUR = 5  # per connection


def login_view(request):
    # Where to go after logging in: the page that asked for login (?next=), if it's ours.
    next_url = request.POST.get("next") or request.GET.get("next", "")
    if not url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        next_url = ""
    error = ""
    username = ""
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        if security.locked(request, username):
            error = "Too many wrong passwords. Wait 15 minutes and try again, or reset your password."
        elif (
            botcheck.enabled()
            and security.failures(request, username) >= security.BOT_CHECK_AFTER
            and not botcheck.passed(request)
        ):
            error = "Please complete the check below, then log in again."
        else:
            user = authenticate(request, username=username, password=password)
            if user is not None:
                security.clear_failures(request, username)
                if security.two_factor_for(user):
                    # Two-step login: the password was right; now ask for the code.
                    request.session.cycle_key()
                    request.session.update(
                        {
                            security.PENDING_USER: user.pk,
                            security.PENDING_BACKEND: user.backend,
                            security.PENDING_AT: timezone.now().timestamp(),
                            security.PENDING_NEXT: next_url,
                            security.PENDING_TRIES: 0,
                        }
                    )
                    return redirect("loginverify")
                return _finish_login(request, user, user.backend, next_url)
            security.record_failure(request, username)
            if security.locked(request, username):  # just hit the limit: tell the account's owner once
                person = User.objects.filter(username__iexact=username).first()
                log_event(
                    person,
                    "login_locked",
                    f"Login paused for 15 minutes for “{username[:60]}”.",
                    request,
                    notify_user=person is not None,
                )
            error = "That username and password don't match. Please try again."
    kicked = request.method == "GET" and (request.GET.get("elsewhere") == "1" or security_was_kicked(request))

    needs_check = (
        botcheck.enabled()
        and bool(username or request.method == "POST")
        and failures(request, username) >= BOT_CHECK_AFTER
    )
    return render(
        request,
        "app/login.html",
        {
            "error": error,
            "username": username,
            "next": next_url,
            "kicked": kicked,
            "turnstile_key": settings.TURNSTILE_SITE_KEY if needs_check else "",
        },
    )


def security_was_kicked(request):
    return security.was_kicked(request)


def _finish_login(request, user, backend, next_url):
    """Log in, unless this account is logged in somewhere else: then ask first (one login, one place at a time)."""

    others = security.other_logins(user)
    if others:
        request.session.cycle_key()
        request.session.update(
            {
                security.ELSEWHERE_PENDING: user.pk,
                security.PENDING_BACKEND: backend,
                security.PENDING_AT: timezone.now().timestamp(),
                security.PENDING_NEXT: next_url,
            }
        )
        return render(request, "app/login_elsewhere.html", {"other": others[0], "count": len(others)})
    login(request, user, backend=backend)
    return redirect(next_url or user_prefs(user).home_page)


def login_elsewhere(request):
    """Continue (log out everywhere else and log in here) or cancel."""

    pending = request.session.get(security.ELSEWHERE_PENDING)
    started = request.session.get(security.PENDING_AT, 0)
    user = User.objects.filter(pk=pending, is_active=True).first() if pending else None
    if (
        request.method != "POST"
        or user is None
        or timezone.now().timestamp() - started > security.ELSEWHERE_SECONDS
        or request.POST.get("action") != "continue"
    ):
        for key in (security.ELSEWHERE_PENDING, security.PENDING_BACKEND, security.PENDING_AT, security.PENDING_NEXT):
            request.session.pop(key, None)
        return redirect("login")
    backend = request.session.get(security.PENDING_BACKEND)
    next_url = request.session.get(security.PENDING_NEXT, "")
    for key in (security.ELSEWHERE_PENDING, security.PENDING_BACKEND, security.PENDING_AT, security.PENDING_NEXT):
        request.session.pop(key, None)
    login(request, user, backend=backend)
    ended = security.end_other_logins(user, request.session.session_key)
    log_event(
        user,
        "login_elsewhere",
        f"{ended} other device{'s' if ended != 1 else ''} logged out.",
        request,
        notify_user=True,
    )
    return redirect(next_url or user_prefs(user).home_page)


def login_verify(request):
    """The second step of logging in: a code from the authenticator app, or a backup code."""

    pending = request.session.get(security.PENDING_USER)
    started = request.session.get(security.PENDING_AT, 0)
    if not pending or timezone.now().timestamp() - started > security.PENDING_SECONDS:
        for key in (
            security.PENDING_USER,
            security.PENDING_BACKEND,
            security.PENDING_AT,
            security.PENDING_NEXT,
            security.PENDING_TRIES,
        ):
            request.session.pop(key, None)
        return render(request, "app/login_verify.html", {"expired": True})
    user = User.objects.filter(pk=pending, is_active=True).first()
    two_factor = security.two_factor_for(user)
    error = ""
    if request.method == "POST" and user is not None and two_factor is not None:
        used = security.verify(two_factor, request.POST.get("code", ""))
        if used:
            backend = request.session.get(security.PENDING_BACKEND)
            next_url = request.session.get(security.PENDING_NEXT, "")
            for key in (
                security.PENDING_USER,
                security.PENDING_BACKEND,
                security.PENDING_AT,
                security.PENDING_NEXT,
                security.PENDING_TRIES,
            ):
                request.session.pop(key, None)
            response = _finish_login(request, user, backend, next_url)
            if used == "backup":
                left = len(two_factor.backup_codes)
                log_event(
                    user,
                    "backup_code_used",
                    f"{left} backup codes left. If you lost your phone, set up two-step login again.",
                    request,
                    notify_user=True,
                )
            return response
        tries = request.session.get(security.PENDING_TRIES, 0) + 1
        request.session[security.PENDING_TRIES] = tries
        if tries >= security.MAX_CODE_TRIES:
            request.session.pop(security.PENDING_USER, None)
            return render(request, "app/login_verify.html", {"expired": True, "too_many": True})
        error = "That code didn't work. Check the time on your phone is right, and use the newest code."
    return render(request, "app/login_verify.html", {"error": error, "expired": user is None or two_factor is None})


def register(request):
    # ?next= works like on the login page.
    next_url = request.POST.get("next") or request.GET.get("next", "")
    if not url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        next_url = ""

    if request.method == "POST":
        form = RegisterForm(request.POST)
        agreed = request.POST.get("agree") == "on"
        if over_limit(f"register:{client_ip(request)}", SIGNUPS_PER_HOUR):
            form.add_error(None, "Too many new accounts from this connection. Try again in an hour.")
        elif botcheck.enabled() and not botcheck.passed(request):
            form.add_error(
                None,
                "We couldn't confirm you're a person. Wait for the check above the button to finish, then try again.",
            )
        if not agreed:
            form.add_error(None, "Please agree to the Terms of Service and Privacy Policy to create an account.")
        if agreed and form.is_valid() and User.objects.filter(email__iexact=form.cleaned_data["email"]).exists():
            # Don't reveal that the email has an account; show the normal next step and notify the owner.
            _tell_owner_about_signup(request, form.cleaned_data["email"])
            return render(request, "app/register_check_email.html", {"email": form.cleaned_data["email"]})
        if agreed and form.is_valid():
            user = form.save()

            record_acceptance(user)
            # Confirm it's a real person: a link by email.
            AccountVerification.objects.create(user=user)
            login(request, user)
            send_email_link(request, user)
            if next_url:
                request.session[VERIFY_NEXT] = next_url
            return redirect("verify")
    else:
        form = RegisterForm()

    return render(
        request,
        "app/register.html",
        {
            "form": form,
            "next": next_url,
            "turnstile_key": settings.TURNSTILE_SITE_KEY if botcheck.enabled() else "",
        },
    )


def _tell_owner_about_signup(request, email):
    """Someone tried to sign up with an email that already has an account: let its owner know (at most once an hour)."""

    if over_limit(f"signup-taken:{email.lower()}", 1):
        return
    user = User.objects.filter(email__iexact=email).first()
    if user is None:
        return
    site = settings.SITE_URL
    send_mail(
        "Someone tried to sign up with your email",
        f"Hi {user.first_name or user.username},\n\nSomeone just tried to create a new LeadBase RE account with this email "
        f"address. You already have an account, so nothing was created.\n\nIf it was you, log in here: {site}{reverse('login')}\n"
        f"Forgot your password? Reset it here: {site}{reverse('passwordreset')}\n\nIf it wasn't you, you can ignore this email.\n\n"
        "The LeadBase RE team",
        None,
        [user.email],
        fail_silently=True,
    )
