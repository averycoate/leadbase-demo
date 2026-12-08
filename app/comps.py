from datetime import timedelta
from statistics import median

from django.utils import timezone

from .geo import miles_between
from .models import Property

MONTHS_BACK = (12, 24)  # look at the last 12 months first, then 24 if there aren't enough
SIZE_RANGE = 0.25  # square feet within ±25% (then ±40%, any bedrooms, if there are too few)
MAX_COMPS = 6
MIN_COMPS = 3  # fewer than this: show them, but no suggested ARV


def find(subject):
    """{"comps": [...], "arv": number or None, "per_sqft": number or None, "note": text} for a Property."""
    if subject is None or not subject.square_feet:
        return {
            "comps": [],
            "arv": None,
            "per_sqft": None,
            "note": "Comps need the property's square footage. Link a property that has it.",
        }
    sqft = float(subject.square_feet)
    found, window = [], MONTHS_BACK[0]
    # Strict first (similar size and bedrooms, recent), then a little looser, until there are enough.
    for size_range, match_beds in ((SIZE_RANGE, True), (0.4, False)):
        base = (
            Property.objects.public()
            .exclude(pk=subject.pk)
            .filter(
                last_sale_price__gt=0,
                square_feet__gte=sqft * (1 - size_range),
                square_feet__lte=sqft * (1 + size_range),
            )
        )
        if match_beds and subject.bedrooms is not None:
            base = base.filter(bedrooms__gte=subject.bedrooms - 1, bedrooms__lte=subject.bedrooms + 1)
        if subject.property_type:
            base = base.filter(property_type=subject.property_type)
        for months in MONTHS_BACK:
            since = timezone.localdate() - timedelta(days=round(months * 30.4))
            recent = base.filter(last_sale_date__gte=since)
            found = list(recent.filter(zip_code=subject.zip_code)[:50])
            if len(found) < MIN_COMPS and subject.city:
                found = list(recent.filter(city__iexact=subject.city, state__iexact=subject.state)[:50])
            window = months
            if len(found) >= MIN_COMPS:
                break
        if len(found) >= MIN_COMPS:
            break
    rows = []
    for prop in found:
        distance = miles_between(subject.latitude, subject.longitude, prop.latitude, prop.longitude)
        per = float(prop.last_sale_price) / float(prop.square_feet) if prop.square_feet else None
        rows.append(
            {
                "property": prop,
                "price": float(prop.last_sale_price),
                "date": prop.last_sale_date,
                "per_sqft": per,
                "miles": round(distance, 1) if distance is not None else None,
            }
        )
    rows.sort(
        key=lambda r: (r["miles"] if r["miles"] is not None else 999, -(r["date"].toordinal() if r["date"] else 0))
    )
    rows = rows[:MAX_COMPS]
    per_values = [row["per_sqft"] for row in rows if row["per_sqft"]]
    if len(per_values) < MIN_COMPS:
        return {
            "comps": rows,
            "arv": None,
            "per_sqft": None,
            "window": window,
            "note": "Not enough similar sales nearby for a suggested ARV. Use these as a starting point.",
        }
    per_sqft = median(per_values)
    return {
        "comps": rows,
        "per_sqft": round(per_sqft, 2),
        "arv": round(per_sqft * sqft / 1000) * 1000,
        "window": window,
        "note": f"Median sold price per square foot of these {len(rows)} sales × {sqft:,.0f} sq ft.",
    }
