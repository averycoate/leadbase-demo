"""Contact page and privacy requests. Messages are read in the admin."""

from django.contrib.auth.models import User
from django.core.mail import send_mail
from django.shortcuts import redirect, render
from django.urls import reverse

from .models import ContactMessage, SiteSettings
from .ratelimit import client_ip, over_limit
from .site_links import social_links


def _tell_staff(subject):
    emails = list(User.objects.filter(is_staff=True, is_active=True).exclude(email="").values_list("email", flat=True))
    if emails:
        send_mail(subject, "Read it in the admin under Contact messages.", None, emails, fail_silently=True)


def contact_context(request):
    settings = SiteSettings.get()
    return {
        "support_email": settings.support_email,
        "business_name_address": settings.business_name_address,
        "social_links": social_links(settings),
        "analytics": settings.analytics if settings.analytics_id else "",
        "analytics_id": settings.analytics_id,
    }


def contact_page(request):
    settings = SiteSettings.get()
    user = request.user if request.user.is_authenticated else None
    errors = {}
    form = {
        "name": (user.get_full_name() or user.username) if user else "",
        "email": user.email if user else "",
        "topic": request.GET.get("topic", "question"),
        "message": "",
    }
    if request.method == "POST":
        form = {key: request.POST.get(key, "").strip() for key in ("name", "email", "topic", "message")}
        if request.POST.get("website"):  # hidden box; bots fill it in
            return redirect(reverse("contact") + "?sent=1")
        if over_limit(f"contact:{client_ip(request)}", 5):
            errors["form"] = "Too many messages from here. Try again in an hour."
        if not form["name"]:
            errors["name"] = "Your name, please."
        if not form["email"] or "@" not in form["email"]:
            errors["email"] = "An email address we can answer you at."
        if not form["message"]:
            errors["message"] = "What would you like to tell us?"
        if form["topic"] not in dict(ContactMessage.TOPICS) or form["topic"] == "privacy":
            form["topic"] = "other"
        if not errors:
            message = ContactMessage.objects.create(
                user=user,
                name=form["name"][:120],
                email=form["email"][:254],
                topic=form["topic"],
                message=form["message"][:5000],
            )
            _tell_staff(f"Contact form ({message.get_topic_display()}) from {message.name}")
            request.session["contact_sent_email"] = message.email
            return redirect(reverse("contact") + "?sent=1")
    sent = request.GET.get("sent") == "1"
    return render(
        request,
        "app/contact.html",
        {
            "settings": settings,
            "form": form,
            "errors": errors,
            "sent": sent,
            "sent_email": request.session.get("contact_sent_email", "") if sent else "",
            "topics": [topic for topic in ContactMessage.TOPICS if topic[0] != "privacy"],
        },
    )


PRIVACY_WHO = [
    ("owner", "A property owner (not a LeadBase RE user)"),
    ("user", "A LeadBase RE user"),
    ("agent", "Someone acting for another person (authorized agent)"),
    ("other", "Someone else"),
]
PRIVACY_ASKS = [
    ("know", "Tell me what information you have about me"),
    ("delete", "Delete my information"),
    ("correct", "Correct my information"),
    ("optout", "Don't sell or share my information"),
    ("other", "Something else"),
]


def privacy_request(request):
    """Public "Privacy requests" page: anyone (property owners included) can ask what we have about them, or to
    correct or delete it. It lands in Site settings → Messages as a "Privacy request" for staff to verify and answer
    within the time the law allows."""
    errors = {}
    form = {
        "name": "",
        "email": "",
        "who": "owner",
        "ask": "know",
        "address": "",
        "state": "",
        "details": "",
    }
    if request.method == "POST":
        form = {key: request.POST.get(key, "").strip() for key in form}
        if request.POST.get("website"):  # hidden box; bots fill it in
            return redirect(reverse("privacyrequest") + "?sent=1")
        if over_limit(f"privacy:{client_ip(request)}", 5):
            errors["form"] = "Too many requests from here. Try again in an hour."
        if not form["name"]:
            errors["name"] = "Your full name, please."
        if not form["email"] or "@" not in form["email"]:
            errors["email"] = "An email address we can answer you at."
        if form["who"] not in dict(PRIVACY_WHO):
            form["who"] = "other"
        if form["ask"] not in dict(PRIVACY_ASKS):
            form["ask"] = "other"
        if form["who"] == "owner" and not form["address"]:
            errors["address"] = "The property address, so we can find the record."
        if not errors:
            text = "\n".join(
                [
                    f"Request: {dict(PRIVACY_ASKS)[form['ask']]}",
                    f"From: {dict(PRIVACY_WHO)[form['who']]}",
                    f"Property address: {form['address'] or '(not given)'}",
                    f"State they live in: {form['state'] or '(not given)'}",
                    "",
                    form["details"] or "(no details)",
                ]
            )
            user = request.user if request.user.is_authenticated else None
            message = ContactMessage.objects.create(
                user=user, name=form["name"][:120], email=form["email"][:254], topic="privacy", message=text[:5000]
            )
            _tell_staff(f"Privacy request ({dict(PRIVACY_ASKS)[form['ask']]}) from {message.name}")
            request.session["privacy_sent_email"] = message.email
            return redirect(reverse("privacyrequest") + "?sent=1")
    sent = request.GET.get("sent") == "1"
    return render(
        request,
        "app/privacy_request.html",
        {
            "form": form,
            "errors": errors,
            "sent": sent,
            "who": PRIVACY_WHO,
            "asks": PRIVACY_ASKS,
            "sent_email": request.session.get("privacy_sent_email", "") if sent else "",
        },
    )
