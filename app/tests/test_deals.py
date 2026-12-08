import re
import tempfile
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase, override_settings
from django.utils import timezone

from app.comps import find
from app.deal_calculations import analyze, monthly_payment, parse_number
from app.geo import fill_missing
from app.models import (
    DealAnalysis,
    Property,
)

from .helpers import APP_DIR, LoggedInTestCase, make_property, make_user, metric


class DealCalculationTests(TestCase):
    """The formulas, with numbers worked out by hand."""

    FLIP = {
        "purchase_price": "115000",
        "arv": "$210,000",
        "repair_costs": "45000",
        "closing_costs": "3000",
        "holding_costs": "4000",
        "financing_costs": "2500",
        "selling_costs": "16800",
    }

    def test_flip(self):
        r = analyze("flip", dict(self.FLIP, target_profit="30000", target_roi="20"))
        self.assertEqual(metric(r, "cash_invested")["value"], Decimal("169500.00"))
        self.assertEqual(metric(r, "total_costs")["value"], Decimal("186300.00"))
        self.assertEqual(metric(r, "profit")["value"], Decimal("23700.00"))
        self.assertEqual(metric(r, "roi")["value"], Decimal("13.98"))  # 23,700 / 169,500
        self.assertEqual(metric(r, "margin")["value"], Decimal("11.29"))  # 23,700 / 210,000
        self.assertEqual(metric(r, "max_price_profit")["value"], Decimal("108700.00"))
        self.assertEqual(metric(r, "max_price_roi")["value"], Decimal("106500.00"))
        # At the max price for a 20% ROI the ROI is exactly 20%.
        check = analyze("flip", dict(self.FLIP, purchase_price="106500"))
        self.assertEqual(metric(check, "roi")["value"], Decimal("20.00"))
        self.assertIn("Other expenses not entered: counted as $0.", r["assumptions"])
        self.assertIn("$210,000 − $186,300 = $23,700", metric(r, "profit")["work"])

    def test_flip_loss_and_missing(self):
        r = analyze("flip", {"purchase_price": "200000", "arv": "150000"})
        self.assertEqual(metric(r, "profit")["value"], Decimal("-50000.00"))
        self.assertEqual(metric(r, "profit")["note"], "A loss.")
        r = analyze("flip", {"purchase_price": "100000"})
        self.assertIsNone(metric(r, "profit")["value"])
        self.assertEqual(metric(r, "profit")["missing"], ["After-repair value (ARV)"])
        r = analyze("flip", {"arv": "100000", "purchase_price": "0"})
        self.assertIsNone(metric(r, "roi")["value"])  # nothing invested: no division by zero

    def test_wholesale(self):
        r = analyze(
            "wholesale",
            {
                "arv": "210000",
                "repair_costs": "45000",
                "buyer_percent": "70",
                "contract_price": "90000",
                "assignment_fee": "10000",
                "wholesale_costs": "1500",
            },
        )
        self.assertEqual(metric(r, "buyer_max")["value"], Decimal("102000.00"))  # 210,000 × 70% − 45,000
        self.assertEqual(metric(r, "max_fee")["value"], Decimal("12000.00"))
        self.assertEqual(metric(r, "buyer_price")["value"], Decimal("100000.00"))
        self.assertEqual(metric(r, "profit")["value"], Decimal("8500.00"))
        self.assertEqual(metric(r, "max_contract")["value"], Decimal("92000.00"))
        r = analyze(
            "wholesale",
            {
                "arv": "200000",
                "repair_costs": "40000",
                "buyer_rule": "profit",
                "buyer_target_profit": "30000",
                "buyer_costs": "20000",
                "contract_price": "100000",
            },
        )
        self.assertEqual(metric(r, "buyer_max")["value"], Decimal("110000.00"))
        self.assertEqual(metric(r, "profit")["value"], Decimal("10000.00"))  # no fee entered: uses the full spread
        self.assertIn("No assignment fee entered: using the most you can assign for.", r["assumptions"])
        r = analyze(
            "wholesale", {"arv": "200000", "buyer_percent": "70", "contract_price": "120000", "assignment_fee": "25000"}
        )  # spread is only $20,000
        self.assertIn("more than the end buyer's maximum allows", metric(r, "assignment_fee")["note"])

    def test_rental(self):
        r = analyze(
            "rental",
            {
                "purchase_price": "150000",
                "repair_costs": "5000",
                "closing_costs": "4000",
                "monthly_rent": "1500",
                "vacancy_percent": "5",
                "property_tax_annual": "2400",
                "insurance_annual": "1200",
                "management_percent": "8",
                "maintenance_percent": "5",
                "capex_percent": "5",
                "down_payment_percent": "20",
                "interest_rate": "7",
                "loan_term_years": "30",
            },
        )
        self.assertEqual(metric(r, "vacancy")["value"], Decimal("75.00"))
        self.assertEqual(metric(r, "expenses")["value"], Decimal("556.50"))  # 200 + 100 + 18% of 1,425
        self.assertEqual(metric(r, "noi_annual")["value"], Decimal("10422.00"))
        self.assertEqual(metric(r, "mortgage")["value"], Decimal("798.36"))  # $120,000, 7%, 30 years
        self.assertEqual(metric(r, "cash_flow")["value"], Decimal("70.14"))
        self.assertEqual(metric(r, "cap_rate")["value"], Decimal("6.95"))
        self.assertEqual(metric(r, "coc")["value"], Decimal("2.16"))  # 841.68 / 39,000

    def test_rental_all_cash_and_missing_financing(self):
        r = analyze("rental", {"purchase_price": "100000", "monthly_rent": "1000"})
        self.assertEqual(metric(r, "cash_flow")["value"], Decimal("1000.00"))
        self.assertEqual(metric(r, "coc")["value"], Decimal("12.00"))
        self.assertIn("No financing entered: treated as an all-cash purchase (no mortgage).", r["assumptions"])
        r = analyze("rental", {"purchase_price": "100000", "monthly_rent": "1000", "interest_rate": "7"})
        self.assertIsNone(metric(r, "cash_flow")["value"])
        self.assertEqual(metric(r, "cash_flow")["missing"], ["Down payment", "Loan term"])
        self.assertIsNone(analyze("rental", {"purchase_price": "100000"})["metrics"][0]["value"])

    def test_mortgage_formula(self):
        self.assertEqual(monthly_payment(Decimal("120000"), Decimal("0"), Decimal("10")), Decimal("1000"))
        self.assertEqual(round(monthly_payment(Decimal("200000"), Decimal("6"), Decimal("30")), 2), Decimal("1199.10"))

    def test_validation(self):
        r = analyze("flip", {"purchase_price": "-5", "arv": "abc", "target_roi": "5000"})
        self.assertEqual(set(r["errors"]), {"purchase_price", "arv", "target_roi"})
        self.assertIsNone(metric(r, "profit")["value"])
        r = analyze("rental", {"vacancy_percent": "120", "loan_term_years": "0", "interest_rate": "nan"})
        self.assertEqual(set(r["errors"]), {"vacancy_percent", "loan_term_years", "interest_rate"})
        self.assertEqual(parse_number(" $1,250.50 "), Decimal("1250.50"))
        self.assertIsNone(parse_number(""))
        self.assertEqual(analyze("bogus", {})["type"], "flip")


class DealAnalyzerPageTests(LoggedInTestCase):
    username = "investor"

    def setUp(self):
        super().setUp()
        self.prop = make_property(
            "Deal St",
            price=Decimal("120000"),
            arv=Decimal("200000"),
            estimated_repairs=Decimal("30000"),
            estimated_rent=Decimal("1400"),
        )

    def save(self, **data):
        payload = {
            "analysis_type": "flip",
            "action": "save",
            "name": "First",
            "purchase_price": "100000",
            "arv": "180000",
        }
        payload.update(data)
        return self.client.post("/deals/new/", payload)

    def test_login_required(self):
        self.client.logout()
        for url in ("/deals/", "/deals/new/", "/deals/compare/"):
            self.assertEqual(self.client.get(url).status_code, 302)
        self.assertEqual(self.client.post("/deals/calculate/", {}).status_code, 302)

    def test_save_edit_duplicate_delete(self):
        response = self.save(sources='{"arv": "you", "bogus": "x"}')
        analysis = DealAnalysis.objects.get()
        self.assertRedirects(response, f"/deals/{analysis.id}/?saved=1")
        self.assertEqual(analysis.inputs["arv"], "180000")
        self.assertEqual(analysis.sources, {"arv": "you"})
        page = self.client.get(f"/deals/{analysis.id}/")
        self.assertEqual(metric(page.context["result"], "profit")["value"], Decimal("80000.00"))
        self.client.post(
            f"/deals/{analysis.id}/",
            {"analysis_type": "flip", "action": "save", "name": "Renamed", "purchase_price": "90000", "arv": "180000"},
        )
        analysis.refresh_from_db()
        self.assertEqual((analysis.name, analysis.inputs["purchase_price"]), ("Renamed", "90000"))
        self.client.post(f"/deals/{analysis.id}/duplicate/")
        self.assertEqual(DealAnalysis.objects.filter(name="Renamed (copy)").count(), 1)
        self.client.post(
            f"/deals/{analysis.id}/",
            {
                "analysis_type": "rental",
                "action": "save_new",
                "name": "As rental",
                "purchase_price": "90000",
                "monthly_rent": "1200",
            },
        )
        self.assertEqual(DealAnalysis.objects.count(), 3)
        self.client.post(f"/deals/{analysis.id}/delete/")
        self.assertFalse(DealAnalysis.objects.filter(id=analysis.id).exists())

    def test_cannot_save_with_errors(self):
        response = self.save(purchase_price="-1")
        self.assertContains(response, "Fix the highlighted fields")
        self.assertFalse(DealAnalysis.objects.exists())

    def test_live_calculation(self):
        data = self.client.post(
            "/deals/calculate/",
            {
                "analysis_type": "wholesale",
                "arv": "200000",
                "repair_costs": "40000",
                "buyer_rule": "percent",
                "buyer_percent": "70",
                "contract_price": "90000",
            },
        ).json()
        self.assertTrue(data["ok"])
        self.assertIn("$100,000", data["results_html"])  # buyer max offer 200,000 × 70% − 40,000
        data = self.client.post("/deals/calculate/", {"analysis_type": "flip", "arv": "x"}).json()
        self.assertEqual(data["errors"], {"arv": "Enter a number."})

    def test_only_owner_can_see_or_change(self):
        self.save()
        analysis = DealAnalysis.objects.get()
        self.client.force_login(make_user("snoop"))
        self.assertEqual(self.client.get(f"/deals/{analysis.id}/").status_code, 404)
        self.assertEqual(
            self.client.post(f"/deals/{analysis.id}/", {"action": "save", "name": "Hacked"}).status_code, 404
        )
        self.assertEqual(self.client.post(f"/deals/{analysis.id}/duplicate/").status_code, 404)
        self.assertEqual(self.client.post(f"/deals/{analysis.id}/delete/").status_code, 404)
        self.assertEqual(self.client.get("/deals/").context["analyses"], [])
        self.assertTrue(self.client.get("/deals/compare/", {"ids": [analysis.id]}).context["too_few"])
        analysis.refresh_from_db()
        self.assertEqual(analysis.name, "First")

    def test_compare(self):
        self.save(name="Flip A")
        self.save(name="Rental B", analysis_type="rental", monthly_rent="1500")
        ids = list(DealAnalysis.objects.order_by("id").values_list("id", flat=True))
        response = self.client.get("/deals/compare/", {"ids": ids})
        self.assertFalse(response.context["too_few"])
        page = response
        self.assertContains(page, "Flip A")
        self.assertContains(page, "Rental B")
        self.assertContains(page, "Estimated profit")
        self.assertContains(page, "Cap rate")
        self.assertContains(page, "$180,000")


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class DealToolsTests(LoggedInTestCase):
    username = "p4"
    user_fields = {"first_name": "Pat", "last_name": "Four", "email": "p4@example.com"}

    def setUp(self):
        super().setUp()
        self.prop = make_property("5 Sheet St", owner_name="Olive Owner", phone="614-555-0144", bedrooms=3)
        self.deal = DealAnalysis.objects.create(
            user=self.user,
            name="Sheet deal",
            analysis_type="flip",
            property=self.prop,
            inputs={"purchase_price": "100000", "arv": "200000", "repair_costs": "30000"},
        )

    def test_what_if_table(self):
        page = self.client.get(f"/deals/{self.deal.id}/")
        self.assertContains(page, "What if?")
        self.assertContains(page, "$64,000")  # ARV as entered, repairs +20%


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class ThemeTests(LoggedInTestCase):
    username = "p4"
    user_fields = {"first_name": "Pat", "last_name": "Four", "email": "p4@example.com"}

    def setUp(self):
        super().setUp()
        self.prop = make_property("5 Sheet St", owner_name="Olive Owner", phone="614-555-0144", bedrooms=3)
        self.deal = DealAnalysis.objects.create(
            user=self.user,
            name="Sheet deal",
            analysis_type="flip",
            property=self.prop,
            inputs={"purchase_price": "100000", "arv": "200000", "repair_costs": "30000"},
        )

    def test_every_theme_color_has_dark_light_value(self):
        app_dir = APP_DIR
        theme = (app_dir / "static/app/theme.css").read_text()
        dark, light = theme.split('html[data-theme="light"] {')
        files = (
            list((app_dir / "static/app").glob("*.css"))
            + list((app_dir / "static/app").glob("*.js"))
            + list((app_dir / "templates").rglob("*.html"))
        )
        theme_colors = set(re.findall(r"(--[a-z][a-z0-9-]*):", dark))
        used = set()
        for path in files:
            used |= set(re.findall(r"var\((--[a-z][a-z0-9-]*)\)", path.read_text())) & theme_colors
        self.assertTrue(used)
        for token in used:
            self.assertIn(token + ":", light, token)


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class MapCompsAndDrivingTests(LoggedInTestCase):
    username = "fin"

    def setUp(self):
        super().setUp()
        self.near = make_property(
            "1 Map St",
            square_feet=1500,
            bedrooms=3,
            property_type="single_family",
            last_sale_price=150000,
            last_sale_date=timezone.localdate() - timedelta(days=60),
        )
        for n, price in enumerate((165000, 180000, 195000)):
            make_property(
                f"{n + 2} Comp Rd",
                square_feet=1500,
                bedrooms=3,
                property_type="single_family",
                last_sale_price=price,
                last_sale_date=timezone.localdate() - timedelta(days=90 + n),
            )
        self.far = Property.objects.create(address="9 Far Ln", city="Cleveland", state="OH", zip_code="44101")
        fill_missing(Property.objects.all())
        self.near.refresh_from_db()

    def test_map_pins_and_area_search(self):
        self.assertIsNotNone(self.near.latitude)
        pins = self.client.get("/listbuilder/map.json", {"city": "Columbus"}).json()["pins"]
        self.assertEqual(len(pins), 4)
        lat, lng = self.near.latitude, self.near.longitude
        bounds = f"{lat - 0.001},{lng - 0.001},{lat + 0.001},{lng + 0.001}"
        page = self.client.get("/listbuilder/", {"map_bounds": bounds})
        self.assertContains(page, "1 Map St")
        self.assertNotContains(page, "9 Far Ln")

    def test_comps_and_suggested_arv(self):
        result = find(self.near)
        self.assertEqual(len(result["comps"]), 3)
        self.assertEqual(result["arv"], 180000)  # median $120/sq ft × 1,500
        deal = DealAnalysis.objects.create(user=self.user, name="C", property=self.near, inputs={})
        page = self.client.get(f"/deals/{deal.id}/")
        self.assertContains(page, "Suggested ARV")
        self.assertContains(page, "$180,000")


class DealTypeTests(TestCase):
    """Novation, Seller net sheet, As-is vs. list it, Commission and Monthly payment."""

    def test_novation_vs_wholesale(self):
        result = analyze(
            "novation",
            {
                "sale_price": "250000",
                "repair_costs": "10000",
                "commission_percent": "6",
                "seller_closing_costs": "4000",
                "holding_months": "3",
                "monthly_holding": "1000",
                "contract_price": "180000",
                "cash_buyer_price": "200000",
            },
        )
        m = {x["key"]: x["value"] for x in result["metrics"]}
        self.assertEqual(m["profit"], Decimal("38000.00"))  # 250000 − 10000 − 15000 − 4000 − 3000 − 180000
        self.assertEqual(m["wholesale_fee"], Decimal("20000.00"))
        self.assertEqual(m["difference"], Decimal("18000.00"))

    def test_listing_net(self):
        r = analyze(
            "listing",
            {
                "sale_price": "300000",
                "commission_percent": "5",
                "seller_closing_costs": "3000",
                "mortgage_payoff": "150000",
            },
        )
        self.assertEqual(metric(r, "net")["value"], Decimal("132000.00"))

    def test_commission_take_home(self):
        r = analyze(
            "commission",
            {"sale_price": "300000", "commission_percent": "3", "brokerage_split_percent": "30", "agent_fees": "300"},
        )
        self.assertEqual(metric(r, "take_home")["value"], Decimal("6000.00"))  # 9000 − 2700 − 300

    def test_monthly_payment(self):
        r = analyze(
            "payment",
            {"purchase_price": "200000", "down_payment_percent": "20", "interest_rate": "6", "loan_term_years": "30"},
        )
        self.assertEqual(metric(r, "principal")["value"], Decimal("959.28"))

    def test_as_is_versus_fix_up(self):
        r = analyze(
            "asis",
            {
                "cash_offer": "150000",
                "sale_price": "220000",
                "repair_costs": "30000",
                "commission_percent": "6",
                "holding_months": "2",
                "monthly_holding": "500",
            },
        )
        self.assertEqual(metric(r, "difference")["value"], Decimal("25800.00"))  # (220000−30000−13200−1000) − 150000

    def test_pages_render_for_every_type(self):
        self.client.force_login(make_user("agenttools"))
        for kind in ("novation", "listing", "asis", "commission", "payment"):
            page = self.client.get("/deals/new/", {"type": kind})
            self.assertEqual(page.status_code, 200, kind)
            response = self.client.post(
                "/deals/calculate/",
                {
                    "analysis_type": kind,
                    "sale_price": "200000",
                    "purchase_price": "200000",
                    "interest_rate": "6",
                    "loan_term_years": "30",
                    "contract_price": "150000",
                    "cash_offer": "150000",
                },
            )
            self.assertEqual(response.status_code, 200, kind)


class AgentPrintAndCommissionTests(LoggedInTestCase):
    username = "agentprint"

    def test_no_seller_sheet_for_a_flip(self):
        flip = DealAnalysis.objects.create(user=self.user, name="7", analysis_type="flip", address="7")
        self.assertEqual(self.client.get(f"/deals/{flip.id}/seller-sheet/").status_code, 404)
