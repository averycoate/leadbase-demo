import json
import re

from django.test import TestCase

from app.models import (
    SiteSettings,
)
from app.storage import strip_comments

from .helpers import APP_DIR, make_user


class InstallableAppTests(TestCase):
    def test_manifest_service_worker_and_install_page(self):
        manifest = self.client.get("/manifest.webmanifest")
        self.assertEqual(manifest["Content-Type"], "application/manifest+json")
        data = json.loads(manifest.content)
        self.assertEqual((data["name"], data["display"]), ("LeadBase RE", "standalone"))
        self.assertEqual({icon["sizes"] for icon in data["icons"]}, {"192x192", "512x512"})
        worker = self.client.get("/sw.js")
        self.assertEqual(worker["Service-Worker-Allowed"], "/")
        self.assertContains(worker, "/offline/")
        self.assertContains(self.client.get("/offline/"), "You're offline")
        page = self.client.get("/app/")
        self.assertContains(page, "Add to Home Screen")
        self.assertContains(self.client.get("/"), 'rel="manifest"')  # every page links the app


class ContactPageTests(TestCase):
    def test_contact_form_needs_a_message(self):
        page = self.client.post("/contact/", {"name": "Pat", "email": "pat@example.com", "message": ""})
        self.assertContains(page, "What would you like to tell us")


class LandingCopyTests(TestCase):
    def test_landing_answers_the_usual_doubts(self):
        page = self.client.get("/")
        for text in (
            "What's in it",
            "Do I need experience?",
            "In the full version",
            "Available in the full version, on request.",
        ):
            self.assertContains(page, text)


class LandingPageTests(TestCase):
    def test_faq_with_broad_first_answers(self):
        page = self.client.get("/").content.decode()
        self.assertIn('id="faq"', page)
        self.assertIn("What is LeadBase RE?", page)
        self.assertIn("flippers, landlords and agents use the same tools", page)
        self.assertIn("wholesaling is a common place to start", page)
        self.assertLess(page.index('id="features"'), page.index('id="faq"'))

    def test_social_icons_everywhere_with_coming_soon(self):
        page = self.client.get("/").content.decode()
        self.assertIn("soc-footer", page)
        self.assertEqual(page.count("data-soc-soon"), 6)
        settings = SiteSettings.get()
        settings.social_youtube = "https://www.youtube.com/@leadbase"
        settings.save()
        page = self.client.get("/").content.decode()
        self.assertNotIn('href="https://www.youtube.com/@leadbase"', page)
        self.assertEqual(page.count("data-soc-soon"), 6)
        self.assertContains(self.client.get("/contact/"), "soc-contact")


class ShareImageTests(TestCase):
    def test_images_are_drawn(self):
        for key in ("home", "about"):
            response = self.client.get(f"/share/{key}.jpg")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], "image/jpeg")
            self.assertTrue(response.content.startswith(b"\xff\xd8"))
        self.assertEqual(self.client.get("/share/nope.jpg").status_code, 404)


class TemplateCommentTests(TestCase):
    """Pages don't send HTML comments to browsers, and collectstatic leaves comments out of CSS/JS."""

    def test_no_html_comments_in_templates(self):
        found = [
            str(item.name)
            for item in (APP_DIR / "templates").rglob("*.html")
            if re.search(r"<!--(?!\[)", item.read_text(encoding="utf-8"))
        ]
        self.assertEqual(found, [])

    def test_strip_comments_keeps_code_working(self):
        css = "/* nav */\n.a { color: red; } /* why */\n"
        self.assertEqual(strip_comments(css, False).strip(), ".a { color: red; }")
        js = (
            '// top note\nconst url = "https://example.com/a";   // the link\n/* block\n note */\n'
            'const s = "a  // not a comment";\nlet x = 1;  // trailing\n'
        )
        out = strip_comments(js, True)
        self.assertNotIn("note", out)
        self.assertIn('"https://example.com/a";', out)
        self.assertIn('"a  // not a comment"', out)
        self.assertIn("let x = 1;", out)
        self.assertNotIn("trailing", out)


class OfflinePageTests(TestCase):
    def test_offline_page_never_cached(self):
        response = self.client.get("/offline/")
        self.assertIn("no-cache", response.get("Cache-Control", ""))
        self.assertContains(self.client.get("/sw.js"), 'cache: "reload"')


class FullVersionPageTests(TestCase):
    def test_menu_items_for_removed_parts_say_full_version(self):
        self.client.force_login(make_user("menus"))
        for slug in (
            "crm",
            "dialer",
            "marketing",
            "contracts",
            "my-properties",
            "my-lists",
            "reports",
            "tasks",
            "team",
        ):
            self.assertContains(self.client.get(f"/full/{slug}/"), "Available in the full version, on request.")
        self.assertEqual(self.client.get("/full/nope/").status_code, 404)
        page = self.client.get("/listbuilder/")
        self.assertContains(page, 'href="/full/crm/"')
        self.assertContains(page, 'href="/deals/new/"')
