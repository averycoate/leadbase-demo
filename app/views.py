import re

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .models import Property, PropertyView
from .property_filters import OWNER_DEMOGRAPHIC_FIELDS
from .settings_views import _csv_text, user_prefs

# The landing page FAQ (question, answer).
LANDING_FAQ = [
    (
        "What is LeadBase RE?",
        "Software for finding off-market real estate leads and running the numbers on them. You pull a list of owners "
        "with Build a List, then use the Deal Analyzer to work out your offer. Most people use it for wholesaling, but "
        "flippers, landlords and agents use the same tools.",
    ),
    (
        "Do I need experience?",
        "No. If you're new, wholesaling is a common place to start because you don't need to buy a house or have much "
        "money up front. Every result in the Deal Analyzer shows how it was worked out.",
    ),
    (
        "What if a seller wants more than a cash offer?",
        "Try a novation: you agree on a price the seller is happy with, fix the house up a little and list it with an "
        "agent, and keep the difference when it sells. The Deal Analyzer compares it with wholesaling side by side. If "
        "they own the house outright and don't need all the money at once, try seller financing: the Deal Analyzer "
        "works out the monthly payment and the balloon.",
    ),
    (
        "Where does the property data come from?",
        "This version runs on made-up sample data, so you can try every filter without a data account.",
    ),
    (
        "Is there more?",
        "Yes. The CRM, Dialer, texting and email, contracts, teams and reports are available in the full version, "
        "on request.",
    ),
]


def index(request):
    if request.user.is_authenticated:
        return redirect(user_prefs(request.user).home_page)  # also where the installed app opens
    return render(request, "app/index.html", {"faqs": LANDING_FAQ})


def landing_page(request):
    """The landing page even when logged in (the logo and Log out go here)."""
    return render(request, "app/index.html", {"faqs": LANDING_FAQ})


def about(request):
    return render(request, "app/about.html")


# Menu items for the parts that are only in the full version: slug -> name.
FULL_VERSION_FEATURES = {
    "crm": "CRM",
    "dialer": "Dialer",
    "marketing": "Texting and email",
    "contracts": "Contracts",
    "my-properties": "My Properties",
    "my-lists": "My Lists",
    "reports": "Reports",
    "tasks": "Tasks and reminders",
    "team": "Teams",
}


def full_version(request, feature):
    """What a menu item for a part of LeadBase RE that isn't in this version opens."""
    name = FULL_VERSION_FEATURES.get(feature)
    if name is None:
        raise Http404
    return render(request, "app/full_version.html", {"feature": name, "feature_slug": feature})


# (header, how to get it) for property CSV downloads (Build a List results).
PROPERTY_CSV_COLUMNS = [
    ("Address", lambda p: p.address),
    ("City", lambda p: p.city),
    ("State", lambda p: p.state),
    ("ZIP Code", lambda p: p.zip_code),
    ("Property Type", lambda p: p.property_type),
    ("Bedrooms", lambda p: p.bedrooms),
    ("Bathrooms", lambda p: p.bathrooms),
    ("Square Feet", lambda p: p.square_feet),
    ("Year Built", lambda p: p.year_built),
    ("Price", lambda p: p.price),
    ("Estimated Value", lambda p: p.estimated_value),
    ("Equity", lambda p: p.equity),
    ("Equity %", lambda p: p.equity_percentage),
    ("Last Sale Date", lambda p: p.last_sale_date),
    ("Last Sale Price", lambda p: p.last_sale_price),
    ("Owner Name", lambda p: p.owner_name),
    ("Mailing Address", lambda p: p.mailing_address),
    ("Mailing City", lambda p: p.mailing_city),
    ("Mailing State", lambda p: p.mailing_state),
    ("Mailing ZIP", lambda p: p.mailing_zip),
    ("Absentee Owner", lambda p: p.absentee_owner),
    ("Vacant", lambda p: p.long_term_vacant or p.usps_vacancy),
    ("Pre-foreclosure", lambda p: p.pre_foreclosure),
    ("Tax Delinquent", lambda p: p.financial_tax_delinquent),
]
EXPORT_ROW_LIMIT = 10000


def property_csv_response(properties, filename):
    rows = [[header for header, _get in PROPERTY_CSV_COLUMNS]]
    for prop in properties:
        rows.append(
            [
                "" if value is None else ("Yes" if value is True else "No" if value is False else value)
                for value in (get(prop) for _header, get in PROPERTY_CSV_COLUMNS)
            ]
        )
    response = HttpResponse("﻿" + _csv_text(rows), content_type="text/csv; charset=utf-8")
    # Keep the download name to safe characters (quotes etc. would break the header).
    safe_name = re.sub(r"[^A-Za-z0-9 ._-]+", "", filename).strip() or "properties"
    response["Content-Disposition"] = f'attachment; filename="{safe_name}.csv"'
    return response


# Owner phones and email (skip tracing) are only in the full version.
CONTACT_FIELD_NAMES = {"phone", "mobile_phone", "email"}
HIDDEN_FIELD_NAMES = {"id", "owner", "created_at", "data_updated_at", "private_to"} | OWNER_DEMOGRAPHIC_FIELDS


def property_field_rows(prop):
    """Every concrete field of a property as {label, value, name}, for the detail page's "More Details"."""
    rows = []
    for field in prop._meta.concrete_fields:
        if field.name in HIDDEN_FIELD_NAMES:
            continue
        label = field.verbose_name.replace("_", " ").title()
        if field.name in CONTACT_FIELD_NAMES:
            rows.append({"label": label, "value": "Available in the full version, on request.", "name": field.name})
            continue
        value = getattr(prop, field.name)
        if value is None or value == "":
            display_value = "Not available"
        elif isinstance(value, bool):
            display_value = "Yes" if value else "No"
        else:
            display_value = value
        rows.append({"label": label, "value": display_value, "name": field.name})
    return rows


@login_required(login_url="login")
def property_detail(request, property_id):
    property = get_object_or_404(Property.objects.visible_to([request.user]), id=property_id)
    if property.private_to_id is None:
        from .popularity import record

        record(request, [property.id])  # opening a property counts toward its search popularity

    # Change History; anything logged since the last visit is marked new.
    view = PropertyView.objects.filter(user=request.user, property=property).first()
    last_viewed_at = view.last_viewed_at if view else None
    changes = list(property.changes.all()[:100])
    for change in changes:
        change.is_new = last_viewed_at is None or change.changed_at > last_viewed_at
    PropertyView.objects.update_or_create(
        user=request.user, property=property, defaults={"last_viewed_at": timezone.now()}
    )

    return render(
        request,
        "app/propertydetail.html",
        {
            "property": property,
            "property_fields": property_field_rows(property),
            "changes": changes,
            "new_change_count": sum(change.is_new for change in changes),
            "data_updated_at": property.data_updated_at,
        },
    )
