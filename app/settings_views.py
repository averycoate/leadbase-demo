"""Settings pages."""

import csv
import io
import re
import zoneinfo
from datetime import timedelta
from urllib.parse import urlencode

from django.contrib.auth import logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .deal_calculations import ANALYSIS_TYPES, DEFAULTS as DEAL_DEFAULTS, FIELDS as DEAL_FIELDS, parse_number
from .models import DealAnalysis, UserSettings

DELETION_GRACE_DAYS = 7
DELETE_PHRASE = "DELETE MY ACCOUNT"
DEAL_DEFAULT_FIELDS = [
    "buyer_percent",
    "vacancy_percent",
    "management_percent",
    "maintenance_percent",
    "capex_percent",
    "down_payment_percent",
    "interest_rate",
    "loan_term_years",
]


def user_prefs(user):
    prefs, _created = UserSettings.objects.get_or_create(user=user)
    return prefs


def preferred_page_size(user, allowed, fallback):
    if not user.is_authenticated:
        return fallback
    wanted = user_prefs(user).page_size
    return min(sorted(allowed), key=lambda size: (abs(size - wanted), -size))


def _redirect_with_message(name, message):
    return redirect(f"{reverse(name)}?{urlencode({'message': message})}")


@login_required(login_url="login")
def account(request):
    user = request.user
    errors, password_form = {}, PasswordChangeForm(user)
    if request.method == "POST":
        action = request.POST.get("action")
        prefs = user_prefs(user)
        if action == "cancel_email":
            prefs.pending_email = ""
            prefs.save(update_fields=["pending_email"])
            return _redirect_with_message("settings", "Email change canceled. Your email stays the same.")
        if action == "resend_email" and prefs.pending_email:
            return _request_email_change(request, user, prefs.pending_email)
        if action == "password":
            password_form = PasswordChangeForm(user, request.POST)
            if password_form.is_valid():
                password_form.save()
                update_session_auth_hash(request, user)
                from .security import log_out_everywhere

                log_out_everywhere(user, keep_session_key=request.session.session_key)
                from .hardening import log_event, mark_password_ok

                mark_password_ok(request)
                log_event(user, "password_changed", "Other devices were logged out.", request, notify_user=True)
                return _redirect_with_message("settings", "Password changed. Any other devices were logged out.")
        else:
            email = request.POST.get("email", "").strip()
            try:
                if email:
                    validate_email(email)
                if len(email) > 254:
                    raise ValidationError("too long")
            except ValidationError:
                errors["email"] = "That doesn't look like a valid email address."
            if not errors and email and User.objects.filter(email__iexact=email).exclude(pk=user.pk).exists():
                errors["email"] = "Another account already uses this email."
            if not errors and not email and user.email:
                errors["email"] = "Keep an email on your account: it's how you reset your password and get receipts."
            if not errors:
                user.first_name = request.POST.get("first_name", "").strip()[:150]
                user.last_name = request.POST.get("last_name", "").strip()[:150]
                user.save(update_fields=["first_name", "last_name"])
                if email.lower() == user.email.lower():
                    return _redirect_with_message("settings", "Account saved.")
                from .hardening import confirm_url, password_recent

                if not password_recent(request):  # changing the email is how accounts get taken over
                    errors["email"] = "To change your email, confirm your password first."
                    return render(
                        request,
                        "app/settings_account.html",
                        {
                            "errors": errors,
                            "password_form": password_form,
                            "message": "",
                            "prefs": user_prefs(user),
                            "confirm_link": confirm_url(request, "/settings/"),
                        },
                    )
                return _request_email_change(request, user, email)
    return render(
        request,
        "app/settings_account.html",
        {
            "errors": errors,
            "password_form": password_form,
            "message": request.GET.get("message", ""),
            "prefs": user_prefs(user),
        },
    )


def _request_email_change(request, user, email):
    """A new email only takes effect once its owner clicks the link we send it (app/verify.py)."""
    from .verify import _too_many, send_email_change

    if _too_many(user):
        return _redirect_with_message("settings", "That's a lot of email changes. Wait an hour and try again.")
    prefs = user_prefs(user)
    prefs.pending_email = email
    prefs.save(update_fields=["pending_email"])
    send_email_change(request, user, email)
    return _redirect_with_message(
        "settings", f"Saved. To finish changing your email, click the link we sent to {email}."
    )


COMMON_TIME_ZONES = [
    ("America/New_York", "Eastern Time (New York, Ohio, Florida)"),
    ("America/Chicago", "Central Time (Chicago, Texas)"),
    ("America/Denver", "Mountain Time (Denver)"),
    ("America/Phoenix", "Arizona (no daylight saving)"),
    ("America/Los_Angeles", "Pacific Time (Los Angeles)"),
    ("America/Anchorage", "Alaska"),
    ("Pacific/Honolulu", "Hawaii"),
]


@login_required(login_url="login")
def general(request):
    prefs = user_prefs(request.user)
    error = ""
    if request.method == "POST":
        time_zone = request.POST.get("time_zone", "")
        home_page = request.POST.get("home_page", "")
        try:
            page_size = int(request.POST.get("page_size", prefs.page_size))
        except ValueError:
            page_size = 0
        if time_zone not in zoneinfo.available_timezones():
            error = "Pick a time zone from the list."
        elif home_page not in dict(UserSettings.HOME_PAGES):
            error = "Pick a page to open after you log in."
        elif page_size not in UserSettings.PAGE_SIZES:
            error = "Pick a page size."
        elif request.POST.get("theme", "dark") not in dict(UserSettings.THEMES):
            error = "Pick dark or light."
        else:
            prefs.time_zone = time_zone
            prefs.home_page = home_page
            prefs.page_size = page_size
            prefs.theme = request.POST.get("theme", "dark")
            prefs.save(update_fields=["time_zone", "home_page", "page_size", "theme"])
            return _redirect_with_message("settingsgeneral", "Settings saved.")
    common = {name for name, _label in COMMON_TIME_ZONES}
    return render(
        request,
        "app/settings_general.html",
        {
            "prefs": prefs,
            "error": error,
            "message": request.GET.get("message", ""),
            "common_time_zones": COMMON_TIME_ZONES,
            "other_time_zones": sorted(
                zip_code for zip_code in zoneinfo.available_timezones() if zip_code not in common and "/" in zip_code
            ),
            "home_pages": UserSettings.HOME_PAGES,
            "page_sizes": UserSettings.PAGE_SIZES,
            "themes": UserSettings.THEMES,
            "local_now": timezone.localtime(),
        },
    )


@login_required(login_url="login")
@require_POST
def tour_done(request):
    prefs = user_prefs(request.user)
    if not prefs.tutorial_seen:
        prefs.tutorial_seen = True
        prefs.save(update_fields=["tutorial_seen"])
    return JsonResponse({"ok": True})


@login_required(login_url="login")
def help_page(request):
    return render(request, "app/settings_help.html")


def deal_starting_values(user):
    values = dict(DEAL_DEFAULTS)
    if user.is_authenticated:
        values.update(
            {k: v for k, v in user_prefs(user).deal_defaults.items() if k in DEAL_FIELDS or k == "buyer_rule"}
        )
    return values


@login_required(login_url="login")
def deal_settings(request):
    prefs = user_prefs(request.user)
    errors = {}
    if request.method == "POST":
        values = {}
        for key in DEAL_DEFAULT_FIELDS:
            text = request.POST.get(key, "").strip()
            label, _kind, low, high = DEAL_FIELDS[key]
            try:
                number = parse_number(text)
            except ValueError:
                errors[key] = "Enter a number."
                continue
            if number is not None and not (low <= number <= high):
                errors[key] = f"Must be between {low} and {high}."
                continue
            # Saved even when empty: an empty box means "start this field blank".
            values[key] = text.replace("%", "").replace(",", "").strip() if number is not None else ""
        deal_type = request.POST.get("deal_type") if request.POST.get("deal_type") in dict(ANALYSIS_TYPES) else "flip"
        if not errors:
            prefs.deal_defaults = values
            prefs.deal_type = deal_type
            prefs.save(update_fields=["deal_defaults", "deal_type"])
            return _redirect_with_message("settingsdeals", "Settings saved.")
    current = deal_starting_values(request.user)
    fields = [
        {
            "key": key,
            "label": DEAL_FIELDS[key][0],
            "kind": DEAL_FIELDS[key][1],
            "value": request.POST.get(key, current.get(key, "")) if request.method == "POST" else current.get(key, ""),
            "built_in": DEAL_DEFAULTS.get(key, ""),
            "error": errors.get(key, ""),
        }
        for key in DEAL_DEFAULT_FIELDS
    ]
    return render(
        request,
        "app/settings_deals.html",
        {
            "prefs": prefs,
            "fields": fields,
            "analysis_types": ANALYSIS_TYPES,
            "message": request.GET.get("message", ""),
            "errors": errors,
        },
    )


def _csv_text(rows):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    for row in rows:
        # Cells starting with = + - @ could run as formulas in Excel; prefix them so they stay text.
        writer.writerow(
            ["'" + str(cell) if isinstance(cell, str) and cell[:1] in ("=", "+", "-", "@") else cell for cell in row]
        )
    return buffer.getvalue()


def delete_user_data(user):
    """Erase the user and everything that's theirs. Shared property records stay
    (other users' searches use them)."""
    user.delete()


def delete_due_accounts():
    """Delete accounts whose grace period is over. Returns how many."""
    due = UserSettings.objects.filter(delete_after__lte=timezone.now()).select_related("user")
    count = 0
    for prefs in due:
        delete_user_data(prefs.user)
        count += 1
    return count


@login_required(login_url="login")
def delete_account(request):
    """Step 1 explains; step 2 asks for your password, your username and a typed phrase.
    Then the account is scheduled for deletion in DELETION_GRACE_DAYS days, and you can
    cancel any time before that."""
    user = request.user
    prefs = user_prefs(user)
    step = request.GET.get("step") == "2" or request.method == "POST"
    errors = {}
    if request.method == "POST" and not prefs.delete_after:
        if not user.check_password(request.POST.get("password", "")):
            errors["password"] = "That's not your password."
        if request.POST.get("username", "").strip() != user.username:
            errors["username"] = "Type your username exactly."
        if re.sub(r"\s+", " ", request.POST.get("phrase", "")).strip() != DELETE_PHRASE:
            errors["phrase"] = f"Type {DELETE_PHRASE} exactly (in capitals)."
        if request.POST.get("understand") != "on":
            errors["understand"] = "Tick the box to confirm you understand."
        if not errors:
            prefs.deletion_requested_at = timezone.now()
            prefs.delete_after = timezone.now() + timedelta(days=DELETION_GRACE_DAYS)
            prefs.save(update_fields=["deletion_requested_at", "delete_after"])
            return redirect("deleteaccount")
    return render(
        request,
        "app/settings_delete.html",
        {
            "prefs": prefs,
            "step": step,
            "errors": errors,
            "phrase": DELETE_PHRASE,
            "grace_days": DELETION_GRACE_DAYS,
            "analyses": DealAnalysis.objects.filter(user=user).count(),
        },
    )


@login_required(login_url="login")
@require_POST
def cancel_account_deletion(request):
    prefs = user_prefs(request.user)
    prefs.deletion_requested_at = prefs.delete_after = None
    prefs.save(update_fields=["deletion_requested_at", "delete_after"])
    return _redirect_with_message("settings", "Account deletion canceled. Nothing was deleted.")


@login_required(login_url="login")
@require_POST
def delete_account_now(request):
    """After scheduling, you can skip the wait (password asked again)."""
    prefs = user_prefs(request.user)
    if not prefs.delete_after or not request.user.check_password(request.POST.get("password", "")):
        return redirect(f"{reverse('deleteaccount')}?wrong=1")
    user = request.user
    logout(request)
    delete_user_data(user)
    return render(request, "app/account_deleted.html")
