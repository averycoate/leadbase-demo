"""Natural-language search: a plain-English request becomes Build a List filters."""

import re

from django.utils import timezone

from ..ai import run
from ..geo import STATE_CODES
from .common import BOOL, INT, STR, list_of, obj, one_of, prompt

# Natural-language search -> Build a List filters
PROPERTY_TYPES = ["single_family", "multi_family", "condo", "townhouse", "land"]
OWNER_TYPES = ["individual", "llc", "corporation", "trust"]
OCCUPANCY = ["", "owner_occupied", "tenant_occupied", "vacant"]
YES_FLAGS = {
    "absentee_owner": "Absentee owner (doesn't live there)",
    "out_of_state_owner": "Owner lives out of state",
    "pre_foreclosure": "Pre-foreclosure",
    "foreclosure": "Foreclosure",
    "auction": "Going to auction",
    "probate": "Probate (owner passed away)",
    "divorce": "Divorce",
    "bankruptcy": "Bankruptcy",
    "distress_tax_delinquent": "Behind on property taxes",
    "high_equity_distressed": "High equity and distressed",
    "long_term_vacant": "Vacant a long time",
    "fixer_upper": "Fixer-upper",
    "cash_purchase": "Last bought with cash",
    "rental_property": "Rental property",
}
STATES = STATE_CODES
PROPERTY_SCHEMA_FIELDS = {
    "cities": list_of(STR),
    "state": STR,
    "county": STR,
    "zip_code": STR,
    "value_min": INT,
    "value_max": INT,
    "price_min": INT,
    "price_max": INT,
    "equity_min": INT,
    "beds_min": INT,
    "baths_min": INT,
    "sqft_min": INT,
    "sqft_max": INT,
    "year_built_min": INT,
    "year_built_max": INT,
    "years_owned_min": INT,
    "property_types": list_of(one_of(PROPERTY_TYPES)),
    "owner_types": list_of(one_of(OWNER_TYPES)),
    "occupancy": one_of(OCCUPANCY),
    "flags": list_of(one_of(YES_FLAGS)),
    "any_distress": BOOL,
    "zip_codes": list_of(STR),
    "near": STR,
    "near_miles": INT,
    "under_the_radar": BOOL,
    "cash_buyers": BOOL,
    "has_phone": BOOL,
    "keywords": STR,
}
FILTERS_SYSTEM = prompt("filters")


def _spoken_money(text):
    """'150k' / '$150,000' / '1.2m' → 150000 / 150000 / 1200000."""
    match = re.fullmatch(r"\$?\s*([\d,]+(?:\.\d+)?)\s*([km])?", text.strip().lower())
    if not match:
        return 0
    number = float(match.group(1).replace(",", ""))
    number *= {"k": 1000, "m": 1000000}.get(match.group(2) or "", 1)
    return int(number)


def basic_filters(text, cities=()):
    """Test mode: simple rules that understand the common requests."""
    lower = " " + text.lower() + " "
    out = {
        key: (
            []
            if spec.get("type") == "array"
            else 0
            if spec.get("type") == "integer"
            else False
            if spec.get("type") == "boolean"
            else ""
        )
        for key, spec in PROPERTY_SCHEMA_FIELDS.items()
    }
    money = r"\$?\s*[\d,]+(?:\.\d+)?\s*[km]?"
    worth = "value" if re.search(r"worth|value|valued|arv", lower) else "price"
    between = re.search(rf"(?:between|from)\s+({money})\s+(?:and|to|-)\s+({money})", lower) or re.search(
        rf"({money})\s*(?:-|–|to)\s*({money})", lower
    )
    if between and (_spoken_money(between.group(1)) >= 1000 or _spoken_money(between.group(2)) >= 1000):
        out[f"{worth}_min"], out[f"{worth}_max"] = _spoken_money(between.group(1)), _spoken_money(between.group(2))
    else:
        under = re.search(rf"(?:under|below|less than|max(?:imum)?|up to)\s+({money})", lower)
        over = re.search(rf"(?:over|above|more than|at least|min(?:imum)?)\s+({money})", lower)
        if under and _spoken_money(under.group(1)) >= 1000:
            out[f"{worth}_max"] = _spoken_money(under.group(1))
        if over and _spoken_money(over.group(1)) >= 1000:
            out[f"{worth}_min"] = _spoken_money(over.group(1))
    for city in cities:
        if city and re.search(rf"\b{re.escape(city.lower())}\b", lower):
            out["cities"].append(city)
    for name, code in STATES.items():
        if f" {name} " in lower or re.search(rf"\b{code}\b", text):  # "Ohio" or "OH" (capitals only)
            out["state"] = code
            break
    zip_match = re.search(r"\b(\d{5})\b", lower)
    if zip_match and not re.search(rf"\$\s*{zip_match.group(1)}|{zip_match.group(1)}\s*k", lower):
        out["zip_code"] = zip_match.group(1)
    beds = re.search(r"(\d)\s*\+?\s*(?:bed|br\b|bd\b|bedroom)", lower)
    baths = re.search(r"(\d)\s*\+?\s*(?:bath|ba\b)", lower)
    out["beds_min"] = int(beds.group(1)) if beds else 0
    out["baths_min"] = int(baths.group(1)) if baths else 0
    owned = re.search(
        r"(?:owned|own(?:ed)? for|owning)\s+(?:for\s+)?(?:over\s+|more than\s+|at least\s+)?(\d+)\s*\+?\s*(?:years|yrs)",
        lower,
    )
    out["years_owned_min"] = int(owned.group(1)) if owned else 0
    words = {
        "absentee_owner": ["absentee", "doesn't live", "does not live", "non-owner"],
        "out_of_state_owner": ["out of state", "out-of-state"],
        "pre_foreclosure": ["pre-foreclosure", "preforeclosure", "pre foreclosure"],
        "foreclosure": [" foreclosure", "foreclosed"],
        "auction": ["auction"],
        "probate": ["probate", "inherited", "passed away", "deceased"],
        "divorce": ["divorce"],
        "bankruptcy": ["bankrupt"],
        "distress_tax_delinquent": ["tax delinquent", "behind on taxes", "back taxes", "tax lien", "delinquent taxes"],
        "long_term_vacant": ["vacant"],
        "fixer_upper": ["fixer", "needs work", "needs repairs", "handyman", "rehab"],
        "rental_property": ["rental", "landlord", "tenant"],
    }
    for flag, phrases in words.items():
        if any(phrase in lower for phrase in phrases):
            out["flags"].append(flag)
    if "pre_foreclosure" in out["flags"] and "foreclosure" in out["flags"] and lower.count("foreclos") < 2:
        out["flags"].remove("foreclosure")
    if "high equity" in lower or "lots of equity" in lower or "a lot of equity" in lower:
        out["equity_min"] = 100000
    if re.search(r"distress|motivated", lower):
        out["any_distress"] = True
    if re.search(r"under the radar|hidden gem|not searched much", lower):
        out["under_the_radar"] = True
    if "cash buyer" in lower or "buyers list" in lower or "investors who buy" in lower:
        out["cash_buyers"] = True
    if re.search(r"with (?:a )?phone|has (?:a )?phone|phone number", lower):
        out["has_phone"] = True
    types = {
        "single_family": ["single family", "single-family", "sfh", " house"],
        "multi_family": ["multi family", "multi-family", "duplex", "triplex", "fourplex", "apartment"],
        "condo": ["condo"],
        "townhouse": ["townhouse", "townhome"],
        "land": [" land", " lot ", " lots "],
    }
    out["property_types"] = [kind for kind, phrases in types.items() if any(p in lower for p in phrases)]
    if " llc" in lower:
        out["owner_types"].append("llc")
    if " trust" in lower:
        out["owner_types"].append("trust")
    out["summary"] = summarize_filters(out)
    out["could_not"] = (
        ""
        if out["summary"] != "Everything"
        else "I couldn't pick out any filters from that. Try naming a city, a price range or a kind of seller."
    )
    return out


def _dollars(n):
    return f"${n // 1000:,}k" if n >= 1000 and n % 1000 == 0 and n < 1000000 else f"${n:,}"


def summarize_filters(f):
    parts = []
    if f.get("cash_buyers"):
        parts.append("likely cash buyers")
    parts += [YES_FLAGS[flag].lower() for flag in f.get("flags", []) if flag in YES_FLAGS]
    if f.get("any_distress"):
        parts.append("any sign of distress")
    if f.get("property_types"):
        parts.append(", ".join(property_type.replace("_", " ") for property_type in f["property_types"]))
    place = ", ".join(f.get("cities", [])) or f.get("county", "")
    if place:
        parts.append(f"in {place}")
    if f.get("state"):
        parts.append(f"state {f['state']}")
    if f.get("zip_code"):
        parts.append(f"ZIP {f['zip_code']}")
    for key, label in (("value", "worth"), ("price", "priced")):
        low, high = f.get(f"{key}_min") or 0, f.get(f"{key}_max") or 0
        if low and high:
            parts.append(f"{label} {_dollars(low)}–{_dollars(high)}")
        elif high:
            parts.append(f"{label} under {_dollars(high)}")
        elif low:
            parts.append(f"{label} over {_dollars(low)}")
    if f.get("equity_min"):
        parts.append(f"{_dollars(f['equity_min'])}+ equity")
    if f.get("beds_min"):
        parts.append(f"{f['beds_min']}+ beds")
    if f.get("baths_min"):
        parts.append(f"{f['baths_min']}+ baths")
    if f.get("years_owned_min"):
        parts.append(f"owned {f['years_owned_min']}+ years")
    if f.get("has_phone"):
        parts.append("with a phone number")
    if f.get("keywords"):
        parts.append(f"matching “{f['keywords']}”")
    if not parts:
        return "Everything"
    text = " · ".join(parts)
    return text[0].upper() + text[1:]


def filters_to_params(f):
    """The answer → the page's query string (a list of (key, value) pairs)."""
    params = []

    def add(key, value):
        if value not in ("", None, 0, False):
            params.append((key, str(value)))

    if f.get("cities"):
        add("city", ", ".join(f["cities"]))
    add("state", (f.get("state") or "").upper()[:2])
    add("county", f.get("county"))
    add("q", f.get("zip_code"))
    add("estimated_value_min", f.get("value_min"))
    add("estimated_value_max", f.get("value_max"))
    add("price_range_min", f.get("price_min"))
    add("price_range_max", f.get("price_max"))
    add("equity_min", f.get("equity_min"))
    add("square_feet_min", f.get("sqft_min"))
    add("square_feet_max", f.get("sqft_max"))
    add("year_built_min", f.get("year_built_min"))
    add("year_built_max", f.get("year_built_max"))
    add("minimum_years_owned", f.get("years_owned_min"))
    for key, top in (("beds", f.get("beds_min") or 0), ("baths", f.get("baths_min") or 0)):
        if top:
            params += [(key, str(n)) for n in range(min(int(top), 5), 5)] + [(key, "5plus")]
    params += [
        ("property_type", property_type)
        for property_type in f.get("property_types", [])
        if property_type in PROPERTY_TYPES
    ]
    params += [("owner_type", owner_type) for owner_type in f.get("owner_types", []) if owner_type in OWNER_TYPES]
    if f.get("occupancy") in OCCUPANCY[1:]:
        add("occupancy", f["occupancy"])
    params += [(flag, "yes") for flag in f.get("flags", []) if flag in YES_FLAGS]
    if f.get("any_distress"):
        # Fill in each distress sign (so the filters show exactly what's searched) and match any of them
        from ..property_filters import ANY_MATCH_FIELDS

        params += [(name, "yes") for name in ANY_MATCH_FIELDS if (name, "yes") not in params]
        add("distress_match", "any")
    if f.get("under_the_radar"):
        add("search_popularity", "under")
    if f.get("zip_codes"):
        add(
            "zip_codes",
            ", ".join(str(zip_code).strip()[:5] for zip_code in f["zip_codes"] if str(zip_code).strip()[:5].isdigit()),
        )
    if f.get("near"):
        add("near", str(f["near"])[:100])
        add("miles", str(int(f.get("near_miles") or 10)))
    if f.get("has_phone"):
        add("phone_available", "yes")
    add("keywords", f.get("keywords"))
    if f.get("cash_buyers"):
        add("cash_buyers", "1")
    return params


def filters(request, text):
    """Returns (filters dict, query params, test_mode)."""
    from ..models import Property

    cities = list(
        Property.objects.visible_to([request.user])
        .exclude(city="")
        .values_list("city", flat=True)
        .distinct()
        .order_by("city")[:300]
    )
    schema = obj(**PROPERTY_SCHEMA_FIELDS, summary=STR, could_not=STR)
    today = timezone.localdate()
    prompt = (
        f"Cities we have data for: {', '.join(cities[:300]) or 'none yet'}.\n\n"
        f"Today is {today:%B} {today.day}, {today.year}.\n\nThe request: {text}"
    )
    answer, test_mode = run(
        request,
        "filters",
        FILTERS_SYSTEM,
        prompt,
        lambda: basic_filters(text, cities),
        schema=schema,
        max_tokens=2000,
    )
    if test_mode:
        answer["summary"] = summarize_filters(answer)
    return answer, filters_to_params(answer), test_mode
