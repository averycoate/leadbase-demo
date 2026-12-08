from django.contrib import admin

from .models import ContactMessage, DealAnalysis, Property, SiteSettings

admin.site.register(Property)
admin.site.register(DealAnalysis)
admin.site.register(SiteSettings)
admin.site.site_header = "LeadBase RE admin"


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ("created_at", "name", "email", "topic", "seen")
    list_filter = ("topic", "seen")
    search_fields = ("name", "email", "message")
