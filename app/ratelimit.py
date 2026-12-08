"""Simple rate limits for sign-ups and other bot targets."""

from django.core.cache import cache


def client_ip(request):
    return request.META.get("REMOTE_ADDR", "") or "unknown"


def _bump_count(key, seconds):
    """One more for `key`; the window's expiry is set by the first one only."""
    if cache.add(key, 1, seconds):
        return 1
    try:
        return cache.incr(key)
    except ValueError:  # it expired between the two calls
        cache.set(key, 1, seconds)
        return 1


def over_limit(key, limit, seconds=3600):
    return _bump_count(f"ratelimit:{key}", seconds) > limit
