import re
from pathlib import Path

from django.core.checks import Warning, register

LEGAL_TEMPLATES = ["legal_terms.html", "legal_privacy.html"]
_BLANK = re.compile(r"<mark>\s*\[([^\]]+)\]\s*</mark>")


def blanks():
    """[(template, placeholder)] still waiting to be filled in."""
    folder = Path(__file__).resolve().parent / "templates" / "app"
    found = []
    for name in LEGAL_TEMPLATES:
        path = folder / name
        if path.exists():
            text = path.read_text(encoding="utf-8")
            text = re.sub(r"{% if [^%]+%}.*?{% else %}(.*?){% endif %}", r"\1", text, flags=re.S)
            found += [(name, match) for match in sorted(set(_BLANK.findall(text)))]
    return found


@register(deploy=True)
def legal_placeholders(app_configs, **kwargs):
    missing = blanks()
    if not missing:
        return []
    listed = ", ".join(f"[{blank}] in {name}" for name, blank in missing[:12])
    return [
        Warning(
            f"The legal pages still have {len(missing)} blank(s): {listed}" + ("…" if len(missing) > 12 else ""),
            hint="Fill them in before launch (the Privacy Policy must name every service that gets people's "
            "data), and remove the Draft notes once a lawyer has reviewed them.",
            id="leadbase.W001",
        )
    ]
