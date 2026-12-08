import hashlib
import math

# Approximate city centers (latitude, longitude). Add more as the data covers more places.
CITY_CENTERS = {
    ("columbus", "oh"): (39.9612, -82.9988),
    ("westerville", "oh"): (40.1262, -82.9291),
    ("springfield", "oh"): (39.9242, -83.8088),
    ("reynoldsburg", "oh"): (39.9548, -82.8121),
    ("pickerington", "oh"): (39.8842, -82.7535),
    ("newark", "oh"): (40.0581, -82.4013),
    ("marysville", "oh"): (40.2364, -83.3671),
    ("lancaster", "oh"): (39.7137, -82.5993),
    ("hilliard", "oh"): (40.0334, -83.1582),
    ("grove city", "oh"): (39.8815, -83.0930),
    ("granville", "oh"): (40.0681, -82.5196),
    ("gahanna", "oh"): (40.0192, -82.8793),
    ("dublin", "oh"): (40.0992, -83.1141),
    ("delaware", "oh"): (40.2987, -83.0680),
    ("dayton", "oh"): (39.7589, -84.1916),
    ("cleveland", "oh"): (41.4993, -81.6944),
    ("cincinnati", "oh"): (39.1031, -84.5120),
    ("athens", "oh"): (39.3292, -82.1013),
    ("akron", "oh"): (41.0814, -81.5190),
    ("toledo", "oh"): (41.6528, -83.5379),
    ("youngstown", "oh"): (41.0998, -80.6495),
    ("canton", "oh"): (40.7989, -81.3784),
}
STATE_NAMES = {"ohio": "oh"}
SPREAD = 0.035  # degrees (about 2–3 miles) around the city center


def _state_code(text):
    text = (text or "").strip().lower()
    return STATE_NAMES.get(text, text)


def place(prop):
    """(latitude, longitude) for a property without exact coordinates, or (None, None)."""
    center = CITY_CENTERS.get(((prop.city or "").strip().lower(), _state_code(prop.state)))
    if center is None:
        return None, None
    digest = hashlib.sha256(f"{prop.pk}-{prop.address}".encode()).digest()
    dx = (digest[0] / 255 - 0.5) * 2 * SPREAD
    dy = (digest[1] / 255 - 0.5) * 2 * SPREAD
    return round(center[0] + dy, 6), round(center[1] + dx, 6)


def fill_missing(queryset):
    """Give properties without coordinates their approximate spot. Returns how many were placed."""
    placed = 0
    for prop in queryset.filter(latitude__isnull=True).only("id", "address", "city", "state"):
        lat, lng = place(prop)
        if lat is not None:
            type(prop).objects.filter(pk=prop.pk).update(latitude=lat, longitude=lng)
            placed += 1
    return placed


def miles_between(a_lat, a_lng, b_lat, b_lng):
    """Straight-line distance in miles (haversine). None when a point is missing."""
    if None in (a_lat, a_lng, b_lat, b_lng):
        return None
    d_lat, d_lng = math.radians(b_lat - a_lat), math.radians(b_lng - a_lng)
    h = (
        math.sin(d_lat / 2) ** 2
        + math.cos(math.radians(a_lat)) * math.cos(math.radians(b_lat)) * math.sin(d_lng / 2) ** 2
    )
    return 3958.8 * 2 * math.asin(math.sqrt(h))


US_STATES = [
    ("AL", "Alabama"),
    ("AK", "Alaska"),
    ("AZ", "Arizona"),
    ("AR", "Arkansas"),
    ("CA", "California"),
    ("CO", "Colorado"),
    ("CT", "Connecticut"),
    ("DE", "Delaware"),
    ("DC", "District of Columbia"),
    ("FL", "Florida"),
    ("GA", "Georgia"),
    ("HI", "Hawaii"),
    ("ID", "Idaho"),
    ("IL", "Illinois"),
    ("IN", "Indiana"),
    ("IA", "Iowa"),
    ("KS", "Kansas"),
    ("KY", "Kentucky"),
    ("LA", "Louisiana"),
    ("ME", "Maine"),
    ("MD", "Maryland"),
    ("MA", "Massachusetts"),
    ("MI", "Michigan"),
    ("MN", "Minnesota"),
    ("MS", "Mississippi"),
    ("MO", "Missouri"),
    ("MT", "Montana"),
    ("NE", "Nebraska"),
    ("NV", "Nevada"),
    ("NH", "New Hampshire"),
    ("NJ", "New Jersey"),
    ("NM", "New Mexico"),
    ("NY", "New York"),
    ("NC", "North Carolina"),
    ("ND", "North Dakota"),
    ("OH", "Ohio"),
    ("OK", "Oklahoma"),
    ("OR", "Oregon"),
    ("PA", "Pennsylvania"),
    ("RI", "Rhode Island"),
    ("SC", "South Carolina"),
    ("SD", "South Dakota"),
    ("TN", "Tennessee"),
    ("TX", "Texas"),
    ("UT", "Utah"),
    ("VT", "Vermont"),
    ("VA", "Virginia"),
    ("WA", "Washington"),
    ("WV", "West Virginia"),
    ("WI", "Wisconsin"),
    ("WY", "Wyoming"),
]
STATE_CODES = {name.lower(): code for code, name in US_STATES}  # "new york" -> "NY"
