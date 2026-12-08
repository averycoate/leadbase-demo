import base64
import hashlib
import io
import re
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from app import botcheck, security
from app.hardening import PwnedPasswordValidator
from app.launch_checks import blanks, legal_placeholders
from app.legal import LEGAL_VERSION
from app.models import (
    AccountVerification,
    ContactMessage,
    TwoFactor,
    UserSettings,
)
from app.ratelimit import over_limit
from app.verify import delete_unconfirmed

from .helpers import cache_clear, make_user


class AccountFlowTests(TestCase):
    def setUp(self):
        self.user = make_user("owner")

    def test_log_out_returns_to_the_landing_page(self):
        self.client.force_login(self.user)
        response = self.client.post("/logout/")
        self.assertEqual(response["Location"], "/landing/")

    def test_wrong_password_keeps_username(self):
        page = self.client.post("/login/", {"username": "owner", "password": "nope"})
        self.assertContains(page, "don&#x27;t match")
        self.assertContains(page, 'value="owner"')

    def test_login_ignores_outside_next_urls(self):
        response = self.client.post("/login/", {"username": "owner", "password": "pw", "next": "https://evil.example/"})
        self.assertEqual(response["Location"], "/listbuilder/")

    def test_settings_rejects_invalid_email(self):
        self.client.force_login(self.user)
        self.assertContains(self.client.post("/settings/", {"email": "not-an-email"}), "valid email")
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "")
        self.client.post("/settings/", {"email": "me@example.com"})
        self.assertEqual(UserSettings.objects.get(user=self.user).pending_email, "me@example.com")


class RegisterPageTests(TestCase):
    def test_field_errors_keep_username(self):
        make_user("taken")
        page = self.client.post("/register/", {"username": "taken", "password1": "a", "password2": "b"})
        self.assertContains(page, "Create Your Account")
        self.assertContains(page, 'class="field-error"')
        self.assertContains(page, 'value="taken"')

    def test_successful_registration_logs_in(self):
        response = self.client.post(
            "/register/",
            {
                "username": "newbie",
                "email": "newbie@example.com",
                "password1": "Sturdy-pass-123",
                "password2": "Sturdy-pass-123",
                "agree": "on",
            },
        )
        self.assertEqual(response["Location"], "/verify/")
        self.assertTrue(User.objects.filter(username="newbie").exists())


class LegalTests(TestCase):
    def test_pages_are_public_and_linked(self):
        for url, text in (("/legal/terms/", "Terms of Service"), ("/legal/privacy/", "Privacy Policy")):
            page = self.client.get(url)
            self.assertContains(page, text)
            self.assertContains(page, "Draft")
            self.assertNotContains(page, "PropStream")
        self.assertContains(self.client.get("/"), "/legal/privacy/")

    def test_sign_up_needs_agreement(self):
        page = self.client.post(
            "/register/", {"username": "nope", "password1": "Sturdy-pass-123", "password2": "Sturdy-pass-123"}
        )
        self.assertContains(page, "Please agree to the Terms")
        self.assertFalse(User.objects.filter(username="nope").exists())
        self.client.post(
            "/register/",
            {
                "username": "yes",
                "email": "yes@example.com",
                "password1": "Sturdy-pass-123",
                "password2": "Sturdy-pass-123",
                "agree": "on",
            },
        )

        self.assertEqual(UserSettings.objects.get(user__username="yes").terms_version, LEGAL_VERSION)


class TotpTests(TestCase):
    def test_rfc6238_reference_values(self):
        # RFC 6238 test secret "12345678901234567890" (SHA-1), 6-digit codes.
        secret = base64.b32encode(b"12345678901234567890").decode()
        self.assertEqual(security._code(secret, 59 // 30), "287082")
        self.assertEqual(security._code(secret, 1111111109 // 30), "081804")
        self.assertEqual(security._code(secret, 1234567890 // 30), "005924")


class SecurityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("safe", password="Old-pass-123", email="safe@example.com")

    def login(self, client=None, password="Old-pass-123"):
        client = client or self.client
        return client.post("/login/", {"username": "safe", "password": password})

    def test_forgot_password_by_username_and_email(self):
        self.client.post("/password-reset/", {"email": "SAFE"})
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["safe@example.com"])
        link = re.search(r"http://\S+/password-reset/\S+/\S+/", mail.outbox[0].body).group(0)
        page = self.client.get(link, follow=True)
        form_url = page.redirect_chain[-1][0]
        response = self.client.post(form_url, {"new_password1": "New-pass-456!", "new_password2": "New-pass-456!"})
        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("New-pass-456!"))
        self.assertEqual(len(mail.outbox), 2)  # + the "your password was reset" security alert
        self.assertIn("Password reset", mail.outbox[1].subject)
        response = self.client.post("/password-reset/", {"email": "nobody@example.com"})
        self.assertEqual(response.status_code, 302)  # same answer whether or not the account exists
        self.assertEqual(len(mail.outbox), 2)

    def test_two_step_setup_login_and_backup_code(self):
        self.login()
        self.client.post("/settings/security/", {"action": "setup_start"})
        secret = self.client.session["2fa_setup_secret"]
        page = self.client.post(
            "/settings/security/", {"action": "setup_confirm", "code": security._code(secret, security.current_step())}
        ).content.decode()
        self.assertIn("Your backup codes", page)
        backup = re.findall(r"<code>([a-z2-9]{4}-[a-z2-9]{4})</code>", page)
        self.assertEqual(len(backup), 10)
        self.client.logout()
        response = self.login()
        self.assertEqual(response.url, "/login/code/")
        self.assertNotIn("_auth_user_id", self.client.session)
        page = self.client.post("/login/code/", {"code": "000000"}).content.decode()
        self.assertIn("didn", page)
        response = self.client.post("/login/code/", {"code": backup[0]})
        self.assertEqual(response.status_code, 302)
        self.assertIn("_auth_user_id", self.client.session)
        self.assertEqual(len(TwoFactor.objects.get().backup_codes), 9)
        self.client.logout()
        self.login()
        self.client.post("/login/code/", {"code": backup[0]})
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_code_cannot_be_reused(self):
        two_factor = TwoFactor.objects.create(user=self.user, secret=security.new_secret())
        code = security._code(two_factor.secret, security.current_step())
        self.assertEqual(security.verify(two_factor, code), "code")
        self.assertEqual(security.verify(two_factor, code), "")

    def test_too_many_wrong_passwords(self):
        cache.clear()
        for _ in range(security.MAX_FAILURES):
            self.login(password="wrong")
        page = self.login()  # even the right password waits now
        self.assertContains(page, "Too many wrong passwords")
        self.assertNotIn("_auth_user_id", self.client.session)
        cache.clear()


class VerifyTests(TestCase):
    FORM = {
        "username": "fresh",
        "email": "fresh@example.com",
        "password1": "Sturdy-pass-123",
        "password2": "Sturdy-pass-123",
        "agree": "on",
    }

    def setUp(self):
        cache_clear()

    def register(self, **extra):
        return self.client.post("/register/", {**self.FORM, **extra})

    def test_sign_up_with_a_used_email_says_nothing(self):
        make_user("old", email="Fresh@Example.com")
        page = self.register().content.decode()  # a used email: never said on the page; the owner gets a heads-up
        self.assertNotIn("already an account", page)
        self.assertIn("Check your email", page)
        self.assertFalse(User.objects.filter(username="fresh").exists())
        self.assertEqual([item.lower() for item in mail.outbox[0].to], ["fresh@example.com"])
        self.assertIn("tried to sign up", mail.outbox[0].subject)

    def test_changing_email_makes_old_links_stop(self):
        self.register()
        old_link = re.search(r"(/verify/email/[^/\s]+/)", mail.outbox[0].body).group(1)
        self.client.post("/verify/", {"action": "change_email", "email": "right@example.com"})
        self.assertEqual(User.objects.get(username="fresh").email, "right@example.com")
        self.assertContains(self.client.get(old_link), "older email address")
        self.assertEqual(len(mail.outbox), 2)

    def test_tampered_link_is_refused(self):
        self.register()
        self.assertContains(self.client.get("/verify/email/abc123/"), "isn&#x27;t valid")
        self.assertIsNone(AccountVerification.objects.get(user__username="fresh").verified_at)

    def test_sends_are_limited(self):
        self.register()
        for _ in range(5):
            self.client.post("/verify/", {"action": "resend"})
        page = self.client.post("/verify/", {"action": "resend"})
        self.assertContains(page, "a lot of tries")


class SafetyTests(TestCase):
    def setUp(self):
        cache_clear()

    def test_sign_ups_per_connection_are_limited(self):
        for n in range(5):
            self.client.post(
                "/register/",
                {
                    "username": f"bot{n}",
                    "email": f"bot{n}@example.com",
                    "password1": "Sturdy-pass-123",
                    "password2": "Sturdy-pass-123",
                    "agree": "on",
                },
            )
            self.client.logout()
        page = self.client.post(
            "/register/",
            {
                "username": "bot9",
                "email": "bot9@example.com",
                "password1": "Sturdy-pass-123",
                "password2": "Sturdy-pass-123",
                "agree": "on",
            },
        )
        self.assertContains(page, "Too many new accounts")
        self.assertFalse(User.objects.filter(username="bot9").exists())

    def test_password_reset_emails_rate_limited(self):
        make_user("forgetful", email="f@example.com")
        for _ in range(5):
            self.assertEqual(self.client.post("/password-reset/", {"email": "f@example.com"}).status_code, 302)
        self.assertEqual(len(mail.outbox), 3)

    @override_settings(TURNSTILE_SITE_KEY="site", TURNSTILE_SECRET_KEY="secret")
    def test_bot_check_on_sign_up(self):
        form = {
            "username": "human",
            "email": "h@example.com",
            "password1": "Sturdy-pass-123",
            "password2": "Sturdy-pass-123",
            "agree": "on",
        }
        page = self.client.get("/register/")
        self.assertContains(page, "challenges.cloudflare.com/turnstile")
        self.assertContains(self.client.post("/register/", form), "couldn&#x27;t confirm you&#x27;re a person")
        with mock.patch("app.botcheck.passed", return_value=True):
            self.assertEqual(self.client.post("/register/", {**form, "cf-turnstile-response": "tok"}).url, "/verify/")


class EmailChangeTests(TestCase):
    def setUp(self):
        cache_clear()
        self.user = make_user("mover", email="old@example.com")
        self.client.force_login(self.user)

    def change(self, email):
        return self.client.post("/settings/", {"action": "profile", "first_name": "Mo", "email": email})

    def test_new_email_waits_for_its_link(self):
        self.change("new@example.com")
        self.user.refresh_from_db()
        self.assertEqual((self.user.email, self.user.first_name), ("old@example.com", "Mo"))
        self.assertEqual({item.to[0] for item in mail.outbox}, {"new@example.com", "old@example.com"})
        link = re.search(
            r"(/settings/email/confirm/[^/\s]+/)",
            next(item.body for item in mail.outbox if item.to == ["new@example.com"]),
        ).group(1)
        self.assertContains(self.client.get("/settings/"), "Waiting for you to confirm")
        self.client.logout()
        self.assertContains(self.client.get(link), "Email changed")
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "new@example.com")

    def test_canceled_or_replaced_change_links_stop(self):
        self.change("first@example.com")
        first = re.search(r"(/settings/email/confirm/[^/\s]+/)", mail.outbox[0].body).group(1)
        self.change("second@example.com")
        self.assertContains(self.client.get(first), "canceled or replaced")
        self.client.post("/settings/", {"action": "cancel_email"})
        second = re.search(
            r"(/settings/email/confirm/[^/\s]+/)",
            [item for item in mail.outbox if item.to == ["second@example.com"]][0].body,
        ).group(1)
        self.assertContains(self.client.get(second), "canceled or replaced")
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "old@example.com")


class HardeningTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("safe", password="Old-pass-123!", email="safe@example.com")

    def test_security_headers(self):
        response = self.client.get("/")
        self.assertIn("frame-ancestors 'none'", response["Content-Security-Policy"])
        self.assertIn("geolocation=(self)", response["Permissions-Policy"])
        self.assertEqual(response["X-Frame-Options"], "DENY")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")

    def test_leaked_password_check(self):
        digest = hashlib.sha1(b"password123").hexdigest().upper()

        class FakeResponse(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with (
            override_settings(PWNED_PASSWORD_CHECK=True),
            mock.patch("urllib.request.urlopen", return_value=FakeResponse(f"{digest[5:]}:42\r\nABC:1".encode())),
        ):
            with self.assertRaises(ValidationError):
                PwnedPasswordValidator().validate("password123")

    def test_security_txt(self):
        self.assertContains(self.client.get("/.well-known/security.txt"), "Contact:")


class SecurityHardeningTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_reset_link_uses_our_own_address(self):
        make_user("resetme", email="r@example.com")
        with self.settings(SITE_URL="https://www.leadbase.example"):
            self.client.post("/password-reset/", {"email": "r@example.com"}, HTTP_HOST="127.0.0.1")
        self.assertIn("https://www.leadbase.example/password-reset/", mail.outbox[-1].body)

    def test_bot_check_after_3_wrong_passwords(self):
        User.objects.create_user("loginuser", password="Right-pass-123")
        with (
            mock.patch.object(botcheck, "enabled", return_value=True),
            mock.patch.object(botcheck, "passed", return_value=False),
            self.settings(TURNSTILE_SITE_KEY="site-key"),
        ):
            for _ in range(3):
                self.client.post("/login/", {"username": "loginuser", "password": "wrong"})
            page = self.client.post("/login/", {"username": "loginuser", "password": "Right-pass-123"})
            self.assertContains(page, "complete the check")
            self.assertContains(page, "cf-turnstile")
            self.assertNotIn("_auth_user_id", self.client.session)

    def test_unconfirmed_accounts_deleted_after_week(self):
        old = make_user("squatter", email="victim@example.com")
        AccountVerification.objects.create(user=old, created_at=timezone.now() - timedelta(days=8))
        fresh = make_user("newbie")
        AccountVerification.objects.create(user=fresh)
        self.assertEqual(delete_unconfirmed(), 1)
        self.assertFalse(User.objects.filter(username="squatter").exists())
        self.assertTrue(User.objects.filter(username="newbie").exists())

    def test_extra_headers(self):
        response = self.client.get("/landing/")
        self.assertEqual(response.headers["Referrer-Policy"], "strict-origin-when-cross-origin")
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("form-action 'self'", response.headers["Content-Security-Policy"])


class LaunchCheckTests(TestCase):
    def test_blank_legal_details_are_reported(self):
        names = {blank for _name, blank in blanks()}
        self.assertIn("DATA PROVIDER", names)
        self.assertEqual(legal_placeholders(None)[0].id, "leadbase.W001")


class FixedWindowLimitTests(TestCase):
    def test_retry_while_blocked_keeps_clock(self):
        cache.clear()
        with mock.patch("django.core.cache.cache.set", wraps=cache.set) as setter:
            for _ in range(10):
                over_limit("fw-test", 3)
        self.assertLessEqual(setter.call_count, 1)  # the window's expiry is set once (add), not on every try
        self.assertTrue(over_limit("fw-test", 3))


class PrivacyRequestTests(TestCase):
    """Public Privacy requests page (property owners included) and the updated Terms / Privacy Policy."""

    def test_request_without_account(self):
        page = self.client.get(reverse("privacyrequest"))
        self.assertContains(page, "Privacy requests")
        missing = self.client.post(
            reverse("privacyrequest"),
            {"name": "Pat Owner", "email": "pat@example.com", "who": "owner", "ask": "delete"},
        )
        self.assertContains(missing, "The property address")
        sent = self.client.post(
            reverse("privacyrequest"),
            {
                "name": "Pat Owner",
                "email": "pat@example.com",
                "who": "owner",
                "ask": "delete",
                "address": "12 Elm St, Columbus OH",
                "state": "OH",
            },
        )
        self.assertRedirects(sent, reverse("privacyrequest") + "?sent=1")
        message = ContactMessage.objects.get(topic="privacy")
        self.assertIn("Delete my information", message.message)
        self.assertIn("12 Elm St", message.message)

    def test_honeypot_and_contact_page_topic(self):
        self.client.post(
            reverse("privacyrequest"), {"name": "Bot", "email": "b@example.com", "address": "x", "website": "spam"}
        )
        self.assertFalse(ContactMessage.objects.exists())
        self.assertNotContains(self.client.get(reverse("contact")), 'value="privacy"')

    def test_policies_mention_the_new_parts(self):
        privacy = self.client.get(reverse("privacy"))
        for text in ("Global Privacy Control", "Data broker status", "State privacy rights", reverse("privacyrequest")):
            self.assertContains(privacy, text)
        terms = self.client.get(reverse("terms"))
        for text in (
            "One account per person",
            "How the Dialer works",
            "competing product",
            "while driving",
            "26. General",
        ):
            self.assertContains(terms, text)
