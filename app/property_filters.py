import math
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.db.models import (
    Avg,
    BooleanField,
    DateField,
    DateTimeField,
    DecimalField,
    FloatField,
    IntegerField,
    Q,
)
from django.utils import timezone

from . import geo
from .geo import STATE_CODES, fill_missing
from .inputs import parse_date
from .models import Property
from .popularity import filter_q

# Query-string keys that are settings for a page, not filters.
CONTROL_FIELDS = {
    "sort_by",
    "sort_direction",
    "include_exclude",
    "result_limit",
    "custom_field",
    "custom_value",
    "page_size",
    "page",
}


# "Any of these" distress and life-event signs.
# The "Any sign of distress" and "Inherited" quick picks tick some of these and switch to Any.
ANY_MATCH_FIELDS = [
    "pre_foreclosure",
    "foreclosure",
    "auction",
    "distress_tax_delinquent",
    "financial_tax_delinquent",
    "probate",
    "estate",
    "divorce",
    "bankruptcy",
    "long_term_vacant",
    "high_equity_distressed",
    "absentee_distressed",
    "condition_code_violations",
]

# Two-choice filters (checkbox dropdowns): ticking both choices is the same as "Any".
BOTH_CHOICES = ({"yes", "no"}, {"on_dnc", "not_on_dnc"})


# Fair housing: never filtered, sorted or shown (area-level demographics only).
OWNER_DEMOGRAPHIC_FIELDS = {"owner_age", "household_income", "marital_status", "estimated_net_worth"}


def _is_demographic(key):
    return any(key == name or key.startswith(name + "_") for name in OWNER_DEMOGRAPHIC_FIELDS)


def active_filter_params(params, ignore=()):
    """The non-empty filter values in a QueryDict (last value per key)."""
    skip = CONTROL_FIELDS | set(ignore)
    active = {}
    for key, value in params.items():
        if not value.strip() or key in skip or _is_demographic(key):
            continue
        if hasattr(params, "getlist") and {v.strip() for v in params.getlist(key) if v.strip()} in BOTH_CHOICES:
            continue
        active[key] = value.strip()
    return active


def property_model_fields():
    return {
        field.name: field
        for field in Property._meta.get_fields()
        if getattr(field, "concrete", False) and not getattr(field, "many_to_many", False)
    }


def apply_property_filters(properties, params, user, ignore=()):
    """Filter `properties` by the filter values in `params` (request.GET).

    `ignore` lists extra keys that the calling page handles itself.
    Returns (properties, applied_filter, warnings): applied_filter is True when
    at least one filter was actually applied.
    """
    warnings = []
    applied_filter = False
    active_filters = active_filter_params(params, ignore)

    model_fields = {
        field.name: field
        for field in Property._meta.get_fields()
        if getattr(field, "concrete", False) and not getattr(field, "many_to_many", False)
    }

    # The main search box: people type a city here too.
    address_query = active_filters.get("q")
    if address_query:
        address_fields = [field_name for field_name in ("address", "city", "zip_code") if field_name in model_fields]
        if address_fields:
            query = Q()
            for field_name in address_fields:
                query |= Q(**{f"{field_name}__icontains": address_query})
            properties = properties.filter(query)
            applied_filter = True

    # Build a List → "Likely cash buyers": investors who bought in the last 2 years with cash,
    # or through an LLC / corporation. Good candidates for the buyers list.
    if active_filters.get("cash_buyers") == "1":
        since = timezone.localdate() - timedelta(days=730)
        properties = properties.filter(
            Q(last_sale_date__gte=since) & (Q(cash_purchase=True) | Q(owner_type__in=["llc", "corporation"]))
        )
        applied_filter = True

    # "Any sign of distress": pre-foreclosure, foreclosure, auction, tax trouble, probate, divorce,
    # bankruptcy, a long vacancy or code violations (any one of them). The AI search uses this for
    # a plain "distressed".
    if active_filters.get("any_distress") == "1":
        properties = properties.filter(
            Q(pre_foreclosure=True)
            | Q(foreclosure=True)
            | Q(auction=True)
            | Q(distress_tax_delinquent=True)
            | Q(financial_tax_delinquent=True)
            | Q(probate=True)
            | Q(divorce=True)
            | Q(bankruptcy=True)
            | Q(long_term_vacant=True)
            | Q(high_equity_distressed=True)
            | Q(absentee_distressed=True)
            | Q(condition_code_violations=True)
        )
        applied_filter = True

    # Build a List → map → "Search this area": south,west,north,east.
    bounds = active_filters.get("map_bounds", "")
    if bounds:
        try:
            south, west, north, east = (float(part) for part in bounds.split(","))
        except ValueError:
            warnings.append("Invalid map area.")
        else:
            properties = properties.filter(
                latitude__gte=min(south, north),
                latitude__lte=max(south, north),
                longitude__gte=min(west, east),
                longitude__lte=max(west, east),
            )
            applied_filter = True

    aliases = {
        "beds": "bedrooms",
        "baths": "bathrooms",
        "price_range_min": "price",
        "price_range_max": "price",
        "minimum_years_owned": "years_owned",
        "maximum_years_owned": "years_owned",
        "date_added": "created_at",
    }

    # Numeric ranges are controls named \<field>_min / \<field>_max.

    range_controls = {}

    for key in active_filters:
        if key.endswith("_min"):
            field_name = key[:-4]

            if field_name in model_fields:
                range_controls[key] = (field_name, "gte")

        elif key.endswith("_max"):
            field_name = key[:-4]

            if field_name in model_fields:
                range_controls[key] = (field_name, "lte")

    date_range_fields = {
        "last_sale_date": "last_sale_date",
    }

    for key in active_filters:
        for base_name, field_name in date_range_fields.items():
            if key in {f"{base_name}_min", f"{base_name}_max"}:
                field = model_fields.get(field_name)

                if field and isinstance(field, (DateField, DateTimeField)):
                    lookup = "gte" if key.endswith("_min") else "lte"
                    range_controls[key] = (field_name, lookup)

    range_controls.update(
        {
            "price_range_min": ("price", "gte"),
            "price_range_max": ("price", "lte"),
            "minimum_years_owned": ("years_owned", "gte"),
            "maximum_years_owned": ("years_owned", "lte"),
        }
    )

    # Beds / Baths: tick one or more counts ("3" = 3, "3.5" baths count as 3; "5plus" = 5 or more).
    for parameter, field_name in (("beds", "bedrooms"), ("baths", "bathrooms")):
        if parameter not in active_filters:
            continue
        choices = (
            [v.strip() for v in params.getlist(parameter) if v.strip()]
            if hasattr(params, "getlist")
            else [active_filters[parameter]]
        )
        count_q = Q()
        for choice in choices:
            if choice.endswith("plus") and choice[:-4].isdigit():
                count_q |= Q(**{f"{field_name}__gte": int(choice[:-4])})
            elif choice.isdigit():
                count_q |= Q(**{f"{field_name}__gte": int(choice), f"{field_name}__lt": int(choice) + 1})
            else:
                warnings.append(f"Invalid {parameter} selection: {choice}")
        if count_q:
            properties = properties.filter(count_q)
            applied_filter = True

    for parameter, (field_name, operator) in range_controls.items():
        value = active_filters.get(parameter)

        if not value:
            continue

        field = model_fields.get(field_name)

        try:
            if field and isinstance(field, DateField):
                parsed_date = parse_date(value)

                if not parsed_date:
                    raise ValueError

                properties = properties.filter(**{f"{field_name}__{operator}": parsed_date})

            else:
                number = Decimal(value.replace(",", "").strip())

                if not number.is_finite():
                    raise InvalidOperation

                properties = properties.filter(**{f"{field_name}__{operator}": number})

            applied_filter = True

        except (InvalidOperation, ValueError, TypeError):
            warnings.append(f"Invalid range value for {parameter.replace('_', ' ')}.")

    city = active_filters.get("city")

    if city:
        selected_cities = [city_name.strip() for city_name in city.split(",") if city_name.strip()]

        if selected_cities:
            city_query = Q()
            for city_name in selected_cities:
                city_query |= Q(city__icontains=city_name)

            properties = properties.filter(city_query)
            applied_filter = True

    county = active_filters.get("county")

    if county:
        county_query = Q()
        for county_name in [item.strip() for item in county.split(",") if item.strip()]:
            county_query |= Q(county__icontains=county_name)
        properties = properties.filter(county_query)
        applied_filter = True

    # Several ZIP codes at once ("43215, 43204")
    zips = [
        zip_code.strip()[:5]
        for zip_code in active_filters.get("zip_codes", "").replace(";", ",").replace(" ", ",").split(",")
        if zip_code.strip()
    ]
    if zips:
        properties = properties.filter(zip_code__in=zips)
        applied_filter = True

    # Within X miles of an address, ZIP or city ("near")
    near = active_filters.get("near", "")
    if near:
        center = find_center(near)
        try:
            miles = float(active_filters.get("miles") or 10)
        except ValueError:
            miles = 10
        miles = max(0.5, min(miles, 100))
        if center is None:
            warnings.append(f"Couldn't find “{near}” on the map. Try a ZIP code or a city.")
        else:
            properties = properties.filter(id__in=_within(properties, center, miles))
            applied_filter = True

    # Search popularity: Under the radar / Seen occasionally / Popular / Searched more lately
    picked = [
        v
        for v in (
            params.getlist("search_popularity") if hasattr(params, "getlist") else [params.get("search_popularity", "")]
        )
        if v in {"under", "occasional", "popular", "more_lately"}
    ]
    if picked and len(set(picked) & {"under", "occasional", "popular"}) < 3 or "more_lately" in picked:
        properties = properties.filter(filter_q(picked))
        applied_filter = True

    # Distress → "Any of the ticked signs": OR these together instead of AND
    if params.get("distress_match") == "any" if hasattr(params, "get") else False:
        picked = [name for name in ANY_MATCH_FIELDS if active_filters.get(name) == "yes"]
        if picked:
            any_query = Q()
            for name in picked:
                any_query |= Q(**{name: True})
            properties = properties.filter(any_query)
            applied_filter = True
        any_handled = set(picked)
    else:
        any_handled = set()

    # State can be several checkboxes; the code below takes a comma-separated list.
    state = ",".join(v.strip() for v in params.getlist("state") if v.strip()) if "state" in active_filters else ""

    if state:
        state_abbreviations = STATE_CODES
        abbreviation_to_name = {
            abbreviation.lower(): name.replace("_", " ") for name, abbreviation in state_abbreviations.items()
        }
        selected_states = [value.strip().replace("_", " ") for value in state.split(",") if value.strip()]
        state_query = Q()
        for state_name in selected_states:
            normalized_state = state_name.lower()
            state_query |= Q(state__iexact=state_name)
            if normalized_state in state_abbreviations:
                state_query |= Q(state__iexact=state_abbreviations[normalized_state])
            elif normalized_state in abbreviation_to_name:
                state_query |= Q(state__iexact=abbreviation_to_name[normalized_state])
        if selected_states:
            properties = properties.filter(state_query)
            applied_filter = True

    keywords = active_filters.get("keywords")

    if keywords:
        text_fields = [
            "address",
            "city",
            "state",
            "zip_code",
            "county",
            "property_or_place_name",
            "property_type",
            "status",
            "owner_name",
            "parcel_id",
            "subdivision",
            "exterior_material",
            "property_condition",
            "occupancy",
            "owner_type",
            "lead_status",
            "tags",
        ]
        searchable_fields = [field_name for field_name in text_fields if field_name in model_fields]

        keyword_terms = keywords.split()
        if searchable_fields and keyword_terms:
            for term in keyword_terms:
                term_query = Q()
                for field_name in searchable_fields:
                    term_query |= Q(**{f"{field_name}__icontains": term})
                properties = properties.filter(term_query)
            applied_filter = True

    phone_available = active_filters.get("phone_available")

    if phone_available in {"yes", "no"}:
        has_phone = Q(phone__isnull=False) & ~Q(phone="")

        properties = properties.filter(has_phone if phone_available == "yes" else ~has_phone)

        applied_filter = True

    elif phone_available:
        warnings.append("Invalid phone availability selection.")

    mobile_phone = active_filters.get("mobile_phone")

    if mobile_phone in {"yes", "no"}:
        has_mobile = Q(mobile_phone__isnull=False) & ~Q(mobile_phone="")

        properties = properties.filter(has_mobile if mobile_phone == "yes" else ~has_mobile)

        applied_filter = True

    date_added = active_filters.get("date_added")

    if date_added:
        parsed = parse_date(date_added)

        if parsed:
            properties = properties.filter(created_at__date=parsed)

            applied_filter = True

        else:
            warnings.append("Invalid date added.")

    for parameter, lookup in (("date_added_min", "gte"), ("date_added_max", "lte")):
        value = active_filters.get(parameter)
        if not value:
            continue
        parsed = parse_date(value)
        if parsed:
            properties = properties.filter(**{f"created_at__date__{lookup}": parsed})
            applied_filter = True
        else:
            warnings.append(f"Invalid date for {'date added from' if lookup == 'gte' else 'date added to'}.")

    handled = (
        set(range_controls)
        | {
            "q",
            "city",
            "county",
            "state",
            "keywords",
            "phone_available",
            "date_added",
            "date_added_min",
            "date_added_max",
            "custom_field",
            "custom_value",
            "mobile_phone",
            "beds",
            "baths",
            "any_distress",
            "cash_buyers",
            "map_bounds",
            "zip_codes",
            "near",
            "miles",
            "distress_match",
            "search_popularity",
        }
        | any_handled
    )

    for parameter, value in active_filters.items():
        if parameter in handled or not value:
            continue

        if parameter == "dnc_status":
            properties = properties.filter(dnc_status=(value == "on_dnc"))
            applied_filter = True
            continue

        if parameter in {"open_permits", "expired_permits"}:
            if value not in {"yes", "no"}:
                warnings.append(f"Choose Yes or No for {parameter.replace('_', ' ')}.")
                continue

            field = model_fields.get(parameter)
            if field is None:
                warnings.append(f"{parameter.replace('_', ' ').capitalize()} is not supported.")
                continue

            if value == "yes":
                properties = properties.filter(**{f"{parameter}__gt": 0})
            else:
                properties = properties.filter(**{parameter: 0})

            applied_filter = True
            continue

        field = model_fields.get(parameter)
        if field is not None and getattr(field, "is_relation", False):
            warnings.append(f"{parameter.replace('_', ' ').capitalize()} is not a supported filter.")

        field_name = aliases.get(parameter, parameter)

        if field_name not in model_fields:
            warnings.append(f"{parameter.replace('_', ' ').capitalize()} is not supported.")
            continue

        field = model_fields[field_name]
        try:
            if isinstance(field, BooleanField):
                normalized = value.lower()

                if normalized in {"yes", "true", "1", "on"}:
                    parsed_value = True

                elif normalized in {"no", "false", "0", "off"}:
                    parsed_value = False

                else:
                    warnings.append(f"Choose Yes or No for {parameter.replace('_', ' ')}.")

                    continue

                properties = properties.filter(**{field_name: parsed_value})

            elif isinstance(field, (DateField, DateTimeField)):
                parsed_date = parse_date(value)

                if not parsed_date:
                    warnings.append(f"Invalid date for {parameter.replace('_', ' ')}.")

                    continue

                if isinstance(field, DateTimeField):
                    properties = properties.filter(**{f"{field_name}__date": parsed_date})

                else:
                    properties = properties.filter(**{field_name: parsed_date})

            elif isinstance(field, (IntegerField, FloatField, DecimalField)):
                try:
                    parsed_number = Decimal(value.replace(",", "").strip())

                    if not parsed_number.is_finite():
                        raise InvalidOperation

                except (InvalidOperation, ValueError):
                    warnings.append(f"Invalid number for {parameter.replace('_', ' ')}.")
                    continue

                # Counts and durations mean "at least" (like Beds / Baths);
                # other single numbers (e.g. Ownership Since, a year) match exactly.
                minimum_filters = {
                    "vacant_duration",
                    "length_of_residence",
                    "number_of_properties_owned",
                    "portfolio_size",
                    "previous_owners",
                    "number_of_sales",
                    "number_of_mortgages",
                    "number_of_liens",
                    "delinquent_years",
                    "units_occupied",
                    "units_vacant",
                    "properties_owned",
                    "stories",
                    "units",
                    "garage_spaces",
                    "parking_spaces",
                    "parcel_count",
                    "contact_attempts",
                }

                if parameter in minimum_filters:
                    properties = properties.filter(**{f"{field_name}__gte": parsed_number})
                else:
                    properties = properties.filter(**{field_name: parsed_number})

            else:
                # Dropdowns match exactly; free text matches part of the value.
                exact_select_filters = {
                    "property_type",
                    "status",
                    "owner_type",
                    "occupancy",
                    "absentee_owner",
                    "out_of_state_owner",
                    "out_of_county_owner",
                    "different_mailing_address",
                    "recently_purchased",
                    "long_term_owner",
                    "financial_tax_delinquent",
                    "cash_purchase",
                    "arms_length_sale",
                    "loan_type",
                    "heloc",
                    "pre_foreclosure",
                    "foreclosure",
                    "auction",
                    "reo",
                    "notice_of_default",
                    "bankruptcy",
                    "probate",
                    "estate",
                    "divorce",
                    "distress_tax_delinquent",
                    "high_equity_distressed",
                    "absentee_distressed",
                    "homestead_exemption",
                    "occupancy_status",
                    "long_term_vacant",
                    "usps_vacancy",
                    "utility_vacancy_indicator",
                    "rental_property",
                    "portfolio_landlord",
                    "property_condition",
                    "fixer_upper",
                    "deferred_maintenance",
                    "fire_damage",
                    "water_damage",
                    "foundation_issues",
                    "roof_condition",
                    "structural_issues",
                    "condition_code_violations",
                    "recent_renovations",
                    "basement",
                    "finished_basement",
                    "attic",
                    "pool",
                    "fireplace",
                    "land_use",
                    "corner_lot",
                    "waterfront",
                    "wetlands",
                    "easements",
                    "opportunity_zone",
                    "legal_code_violations",
                    "liens",
                    "judgments",
                    "lawsuits",
                    "homeowner_renter",
                    "email_available",
                    "multiple_phone_numbers",
                    "multiple_emails",
                    "skip_traced",
                    "phone_type",
                    "lead_status",
                    "priority",
                }

                if parameter in exact_select_filters:
                    # Checkbox groups send several values: match any of them.
                    choices = [v.strip() for v in params.getlist(parameter) if v.strip()] or [value]
                    choice_query = Q()
                    for choice in choices:
                        choice_query |= Q(**{f"{field_name}__iexact": choice})
                    properties = properties.filter(choice_query)
                else:
                    properties = properties.filter(**{f"{field_name}__icontains": value})

            applied_filter = True

        except (ValueError, TypeError):
            warnings.append(f"Could not apply filter: {parameter.replace('_', ' ')}.")

    # Custom field search: only allow real, concrete model fields.

    custom_field = params.get("custom_field", "").strip()

    custom_value = params.get("custom_value", "").strip()

    if custom_field or custom_value:
        if not custom_field or not custom_value:
            warnings.append("Enter both a custom field and a custom value.")

        elif custom_field not in model_fields or custom_field in {"id", "owner", "created_at"}:
            warnings.append("The selected custom field is not supported.")

        else:
            field = model_fields[custom_field]

            lookup = custom_value

            try:
                if isinstance(field, BooleanField):
                    if lookup.lower() in {"yes", "true", "1", "on"}:
                        lookup = True

                    elif lookup.lower() in {"no", "false", "0", "off"}:
                        lookup = False

                    else:
                        raise ValueError

                    query = Q(**{custom_field: lookup})

                elif isinstance(field, (IntegerField, FloatField, DecimalField)):
                    query = Q(**{custom_field: Decimal(lookup.replace(",", "").strip())})

                elif isinstance(field, (DateField, DateTimeField)):
                    parsed_date = parse_date(lookup)

                    if not parsed_date:
                        raise ValueError

                    query = (
                        Q(**{f"{custom_field}__date": parsed_date})
                        if isinstance(field, DateTimeField)
                        else Q(**{custom_field: parsed_date})
                    )

                else:
                    query = Q(**{f"{custom_field}__icontains": lookup})

                include_exclude = params.get("include_exclude", "include").strip()

                if include_exclude == "exclude":
                    properties = properties.exclude(query)

                elif include_exclude == "include":
                    properties = properties.filter(query)

                else:
                    warnings.append("Choose Include or Exclude for custom search.")

                    query = None

                if query is not None:
                    applied_filter = True

            except (ValueError, TypeError, InvalidOperation):
                warnings.append("The custom value is invalid for the selected field.")

    return properties, applied_filter, warnings


# The first field of each section of the Property model (see the comments in models/property.py).
SORT_GROUP_STARTS = {
    "external_id": "Identity and Location",
    "bedrooms": "Physical",
    "owner_name": "Ownership",
    "price": "Value, Equity and Mortgage",
    "last_sale_date": "Sale History",
    "property_tax": "Taxes",
    "pre_foreclosure": "Distress and Legal",
    "vacant_duration": "Vacancy",
    "estimated_rent": "Rental",
    "buildable_acres": "Land and Zoning",
    "phone": "Contact",
    "lead_status": "Lead Management",
}
# Bookkeeping fields with their own sort options (Date Saved, Last Data Update, Newest added).
SORT_EXCLUDED_FIELDS = {"id", "created_at", "data_updated_at"} | OWNER_DEMOGRAPHIC_FIELDS
LABEL_OVERRIDES = {"arv": "ARV", "roi": "ROI", "lot_size": "Lot Size (acres)", "buildable_acres": "Buildable Acres"}


def field_label(field):
    return LABEL_OVERRIDES.get(field.name) or field.verbose_name.replace("_", " ").title()


def sortable_fields():
    """{name: (label, kind, group)} for every number and date field on Property,
    in model order. kind is "number" or "date"."""
    fields, group = {}, ""
    for field in Property._meta.concrete_fields:
        group = SORT_GROUP_STARTS.get(field.name, group)
        if field.name in SORT_EXCLUDED_FIELDS or field.is_relation:
            continue
        if isinstance(field, (IntegerField, DecimalField, FloatField)):
            fields[field.name] = (field_label(field), "number", group)
        elif isinstance(field, (DateField, DateTimeField)):
            fields[field.name] = (field_label(field), "date", group)
    return fields


def sort_field_groups(exclude=()):
    """The sortable fields grouped for <optgroup>s: [{"label", "fields": [{"name", "label"}]}]."""
    groups = []
    for name, (label, _kind, group) in sortable_fields().items():
        if name in exclude:
            continue
        if not groups or groups[-1]["label"] != group:
            groups.append({"label": group, "fields": []})
        groups[-1]["fields"].append({"name": name, "label": label})
    return groups


def find_center(text):
    """(lat, lng) for "near": a ZIP code (the middle of its properties), an address we have, or a known city."""

    text = text.strip()
    if text[:5].isdigit():
        geo.fill_missing(Property.objects.filter(zip_code=text[:5]))
        center = Property.objects.filter(zip_code=text[:5], latitude__isnull=False).aggregate(
            lat=Avg("latitude"), lng=Avg("longitude")
        )
        if center["lat"] is not None:
            return center["lat"], center["lng"]
    prop = Property.objects.filter(address__iexact=text.split(",")[0].strip(), latitude__isnull=False).first()
    if prop:
        return prop.latitude, prop.longitude
    city = text.split(",")[0].strip().lower()
    for (name, _state), point in getattr(geo, "CITY_CENTERS", {}).items():
        if name.lower() == city:
            return point
    return None


def _within(properties, center, miles):
    """Ids of properties within `miles` of center (a box first, then the exact distance)."""

    fill_missing(properties)  # test data has no exact spots: give them their approximate ones first
    lat, lng = center
    dlat = miles / 69.0
    dlng = miles / max(1e-6, 69.0 * math.cos(math.radians(lat)))
    box = properties.filter(latitude__range=(lat - dlat, lat + dlat), longitude__range=(lng - dlng, lng + dlng))
    ids = []
    for pid, plat, plng in box.values_list("id", "latitude", "longitude").iterator():
        a = (
            math.sin(math.radians(plat - lat) / 2) ** 2
            + math.cos(math.radians(lat)) * math.cos(math.radians(plat)) * math.sin(math.radians(plng - lng) / 2) ** 2
        )
        if 3958.8 * 2 * math.asin(math.sqrt(a)) <= miles:
            ids.append(pid)
    return ids
