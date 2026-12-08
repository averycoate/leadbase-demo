"""Cloudflare Turnstile check on sign-up."""

import json
import logging
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings

from .ratelimit import client_ip

VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
log = logging.getLogger(__name__)


def enabled():
    return bool(settings.TURNSTILE_SITE_KEY and settings.TURNSTILE_SECRET_KEY)


def passed(request, token=None):
    """Ask Cloudflare whether the token the page got is real. If Cloudflare can't be reached the
    answer is no: better to ask someone to try again than to let bots through."""
    token = request.POST.get("cf-turnstile-response", "") if token is None else token
    if not token:
        return False
    data = urlencode(
        {"secret": settings.TURNSTILE_SECRET_KEY, "response": token, "remoteip": client_ip(request)}
    ).encode()
    try:
        with urlopen(Request(VERIFY_URL, data=data), timeout=8) as response:
            return bool(json.load(response).get("success"))
    except (OSError, ValueError) as error:
        log.warning("Turnstile check failed: %s", error)
        return False
