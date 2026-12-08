from urllib.parse import urlencode, urlparse

from django.conf import settings
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse, reverse_lazy

from . import security
from .hardening import log_event
from .models import TwoFactor
from .ratelimit import client_ip, over_limit

SETUP_SECRET = "2fa_setup_secret"


def _back_to_security(message="", error=""):
    query = {key: value for key, value in (("message", message), ("error", error)) if value}
    return redirect(reverse("settingssecurity") + ("?" + urlencode(query) if query else ""))


def _two_factor_required(request):
    return request.user.is_staff and getattr(settings, "STAFF_SECURITY", False)


@login_required(login_url="login")
def security_settings(request):
    user = request.user
    two_factor = security.two_factor_for(user)
    message, error = request.GET.get("message", ""), request.GET.get("error", "")
    new_codes = None
    if request.method == "POST":
        action = request.POST.get("action", "")
        if action == "setup_start" and two_factor is None:
            request.session[SETUP_SECRET] = security.new_secret()
            return redirect(reverse("settingssecurity") + "?setup=1#twoStep")
        if action == "setup_confirm" and two_factor is None:
            secret = request.session.get(SETUP_SECRET)
            step = security.check_code(secret, request.POST.get("code", "")) if secret else None
            if step is None:
                return redirect(
                    reverse("settingssecurity")
                    + "?"
                    + urlencode(
                        {
                            "setup": 1,
                            "error": "That code didn't match. Check the time on your phone is right and try the newest code.",
                        }
                    )
                    + "#twoStep"
                )
            two_factor = TwoFactor.objects.create(user=user, secret=secret, last_step=step)
            request.session.pop(SETUP_SECRET, None)
            new_codes = security.new_backup_codes(two_factor)

            log_event(user, "two_factor_on", "", request)
            message = "Two-step login is on. Save your backup codes below now: they're shown only once."
        elif action in ("disable", "new_codes") and two_factor is not None:
            if action == "disable" and not user.check_password(request.POST.get("password", "")):
                return _back_to_security(error="That's not your password.")
            if not security.verify(two_factor, request.POST.get("code", "")):
                return _back_to_security(error="That code didn't work. Use your authenticator app or a backup code.")

            if action == "disable":
                if _two_factor_required(request):
                    return _back_to_security(
                        error="Two-step login is required for your account, so it can't be turned off."
                    )
                two_factor.delete()
                log_event(user, "two_factor_off", "", request, notify_user=True)
                return _back_to_security("Two-step login is off. Your password alone logs you in now.")
            new_codes = security.new_backup_codes(two_factor)
            log_event(user, "backup_codes", "", request)
            message = "New backup codes made. The old ones don't work anymore. Save these now: they're shown only once."
        elif action == "logout_others":
            count = security.log_out_everywhere(user, keep_session_key=request.session.session_key)
            return _back_to_security(
                f"Logged out of {count} other device{'s' if count != 1 else ''}."
                if count
                else "You weren't logged in anywhere else."
            )
        elif action == "logout_one":
            done = security.end_login(user, request.POST.get("id"), request.session.session_key)
            return _back_to_security("Logged out of that device." if done else "That device was already logged out.")
        elif action == "logout_all":
            security.log_out_everywhere(user)
            return redirect("login")
        else:
            return _back_to_security()

    setup_secret = request.session.get(SETUP_SECRET) if request.GET.get("setup") and two_factor is None else None
    logins = security.active_logins(user)
    for login_row in logins:
        login_row.current = login_row.session_key == request.session.session_key
    return render(
        request,
        "app/settings_security.html",
        {
            "two_factor": two_factor,
            "message": message,
            "error": error,
            "new_codes": new_codes,
            "setup_secret": security.grouped(setup_secret) if setup_secret else "",
            "setup_uri": security.setup_uri(user, setup_secret) if setup_secret else "",
            "backup_left": len(two_factor.backup_codes) if two_factor else 0,
            "logins": logins,
            "required": _two_factor_required(request),
            "events": list(user.security_events.all()[:12]),
        },
    )


class _Reset(auth_views.PasswordResetView):
    """At most 5 reset emails an hour per connection and 3 per account. Over that, the page looks the
    same (it never says whether an account exists) but no email goes out."""

    def form_valid(self, form):
        value = form.cleaned_data.get("email", "").strip().lower()
        if over_limit(f"reset-ip:{client_ip(self.request)}", 5) or over_limit(f"reset-account:{value}", 3):
            return redirect(self.get_success_url())
        # Links in emails always use SITE_URL, never the request's host,
        # so nobody can trick the site into emailing a reset link that points at their server.

        site = urlparse(settings.SITE_URL)
        form.save(
            domain_override=site.netloc,
            use_https=site.scheme == "https",
            token_generator=self.token_generator,
            from_email=self.from_email,
            email_template_name=self.email_template_name,
            subject_template_name=self.subject_template_name,
            request=self.request,
            html_email_template_name=self.html_email_template_name,
            extra_email_context=self.extra_email_context,
        )
        return redirect(self.get_success_url())


# Password reset: Django's built-in flow with custom pages; accepts a username too.
password_reset = _Reset.as_view(
    template_name="app/password_reset_form.html",
    email_template_name="app/password_reset_email.txt",
    subject_template_name="app/password_reset_subject.txt",
    form_class=security.ResetForm,
    success_url=reverse_lazy("passwordresetdone"),
)
password_reset_done = auth_views.PasswordResetDoneView.as_view(
    template_name="app/password_reset_done.html",
    extra_context={"test_mode": settings.DEBUG, "hours": settings.PASSWORD_RESET_TIMEOUT // 3600},
)


class _ResetConfirm(auth_views.PasswordResetConfirmView):
    def form_valid(self, form):
        response = super().form_valid(form)
        security.log_out_everywhere(form.user)  # a reset ends every other login

        log_event(form.user, "password_reset", "Every device was logged out.", self.request, notify_user=True)
        return response


password_reset_confirm = _ResetConfirm.as_view(
    template_name="app/password_reset_confirm.html", success_url=reverse_lazy("passwordresetcomplete")
)
password_reset_complete = auth_views.PasswordResetCompleteView.as_view(template_name="app/password_reset_complete.html")
