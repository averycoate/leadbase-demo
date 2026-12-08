from django import template

register = template.Library()


@register.filter
def dollars(cents):
    """5000 → "$50.00"."""
    try:
        return f"${int(cents) / 100:,.2f}"
    except (TypeError, ValueError):
        return ""
