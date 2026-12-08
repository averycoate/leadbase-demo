"""The "More Filters" panel's advanced sections: every filter's label, query name and choices.
Rendered by property_filters.html; the query names are the ones property_filters.py reads."""


def _group(kind, label, name, search_only=False, css="", **extra):
    return {"kind": kind, "label": label, "name": name, "search_only": search_only, "css": css, **extra}


def text(label, name, placeholder="", **kw):
    return _group("input", label, name, type="text", placeholder=placeholder, **kw)


def number(label, name, placeholder="", **kw):
    return _group("input", label, name, type="number", placeholder=placeholder, **kw)


def checks(label, name, options, aria=None, placeholder="Any", **kw):
    return _group("checks", label, name, options=options, aria=aria or label, placeholder=placeholder, **kw)


def yes_no(label, name, **kw):
    return checks(label, name, [("yes", "Yes"), ("no", "No")], **kw)


def number_range(label, name, placeholders=("Min", "Max"), step="", **kw):
    """Two number boxes, <name>_min and <name>_max."""
    return _group("range", label, name, placeholders=placeholders, step=step, **kw)


def dates(label, name, **kw):
    """ "<label> From" and "<label> To" date boxes, <name>_min and <name>_max."""
    return _group("dates", label, name, **kw)


def select(label, name, options, label_for=False, **kw):
    return _group("select", label, name, options=options, label_for=label_for, **kw)


def include(template, search_only=False):
    """A filter with its own markup (it reads the current search)."""
    return {"kind": "include", "template": template, "search_only": search_only, "css": ""}


# search_only: not shown on My Properties.
SECTIONS = [
    (
        "Ownership",
        [
            text("Owner Name", "owner_name", "Owner name"),
            checks(
                "Owner Type",
                "owner_type",
                [("individual", "Individual"), ("llc", "LLC"), ("corporation", "Corporation"), ("trust", "Trust")],
                aria="owner type",
                placeholder="Any owner type",
            ),
            checks(
                "Occupancy",
                "occupancy",
                [("owner_occupied", "Owner Occupied"), ("tenant_occupied", "Tenant Occupied"), ("vacant", "Vacant")],
                aria="occupancy",
                placeholder="Any occupancy",
            ),
            yes_no("Absentee Owner", "absentee_owner"),
            yes_no("Out-of-State Owner", "out_of_state_owner"),
            yes_no("Out-of-County Owner", "out_of_county_owner"),
            text("Mailing ZIP", "mailing_zip", "ZIP code"),
            yes_no("Different Mailing Address", "different_mailing_address"),
        ],
    ),
    (
        "Ownership Duration",
        [
            number("Ownership Since", "ownership_since", "Year"),
            number("Minimum Years Owned", "minimum_years_owned", "Years"),
            number("Maximum Years Owned", "maximum_years_owned", "Years"),
            checks(
                "Recently Purchased",
                "recently_purchased",
                [
                    ("last_6_months", "Last 6 Months"),
                    ("last_year", "Last Year"),
                    ("last_3_years", "Last 3 Years"),
                    ("last_5_years", "Last 5 Years"),
                ],
                aria="recently purchased",
            ),
            yes_no("Long-Term Owner", "long_term_owner"),
            number("Previous Owners", "previous_owners", "Min number"),
        ],
    ),
    (
        "Financial",
        [
            number_range("Estimated Value", "estimated_value"),
            number_range("Equity", "equity"),
            number_range("Equity Percentage", "equity_percentage", placeholders=("Min %", "Max %")),
            number_range("Loan Balance", "loan_balance"),
            number_range("Loan-to-Value", "loan_to_value", placeholders=("Min %", "Max %")),
            number_range("Monthly Payment", "monthly_payment"),
            number_range("Property Tax", "property_tax"),
            yes_no("Tax Delinquent (tax records)", "financial_tax_delinquent", aria="Tax Delinquent"),
        ],
    ),
    (
        "Sales / Transaction History",
        [
            dates("Last Sale Date", "last_sale_date"),
            number_range("Last Sale Price", "last_sale_price"),
            number_range("Days Since Sale", "days_since_sale"),
            number_range("Price Appreciation", "price_appreciation"),
            number_range("Appreciation Percentage", "appreciation_percentage", placeholders=("Min %", "Max %")),
            number("Number of Sales", "number_of_sales", "Min number"),
            yes_no("Cash Purchase", "cash_purchase"),
            yes_no("Arm's-Length Sale", "arms_length_sale"),
        ],
    ),
    (
        "Mortgage / Liens",
        [
            number_range("Mortgage Amount", "mortgage_amount"),
            text("Mortgage Lender", "mortgage_lender", "Lender"),
            number_range("Interest Rate", "interest_rate", placeholders=("Min %", "Max %")),
            checks(
                "Loan Type",
                "loan_type",
                [
                    ("conventional", "Conventional"),
                    ("fha", "FHA"),
                    ("va", "VA"),
                    ("usda", "USDA"),
                    ("heloc", "HELOC"),
                    ("other", "Other"),
                ],
                aria="loan type",
                placeholder="Any loan type",
            ),
            number("Number of Mortgages", "number_of_mortgages", "Min number"),
            yes_no("HELOC", "heloc"),
            number_range("Lien Amount", "lien_amount"),
            number("Number of Liens", "number_of_liens", "Min number"),
        ],
    ),
    (
        "Distress",
        [
            select(
                "Show properties with",
                "distress_match",
                [("", "All of the ticked signs"), ("any", "Any of the ticked signs")],
                css="distress-match",
                label_for=True,
            ),
            yes_no("Pre-Foreclosure", "pre_foreclosure"),
            yes_no("Foreclosure", "foreclosure"),
            yes_no("Auction", "auction"),
            yes_no("REO", "reo"),
            yes_no("Notice of Default", "notice_of_default"),
            yes_no("Bankruptcy", "bankruptcy"),
            yes_no("Probate", "probate"),
            yes_no("Estate", "estate"),
            yes_no("Divorce", "divorce"),
            yes_no("Tax Delinquent (distress list)", "distress_tax_delinquent", aria="Tax Delinquent"),
            yes_no("High Equity + Distressed", "high_equity_distressed"),
            yes_no("Absentee + Distressed", "absentee_distressed"),
        ],
    ),
    (
        "Tax",
        [
            number_range("Annual Property Tax", "annual_property_tax"),
            number_range("Tax Assessed Value", "tax_assessed_value"),
            number_range("Land Assessed Value", "land_assessed_value"),
            number_range("Building Assessed Value", "building_assessed_value"),
            number_range("Tax Rate", "tax_rate", placeholders=("Min %", "Max %")),
            number_range("Delinquent Amount", "delinquent_amount"),
            number("Delinquent Years", "delinquent_years", "Min years"),
            yes_no("Homestead Exemption", "homestead_exemption"),
        ],
    ),
    (
        "Vacancy",
        [
            checks(
                "Occupancy Status",
                "occupancy_status",
                [("occupied", "Occupied"), ("vacant", "Vacant"), ("unknown", "Unknown")],
                aria="occupancy status",
            ),
            number("Vacant Duration", "vacant_duration", "Min days"),
            yes_no("Long-Term Vacant", "long_term_vacant"),
            yes_no("USPS Vacancy", "usps_vacancy"),
            yes_no("Utility Vacancy Indicator", "utility_vacancy_indicator"),
            dates("Estimated Vacancy Date", "estimated_vacancy_date"),
        ],
    ),
    (
        "Rental / Landlord",
        [
            number_range("Estimated Rent", "estimated_rent"),
            number_range("Rent-to-Value Ratio", "rent_to_value_ratio", placeholders=("Min %", "Max %")),
            number_range("Cap Rate", "rental_landlord_cap_rate", placeholders=("Min %", "Max %")),
            number_range("Gross Rent", "gross_rent"),
            yes_no("Rental Property", "rental_property"),
            number_range("Number of Units", "number_of_units"),
            number("Units Occupied", "units_occupied", "Min units"),
            number("Units Vacant", "units_vacant", "Min units"),
            yes_no("Portfolio Landlord", "portfolio_landlord"),
            number("Properties Owned", "properties_owned", "Min number"),
        ],
    ),
    (
        "Condition",
        [
            checks(
                "Property Condition",
                "property_condition",
                [("excellent", "Excellent"), ("good", "Good"), ("fair", "Fair"), ("poor", "Poor")],
                aria="property condition",
            ),
            yes_no("Fixer Upper", "fixer_upper"),
            number_range("Estimated Repairs", "estimated_repairs"),
            yes_no("Deferred Maintenance", "deferred_maintenance"),
            yes_no("Fire Damage", "fire_damage"),
            yes_no("Water Damage", "water_damage"),
            yes_no("Foundation Issues", "foundation_issues"),
            checks(
                "Roof Condition",
                "roof_condition",
                [("excellent", "Excellent"), ("good", "Good"), ("fair", "Fair"), ("poor", "Poor")],
                aria="roof condition",
            ),
            yes_no("Structural Issues", "structural_issues"),
            yes_no("Code Violations", "condition_code_violations"),
            yes_no("Recent Renovations", "recent_renovations"),
        ],
    ),
    (
        "Building Characteristics",
        [
            number("Stories", "stories", "Min stories"),
            number("Units", "units", "Min units"),
            number("Garage Spaces", "garage_spaces", "Min spaces"),
            number("Parking Spaces", "parking_spaces", "Min spaces"),
            yes_no("Basement", "basement"),
            yes_no("Finished Basement", "finished_basement"),
            yes_no("Attic", "attic"),
            yes_no("Pool", "pool"),
            yes_no("Fireplace", "fireplace"),
            text("HVAC", "hvac", "HVAC type"),
            text("Roof Type", "roof_type", "Roof type"),
            text("Exterior Material", "exterior_material", "Material"),
            text("Construction Type", "construction_type", "Construction"),
        ],
    ),
    (
        "Land / Zoning",
        [
            text("Zoning", "zoning", "Zoning"),
            checks(
                "Land Use",
                "land_use",
                [
                    ("residential", "Residential"),
                    ("commercial", "Commercial"),
                    ("industrial", "Industrial"),
                    ("agricultural", "Agricultural"),
                    ("multifamily", "Multifamily"),
                ],
                aria="land use",
            ),
            number_range("Buildable Acres", "buildable_acres"),
            number("Parcel Count", "parcel_count", "Min parcels"),
            text("Subdivision", "subdivision", "Subdivision"),
            yes_no("Corner Lot", "corner_lot"),
            yes_no("Waterfront", "waterfront"),
            text("Flood Zone", "flood_zone", "Flood zone"),
            yes_no("Wetlands", "wetlands"),
            yes_no("Easements", "easements"),
            yes_no("Opportunity Zone", "opportunity_zone"),
        ],
    ),
    (
        "Investment",
        [
            number_range("Cap Rate", "investment_cap_rate", placeholders=("Min %", "Max %")),
            number_range("Cash-on-Cash Return", "cash_on_cash_return", placeholders=("Min %", "Max %")),
            number_range("ROI", "roi", placeholders=("Min %", "Max %")),
            number_range("Rent / Value Ratio", "rent_value_ratio", placeholders=("Min %", "Max %")),
            number_range("Appreciation", "appreciation", placeholders=("Min %", "Max %")),
            number_range("ARV", "arv"),
            number_range("Potential Profit", "potential_profit"),
            number_range("Investment Score", "investment_score"),
            number_range("Deal Score", "deal_score"),
        ],
    ),
    (
        "Legal / Public Records",
        [
            yes_no("Code Violations", "legal_code_violations"),
            yes_no("Open Permits", "open_permits"),
            yes_no("Expired Permits", "expired_permits"),
            yes_no("Liens", "liens"),
            yes_no("Judgments", "judgments"),
            yes_no("Lawsuits", "lawsuits"),
            text("Deed Type", "deed_type", "Deed type"),
            dates("Deed Recording Date", "deed_recording_date"),
            text("Parcel ID", "parcel_id", "Parcel ID"),
        ],
    ),
    (
        "Owner",
        [
            number("Length of Residence", "length_of_residence", "Min years"),
            checks(
                "Homeowner / Renter",
                "homeowner_renter",
                [("homeowner", "Homeowner"), ("renter", "Renter")],
                aria="homeowner renter",
            ),
            number("Number of Properties Owned", "number_of_properties_owned", "Min properties"),
            number("Portfolio Size", "portfolio_size", "Min properties"),
        ],
    ),
    (
        "Contact / Skip Trace",
        [
            yes_no("Phone Available", "phone_available"),
            yes_no("Mobile Phone", "mobile_phone"),
            yes_no("Email Available", "email_available"),
            yes_no("Multiple Phone Numbers", "multiple_phone_numbers"),
            yes_no("Multiple Emails", "multiple_emails"),
            checks("DNC Status", "dnc_status", [("on_dnc", "On DNC"), ("not_on_dnc", "Not on DNC")]),
            number_range("Contactability Score", "contactability_score"),
            yes_no("Skip Traced", "skip_traced"),
            dates("Last Verified Contact", "last_verified_contact"),
            checks(
                "Phone Type",
                "phone_type",
                [("mobile", "Mobile"), ("landline", "Landline"), ("voip", "VoIP")],
                aria="phone type",
            ),
        ],
    ),
    (
        "Lead / List",
        [
            checks(
                "Lead Status",
                "lead_status",
                [("new", "New"), ("contacted", "Contacted"), ("qualified", "Qualified"), ("closed", "Closed")],
                aria="lead status",
            ),
            text("Lead Source", "lead_source", "Lead source"),
            number_range("Lead Score", "lead_score"),
            checks("Priority", "priority", [("low", "Low"), ("medium", "Medium"), ("high", "High")], aria="priority"),
            text("Tags", "tags", "Tags"),
            dates("Date Added", "date_added"),
            dates("Last Contacted", "last_contacted"),
            number("Contact Attempts", "contact_attempts", "Min attempts"),
            text("Campaign", "campaign", "Campaign"),
            dates("Follow-up Date", "follow_up_date"),
        ],
    ),
    (
        "Custom / Advanced",
        [
            text("Custom Field", "custom_field", "Field name"),
            text("Custom Value", "custom_value", "Value"),
            select("Include / Exclude", "include_exclude", [("include", "Include"), ("exclude", "Exclude")]),
            number("Result Limit", "result_limit", "Maximum results", search_only=True),
            include("app/filter_sort.html", search_only=True),
            select(
                "Sort Direction",
                "sort_direction",
                [("ascending", "Ascending"), ("descending", "Descending")],
                search_only=True,
            ),
        ],
    ),
]
