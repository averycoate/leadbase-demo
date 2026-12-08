from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from .hardening import mark_password_ok
from .ratelimit import over_limit


@login_required(login_url="login")
def confirm_password(request):
    next_url = request.POST.get("next") or request.GET.get("next") or "/"
    if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        next_url = "/"
    error = ""
    if request.method == "POST":
        if over_limit(f"confirm-pw:{request.user.pk}", 10, 15 * 60):
            error = "Too many tries. Wait 15 minutes."
        elif request.user.check_password(request.POST.get("password", "")):
            mark_password_ok(request)
            return redirect(next_url)
        else:
            error = "That's not your password."
    return render(request, "app/confirm_password.html", {"next": next_url, "error": error})
