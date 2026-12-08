from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone

from .property import Property


class DealAnalysis(models.Model):
    """A saved deal analysis. Only the inputs are stored; results are always worked
    out fresh by app/deal_calculations.py, so they can't go stale or disagree."""

    TYPES = [
        ("flip", "Fix-and-Flip"),
        ("wholesale", "Wholesale"),
        ("rental", "Rental"),
        ("novation", "Novation"),
        ("listing", "Seller net sheet"),
        ("asis", "As-is vs. list it"),
        ("commission", "Commission"),
        ("payment", "Monthly payment"),
        ("sellerfinance", "Seller financing"),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="deal_analyses")
    name = models.CharField(max_length=120)
    analysis_type = models.CharField(max_length=20, choices=TYPES, default="flip")
    property = models.ForeignKey(
        Property, on_delete=models.SET_NULL, null=True, blank=True, related_name="deal_analyses"
    )
    address = models.CharField(max_length=255, blank=True)  # for deals that aren't in the property database
    inputs = models.JSONField(default=dict)  # field -> entered text
    sources = models.JSONField(default=dict)  # field -> "you" / "property" (imported) / "assumption" (default)
    notes = models.TextField(blank=True)
    is_example = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-updated_at", "-id"]

    def __str__(self):
        return self.name

    def kind_label(self):
        return self.get_analysis_type_display()

    def display_address(self):
        if self.property_id:
            prop = self.property
            return f"{prop.address}, {prop.city} {prop.zip_code}".strip(", ")
        return self.address
