from django import template

register = template.Library()


@register.filter
def pretty(value):
    if isinstance(value, str) and "_" in value and " " not in value:
        return value.replace("_", " ").capitalize()
    if isinstance(value, str) and value.islower() and value.isalpha():
        return value.capitalize()
    return value


@register.simple_tag
def advanced_filter_sections():
    from app.filter_panel import SECTIONS

    return SECTIONS
