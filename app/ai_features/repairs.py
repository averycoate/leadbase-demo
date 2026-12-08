"""Repair estimates from a description, photos or a drive-by look."""

import re

from ..ai import run
from .common import INT, STR, list_of, obj, prompt

# Deal Analyzer: a rough repair estimate (from a description and/or photos), and the deal explained
REPAIRS_SYSTEM = prompt("repairs")
REPAIR_FIELDS = {"items": list_of(obj(item=STR, low=INT, high=INT)), "low": INT, "high": INT, "total": INT}
REPAIRS_SCHEMA = obj(**REPAIR_FIELDS, note=STR)
REPAIR_ITEMS = [  # (words, item, low, high): the test-mode price list
    (["roof"], "Roof", 8000, 15000),
    (["foundation", "crack"], "Foundation repair", 5000, 20000),
    (["hvac", "furnace", "ac ", "a/c", "air condition", "heat"], "Furnace / AC", 4000, 9000),
    (["kitchen"], "Kitchen update", 8000, 25000),
    (["bath"], "Bathroom update", 5000, 12000),
    (["window"], "Windows", 4000, 12000),
    (["electric", "wiring", "panel"], "Electrical", 3000, 10000),
    (["plumb", "pipe", "leak"], "Plumbing", 2000, 8000),
    (["floor", "carpet"], "Flooring", 3000, 10000),
    (["paint"], "Paint inside", 2500, 7000),
    (["water damage", "mold"], "Water damage / mold", 3000, 15000),
    (["siding", "exterior"], "Siding / exterior", 4000, 15000),
    (["fire"], "Fire damage", 15000, 60000),
]


def basic_repairs(description, square_feet):
    text = " " + description.lower() + " "
    items = [
        {"item": name, "low": low, "high": high}
        for words, name, low, high in REPAIR_ITEMS
        if any(word in text for word in words)
    ]
    sqft = square_feet or 1400
    if re.search(r"gut|full rehab|major|heavy|tear|uninhabitable|condemned", text):
        rate = (45, 70)
    elif re.search(r"light|cosmetic|minor|paint and carpet|updated|good condition", text):
        rate = (10, 20)
    else:
        rate = (20, 35)
    if not items:
        items = [
            {"item": "General repairs and updates (rough, by size)", "low": rate[0] * sqft, "high": rate[1] * sqft}
        ]
    low, high = sum(i["low"] for i in items), sum(i["high"] for i in items)
    return {
        "items": items,
        "low": low,
        "high": high,
        "total": round((low + high) / 2 / 500) * 500,
        "note": "A rough guess from the description only. Walk the house with a contractor before you make an offer.",
    }


def repair_estimate(request, description, photos, prop=None):
    """photos: [(bytes, filename)]. Returns ({items, low, high, total, note}, test_mode)."""
    from ..ai import image_block

    images = [image_block(data, name) for data, name in photos[:4]]
    details = ""
    if prop:
        details = (
            f"\nThe house: {prop.address}, {prop.city} {prop.state}. "
            f"{prop.square_feet or '?'} sq ft, {prop.bedrooms or '?'} beds, {prop.bathrooms or '?'} baths, "
            f"built {prop.year_built or '?'}."
        )
    prompt = (
        (f"{len(images)} photo(s) attached." if images else "No photos.")
        + details
        + f"\nWhat the investor says about it: {description or '(nothing)'}"
    )
    answer, test_mode = run(
        request,
        "repairs",
        REPAIRS_SYSTEM,
        prompt,
        lambda: basic_repairs(description, prop.square_feet if prop else None),
        schema=REPAIRS_SCHEMA,
        images=images,
        max_tokens=3000,
    )
    low, high = max(0, int(answer.get("low") or 0)), max(0, int(answer.get("high") or 0))
    total = min(max(int(answer.get("total") or 0), low), high or 10**9)
    return {
        "items": answer.get("items", [])[:20],
        "low": low,
        "high": high,
        "total": total,
        "note": answer.get("note", ""),
    }, test_mode
