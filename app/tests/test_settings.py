import re

from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.test import TestCase

from app.models import (
    UserSettings,
)

from .helpers import APP_DIR, LoggedInTestCase, make_user


class SettingsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("setter", password="old-pass-123")
        self.client.force_login(self.user)

    def prefs(self):
        return UserSettings.objects.get_or_create(user=self.user)[0]

    def test_account_and_password(self):
        self.client.post(
            "/settings/", {"action": "profile", "first_name": "Jordan", "last_name": "C", "email": "a@b.com"}
        )
        self.user.refresh_from_db()
        self.assertEqual((self.user.first_name, self.prefs().pending_email), ("Jordan", "a@b.com"))
        self.assertContains(self.client.post("/settings/", {"action": "profile", "email": "nope"}), "valid email")
        bad = self.client.post(
            "/settings/",
            {
                "action": "password",
                "old_password": "wrong",
                "new_password1": "Brand-new-77",
                "new_password2": "Brand-new-77",
            },
        )
        self.assertEqual(bad.status_code, 200)
        self.client.post(
            "/settings/",
            {
                "action": "password",
                "old_password": "old-pass-123",
                "new_password1": "Brand-new-77",
                "new_password2": "Brand-new-77",
            },
        )
        self.assertEqual(self.client.get("/settings/").status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("Brand-new-77"))

    def test_deal_defaults(self):
        bad = self.client.post("/settings/deals/", {"deal_type": "rental", "vacancy_percent": "150"})
        self.assertContains(bad, "Must be between")
        self.client.post(
            "/settings/deals/",
            {"deal_type": "rental", "vacancy_percent": "8", "interest_rate": "6.5", "buyer_percent": ""},
        )
        response = self.client.get("/deals/new/")
        self.assertEqual(response.context["analysis_type"], "rental")
        rental = {
            field["key"]: field
            for step in response.context["all_sections"]["rental"]
            for field in step["fields"]
            if not field.get("is_rule")
        }
        self.assertEqual((rental["vacancy_percent"]["value"], rental["interest_rate"]["value"]), ("8", "6.5"))
        self.assertEqual(rental["vacancy_percent"]["source"], "assumption")
        wholesale = {
            field["key"]: field
            for step in response.context["all_sections"]["wholesale"]
            for field in step["fields"]
            if not field.get("is_rule")
        }
        self.assertEqual(wholesale["buyer_percent"]["value"], "")


class WindowsDateFormatTests(TestCase):
    """strftime codes like %-d and %-I work on Linux but crash on Windows ("Invalid format string")."""

    def test_no_platform_specific_date_codes(self):
        app_dir = APP_DIR
        offenders = []
        for path in app_dir.rglob("*.py"):
            if "tests" in path.relative_to(app_dir).parts or "migrations" in path.parts:
                continue
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if re.search(r"%-[a-zA-Z]|%#[a-zA-Z]", line):
                    offenders.append(f"{path.name}:{number}")
        self.assertEqual(offenders, [])


class ResetSiteTests(TestCase):
    def test_tour_never_covers_the_terms_page(self):
        user = make_user("fresh")
        self.client.force_login(user)
        page = self.client.get("/legal/accept/")
        self.assertNotContains(page, 'data-auto="1"')


class AccountSettingTests(LoggedInTestCase):
    username = "batcha"

    def test_password_rules(self):
        for weak in ("lalalala", "lalalalalala", "1234567890123"):
            with self.assertRaises(ValidationError):
                validate_password(weak)
        validate_password("Corner-house-77")
        self.client.logout()
        self.assertContains(self.client.get("/register/"), "At least 10 characters")
