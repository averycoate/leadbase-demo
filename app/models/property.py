from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone


class PropertyQuerySet(models.QuerySet):
    def public(self):
        return self.filter(private_to__isnull=True)

    def visible_to(self, accounts):
        return self.filter(models.Q(private_to__isnull=True) | models.Q(private_to__in=list(accounts)))


class Property(models.Model):
    objects = PropertyQuerySet.as_manager()
    # Search popularity, updated nightly: "" / "under" = Under the radar, "occasional", "popular".
    POPULARITY = [("under", "Under the radar"), ("occasional", "Seen occasionally"), ("popular", "Popular")]
    popularity = models.CharField(max_length=12, blank=True, db_index=True)
    popularity_under_on = models.DateField(null=True, blank=True)  # last day it was Under the radar
    # Imported from someone's own spreadsheet: only that account sees it.
    private_to = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    # Identity and location
    external_id = models.CharField(max_length=50, unique=True, null=True, blank=True)
    address = models.CharField(max_length=400)
    city = models.CharField(max_length=300)
    state = models.CharField(max_length=100)
    zip_code = models.CharField(max_length=10)
    # Map position (exact from real data; approximate for test data, see app/geo.py).
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    county = models.CharField(max_length=150, blank=True)
    property_or_place_name = models.CharField(max_length=300, blank=True)
    property_type = models.CharField(max_length=40, blank=True)
    status = models.CharField(max_length=30, blank=True)
    parcel_id = models.CharField(max_length=80, blank=True)
    subdivision = models.CharField(max_length=200, blank=True)

    # Physical characteristics
    bedrooms = models.PositiveIntegerField(null=True, blank=True)
    bathrooms = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    square_feet = models.PositiveIntegerField(null=True, blank=True)
    year_built = models.PositiveSmallIntegerField(null=True, blank=True)
    lot_size = models.DecimalField(max_digits=10, decimal_places=3, null=True, blank=True)
    stories = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True)
    units = models.PositiveIntegerField(null=True, blank=True)
    number_of_units = models.PositiveIntegerField(null=True, blank=True)
    units_occupied = models.PositiveIntegerField(null=True, blank=True)
    units_vacant = models.PositiveIntegerField(null=True, blank=True)
    garage_spaces = models.PositiveSmallIntegerField(null=True, blank=True)
    parking_spaces = models.PositiveSmallIntegerField(null=True, blank=True)
    basement = models.BooleanField(null=True, blank=True)
    finished_basement = models.BooleanField(null=True, blank=True)
    attic = models.BooleanField(null=True, blank=True)
    pool = models.BooleanField(null=True, blank=True)
    fireplace = models.BooleanField(null=True, blank=True)
    hvac = models.CharField(max_length=80, blank=True)
    roof_type = models.CharField(max_length=80, blank=True)
    exterior_material = models.CharField(max_length=100, blank=True)
    construction_type = models.CharField(max_length=100, blank=True)
    property_condition = models.CharField(max_length=40, blank=True)
    fixer_upper = models.BooleanField(null=True, blank=True)
    estimated_repairs = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    deferred_maintenance = models.BooleanField(null=True, blank=True)
    fire_damage = models.BooleanField(null=True, blank=True)
    water_damage = models.BooleanField(null=True, blank=True)
    foundation_issues = models.BooleanField(null=True, blank=True)
    roof_condition = models.CharField(max_length=60, blank=True)
    structural_issues = models.BooleanField(null=True, blank=True)
    condition_code_violations = models.BooleanField(null=True, blank=True)
    recent_renovations = models.BooleanField(null=True, blank=True)

    # Ownership
    owner_name = models.CharField(max_length=200, blank=True)
    owner_type = models.CharField(max_length=40, blank=True)
    occupancy = models.CharField(max_length=40, blank=True)
    occupancy_status = models.CharField(max_length=40, blank=True)
    absentee_owner = models.BooleanField(null=True, blank=True)
    out_of_state_owner = models.BooleanField(null=True, blank=True)
    out_of_county_owner = models.BooleanField(null=True, blank=True)
    mailing_address = models.CharField(max_length=400, blank=True)
    mailing_city = models.CharField(max_length=200, blank=True)
    mailing_state = models.CharField(max_length=100, blank=True)
    mailing_zip = models.CharField(max_length=10, blank=True)
    different_mailing_address = models.BooleanField(null=True, blank=True)
    ownership_since = models.PositiveSmallIntegerField(null=True, blank=True)
    years_owned = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True)
    recently_purchased = models.CharField(max_length=30, blank=True)
    long_term_owner = models.BooleanField(null=True, blank=True)
    previous_owners = models.PositiveSmallIntegerField(null=True, blank=True)
    deed_type = models.CharField(max_length=80, blank=True)
    deed_recording_date = models.DateField(null=True, blank=True)
    owner_age = models.PositiveSmallIntegerField(null=True, blank=True)
    household_income = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    marital_status = models.CharField(max_length=40, blank=True)
    length_of_residence = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True)
    homeowner_renter = models.CharField(max_length=30, blank=True)
    estimated_net_worth = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    portfolio_size = models.PositiveIntegerField(null=True, blank=True)
    properties_owned = models.PositiveIntegerField(null=True, blank=True)
    number_of_properties_owned = models.PositiveIntegerField(null=True, blank=True)
    portfolio_landlord = models.BooleanField(null=True, blank=True)

    # Value, equity, mortgage, and investment
    price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    estimated_value = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    equity = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    equity_percentage = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    loan_balance = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    loan_to_value = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    monthly_payment = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    mortgage_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    mortgage_lender = models.CharField(max_length=200, blank=True)
    interest_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    loan_type = models.CharField(max_length=80, blank=True)
    number_of_mortgages = models.PositiveSmallIntegerField(null=True, blank=True)
    heloc = models.BooleanField(null=True, blank=True)
    lien_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    number_of_liens = models.PositiveSmallIntegerField(null=True, blank=True)
    investment_cap_rate = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    cash_on_cash_return = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    roi = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    rent_value_ratio = models.DecimalField(max_digits=7, decimal_places=3, null=True, blank=True)
    rent_to_value_ratio = models.DecimalField(max_digits=7, decimal_places=3, null=True, blank=True)
    appreciation = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    arv = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    potential_profit = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    investment_score = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    deal_score = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)

    # Sale history
    last_sale_date = models.DateField(null=True, blank=True)
    last_sale_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    days_since_sale = models.PositiveIntegerField(null=True, blank=True)
    price_appreciation = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    appreciation_percentage = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    number_of_sales = models.PositiveSmallIntegerField(null=True, blank=True)
    cash_purchase = models.BooleanField(null=True, blank=True)
    arms_length_sale = models.BooleanField(null=True, blank=True)

    # Taxes and assessments
    property_tax = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    annual_property_tax = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    tax_assessed_value = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    land_assessed_value = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    building_assessed_value = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    tax_rate = models.DecimalField(max_digits=7, decimal_places=3, null=True, blank=True)
    financial_tax_delinquent = models.BooleanField(null=True, blank=True)
    distress_tax_delinquent = models.BooleanField(null=True, blank=True)
    delinquent_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    delinquent_years = models.PositiveSmallIntegerField(null=True, blank=True)
    homestead_exemption = models.BooleanField(null=True, blank=True)

    # Distress and legal indicators
    pre_foreclosure = models.BooleanField(null=True, blank=True)
    foreclosure = models.BooleanField(null=True, blank=True)
    auction = models.BooleanField(null=True, blank=True)
    reo = models.BooleanField(null=True, blank=True)
    notice_of_default = models.BooleanField(null=True, blank=True)
    bankruptcy = models.BooleanField(null=True, blank=True)
    probate = models.BooleanField(null=True, blank=True)
    estate = models.BooleanField(null=True, blank=True)
    divorce = models.BooleanField(null=True, blank=True)
    high_equity_distressed = models.BooleanField(null=True, blank=True)
    absentee_distressed = models.BooleanField(null=True, blank=True)
    legal_code_violations = models.BooleanField(null=True, blank=True)
    open_permits = models.PositiveSmallIntegerField(null=True, blank=True)
    expired_permits = models.PositiveSmallIntegerField(null=True, blank=True)
    liens = models.BooleanField(null=True, blank=True)
    judgments = models.BooleanField(null=True, blank=True)
    lawsuits = models.BooleanField(null=True, blank=True)

    # Vacancy
    vacant_duration = models.PositiveIntegerField(null=True, blank=True)
    long_term_vacant = models.BooleanField(null=True, blank=True)
    usps_vacancy = models.BooleanField(null=True, blank=True)
    utility_vacancy_indicator = models.BooleanField(null=True, blank=True)
    estimated_vacancy_date = models.DateField(null=True, blank=True)

    # Rental
    estimated_rent = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    rental_landlord_cap_rate = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    gross_rent = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    rental_property = models.BooleanField(null=True, blank=True)

    # Land and zoning
    buildable_acres = models.DecimalField(max_digits=10, decimal_places=3, null=True, blank=True)
    parcel_count = models.PositiveSmallIntegerField(null=True, blank=True)
    corner_lot = models.BooleanField(null=True, blank=True)
    waterfront = models.BooleanField(null=True, blank=True)
    flood_zone = models.CharField(max_length=40, blank=True)
    wetlands = models.BooleanField(null=True, blank=True)
    easements = models.BooleanField(null=True, blank=True)
    opportunity_zone = models.BooleanField(null=True, blank=True)
    zoning = models.CharField(max_length=100, blank=True)
    land_use = models.CharField(max_length=100, blank=True)

    # Contact / skip tracing (fictional demo data)
    phone = models.CharField(max_length=30, blank=True)
    mobile_phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    email_available = models.BooleanField(null=True, blank=True)
    multiple_phone_numbers = models.BooleanField(null=True, blank=True)
    multiple_emails = models.BooleanField(null=True, blank=True)
    dnc_status = models.BooleanField(null=True, blank=True)
    contactability_score = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    skip_traced = models.BooleanField(null=True, blank=True)
    last_verified_contact = models.DateField(null=True, blank=True)
    phone_type = models.CharField(max_length=40, blank=True)

    # Lead management
    lead_status = models.CharField(max_length=40, blank=True)
    lead_source = models.CharField(max_length=100, blank=True)
    lead_score = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    priority = models.CharField(max_length=30, blank=True)
    tags = models.CharField(max_length=500, blank=True)
    last_contacted = models.DateField(null=True, blank=True)
    contact_attempts = models.PositiveIntegerField(default=0)
    campaign = models.CharField(max_length=150, blank=True)
    follow_up_date = models.DateField(null=True, blank=True)

    # Application relationships and metadata
    owner = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="properties")
    demo_only = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    # When the property's data last actually changed. Set on creation and by the
    # import command only when a re-imported row differs (a plain re-save doesn't count).
    data_updated_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"{self.address}, {self.city}, {self.state}"


class SavedSearch(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="saved_searches")
    name = models.CharField(max_length=120)
    filters = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        constraints = [models.UniqueConstraint(fields=["user", "name"], name="unique_saved_search_name_per_user")]

    def __str__(self):
        return f"{self.name} ({self.user.username})"


# Property fields whose changes the import records (Change History, "Updated" badges).
# Every other field still moves data_updated_at, but isn't treated as news.
TRACKED_CHANGE_FIELDS = [
    "price",
    "estimated_value",
    "equity",
    "status",
    "owner_name",
    "occupancy_status",
    "pre_foreclosure",
    "foreclosure",
    "auction",
    "notice_of_default",
    "financial_tax_delinquent",
    "long_term_vacant",
    "usps_vacancy",
]
MONEY_FIELDS = {"price", "estimated_value", "equity"}


class PropertyChange(models.Model):
    """One field of one property changing during an import (old and new values as text)."""

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="changes")
    field_name = models.CharField(max_length=60)
    old_value = models.TextField(blank=True)
    new_value = models.TextField(blank=True)
    changed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-changed_at", "-id"]
        indexes = [models.Index(fields=["property", "changed_at"])]

    @staticmethod
    def to_text(value):
        return "" if value is None else str(value)

    # Plain methods, not @property: the "property" field above shadows the builtin here.
    # Templates call them without parentheses: {{ change.summary }}
    def label(self):
        return Property._meta.get_field(self.field_name).verbose_name.replace("_", " ").capitalize()

    def _display(self, text):
        if text == "":
            return "—"
        if self.field_name in MONEY_FIELDS:
            try:
                return "${:,.0f}".format(float(text))
            except ValueError:
                return text
        if text in ("True", "False"):
            return "Yes" if text == "True" else "No"
        if self.field_name in ("status", "occupancy_status"):
            return text.replace("_", " ").capitalize()
        return text

    def old_display(self):
        return self._display(self.old_value)

    def new_display(self):
        return self._display(self.new_value)

    def summary(self):
        return f"{self.label()}: {self.old_display()} → {self.new_display()}"

    def __str__(self):
        return f"{self.property} · {self.summary()}"


class PropertyView(models.Model):
    """When a user last opened a property's detail page; clears its "Updated" badge."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="property_views")
    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="views")
    last_viewed_at = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "property"], name="unique_view_per_user_property")]


class SearchSighting(models.Model):
    """A property came up in someone's search (Build a List results or map) or its page was opened from one.
    One row per property, searcher and day. Only anonymous counts are
    ever shown (app/popularity.py)."""

    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="+")
    searcher = models.PositiveIntegerField(db_index=True)  # the person's account id
    day = models.DateField(db_index=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["property", "searcher", "day"], name="one_sighting_per_day")]


class DailyJob(models.Model):
    """When a once-a-day job last ran (so pages can run it if no scheduler did)."""

    name = models.CharField(max_length=40, unique=True)
    last_run = models.DateField()
