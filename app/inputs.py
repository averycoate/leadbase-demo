from decimal import Decimal

from django.utils.dateparse import parse_date as django_parse_date

MAX_MONEY = Decimal("1000000000")


def parse_date(value):
    """Like Django's parse_date, but a date-looking value that isn't a real date (2026-13-45)
    gives None instead of an error."""

    try:
        return django_parse_date(value) if value else None
    except (TypeError, ValueError):
        return None


def plain_number(value):
    """Decimal("118000.00") -> "118000" for a form box ("" when there isn't one)."""
    if value in (None, ""):
        return ""
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text
