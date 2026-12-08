import csv
import json
import os
import tempfile
from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from app.models import (
    Property,
    PropertyChange,
    SavedSearch,
    SearchSighting,
)
from app.popularity import run_daily, update
from app.property_filters import active_filter_params

from .helpers import LoggedInTestCase, make_property, make_user


class FavoritePropertyTests(TestCase):
    def setUp(self):
        self.user = make_user("owner")
        self.other = make_user("other")
        self.prop = make_property()
        self.client.force_login(self.user)
        self.url = f"/properties/{self.prop.id}/favorite/"

    def post(self, url=None, **data):
        return self.client.post(url or self.url, data, HTTP_ACCEPT="application/json")

    def test_missing_property_is_404(self):
        self.assertEqual(self.post("/properties/99999/favorite/").status_code, 404)


class ImportDataUpdatedTests(TestCase):
    def write_csv(self, rows):
        handle = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, newline="")
        writer = csv.DictWriter(handle, fieldnames=["external_id", "address", "city", "state", "zip_code", "price"])
        writer.writeheader()
        writer.writerows(rows)
        handle.close()
        self.addCleanup(os.unlink, handle.name)
        return handle.name

    def run_import(self, rows):
        call_command("import_properties", self.write_csv(rows), stdout=open(os.devnull, "w"))

    def test_only_real_changes_move_last_data_update(self):
        row = {
            "external_id": "X1",
            "address": "1 Import St",
            "city": "Columbus",
            "state": "OH",
            "zip_code": "43004",
            "price": "250000",
        }
        self.run_import([row])
        prop = Property.objects.get(external_id="X1")
        old = timezone.now() - timedelta(days=30)
        Property.objects.filter(pk=prop.pk).update(data_updated_at=old)

        self.run_import([row])
        prop.refresh_from_db()
        self.assertEqual(prop.data_updated_at, old)

        self.run_import([dict(row, price="250000.00")])
        prop.refresh_from_db()
        self.assertEqual(prop.data_updated_at, old)

        self.run_import([dict(row, price="239000")])
        prop.refresh_from_db()
        self.assertGreater(prop.data_updated_at, timezone.now() - timedelta(minutes=1))


class ImportChangeLogTests(TestCase):
    FIELDS = ["external_id", "address", "city", "state", "zip_code", "price", "status", "pre_foreclosure", "bedrooms"]

    def setUp(self):
        self.row = {
            "external_id": "C1",
            "address": "9 Change Ct",
            "city": "Columbus",
            "state": "OH",
            "zip_code": "43004",
            "price": "310000",
            "status": "active",
            "pre_foreclosure": "False",
            "bedrooms": "3",
        }

    def run_import(self, rows, extra_fields=()):
        handle = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, newline="")
        writer = csv.DictWriter(handle, fieldnames=self.FIELDS + list(extra_fields))
        writer.writeheader()
        writer.writerows(rows)
        handle.close()
        self.addCleanup(os.unlink, handle.name)
        out = StringIO()
        call_command("import_properties", handle.name, stdout=out)
        return out.getvalue()

    def test_import_and_reimport_log_nothing(self):
        self.run_import([self.row])
        output = self.run_import([self.row])
        self.assertEqual(PropertyChange.objects.count(), 0)
        self.assertIn("none of the tracked fields changed", output)

    def test_tracked_changes_logged(self):
        self.run_import([self.row])
        output = self.run_import([dict(self.row, price="289000", status="pending", pre_foreclosure="True")])
        changes = {property_change.field_name: property_change for property_change in PropertyChange.objects.all()}
        self.assertEqual(set(changes), {"price", "status", "pre_foreclosure"})
        self.assertEqual(changes["price"].summary(), "Price: $310,000 → $289,000")
        self.assertEqual(changes["status"].summary(), "Status: Active → Pending")
        self.assertEqual(changes["pre_foreclosure"].summary(), "Pre foreclosure: No → Yes")
        self.assertIn("Changes logged: 1 property changed", output)
        self.assertIn("price", output)

    def test_untracked_change_not_logged(self):
        self.run_import([self.row])
        prop = Property.objects.get(external_id="C1")
        old = timezone.now() - timedelta(days=3)
        Property.objects.filter(pk=prop.pk).update(data_updated_at=old)
        self.run_import([dict(self.row, bedrooms="4")])
        prop.refresh_from_db()
        self.assertGreater(prop.data_updated_at, old)
        self.assertEqual(PropertyChange.objects.count(), 0)


class BuildAListSharedFiltersTests(LoggedInTestCase):
    def setUp(self):
        super().setUp()
        make_property("Rent A", estimated_rent=Decimal("900"))
        make_property("Rent B", estimated_rent=Decimal("1800"))
        make_property("Rent C")

    def test_sort_by_extra_field(self):
        got = [
            prop.address
            for prop in self.client.get(
                "/listbuilder/", {"q": "Rent", "sort_by": "estimated_rent", "sort_direction": "ascending"}
            ).context["properties"]
        ]
        self.assertEqual(got, ["Rent A", "Rent B", "Rent C"])
        page = self.client.get("/listbuilder/", {"q": "Rent", "sort_by": "estimated_rent"})
        self.assertContains(page, '<option value="estimated_rent" selected>')

    def test_page_still_has_all_filters(self):
        page = self.client.get("/listbuilder/")
        for name in (
            'name="q"',
            'name="beds"',
            'name="sort_by" id="sort_by"',
            'name="custom_field"',
        ):
            self.assertContains(page, name)
        self.assertContains(page, "filters.css")
        self.assertContains(page, "filters.js")


class PropertyFilterEdgeCaseTests(LoggedInTestCase):
    def setUp(self):
        super().setUp()
        self.old = make_property("Old Rd", garage_spaces=1)
        self.new = make_property("New Rd", garage_spaces=3)
        Property.objects.filter(pk=self.old.pk).update(created_at=timezone.now() - timedelta(days=60))

    def found(self, **params):
        response = self.client.get("/listbuilder/", params)
        return sorted(prop.address for prop in response.context["properties"]), response.context["warnings"]

    def test_date_added_from_and_to(self):
        cutoff = (timezone.now() - timedelta(days=30)).date().isoformat()
        self.assertEqual(self.found(date_added_min=cutoff), (["New Rd"], []))
        self.assertEqual(self.found(date_added_max=cutoff), (["Old Rd"], []))
        self.assertEqual(
            self.found(date_added_min="nope", q="Rd")[1], ["Invalid date for date added from."]
        )  # and no "Q is not supported"

    def test_count_filters_mean_at_least(self):
        self.assertEqual(self.found(garage_spaces="2"), (["New Rd"], []))
        self.assertEqual(self.found(garage_spaces="1"), (["New Rd", "Old Rd"], []))


class PropertyDisplayTests(LoggedInTestCase):
    def test_favicon(self):
        self.assertTrue(
            self.client.get("/favicon.ico")["Location"].startswith("/static/app/logo.png")
        )  # + ?v=version, app/storage.py


class BuildAListWarningsTests(LoggedInTestCase):
    def setUp(self):
        super().setUp()
        make_property("Warn Rd")

    def test_address_search_has_no_bogus_warning(self):
        self.assertEqual(self.client.get("/listbuilder/", {"q": "Warn"}).context["warnings"], [])

    def test_invalid_input_is_shown_to_the_user(self):
        page = self.client.get("/listbuilder/", {"q": "Warn", "price_range_min": "abc"})
        self.assertContains(page, "Invalid range value for price range min. It was not applied.")


class BuildAListSearchAndExportTests(LoggedInTestCase):
    username = "lister"

    def setUp(self):
        super().setUp()
        for n in range(1, 61):
            make_property(f"{n} Batch Rd", owner_name="=cmd1" if n == 1 else "Owner")

    def test_save_search_rename_and_delete(self):
        response = self.client.post(
            "/listbuilder/save-search/",
            json.dumps({"name": "Batch", "filters": {"address": "Batch", "page": "2"}}),
            content_type="application/json",
        )
        data = response.json()
        self.assertTrue(data["ok"])
        search = SavedSearch.objects.get(id=data["id"])
        self.assertEqual(search.filters, {"address": "Batch"})
        self.assertContains(self.client.get("/listbuilder/?address=Batch"), "Batch")
        self.assertTrue(
            self.client.post(f"/listbuilder/saved-search/{search.id}/rename/", {"name": "Batch roads"}).json()["ok"]
        )
        self.assertEqual(SavedSearch.objects.get(id=search.id).name, "Batch roads")
        self.client.post(f"/listbuilder/saved-search/{search.id}/delete/")
        self.assertFalse(SavedSearch.objects.exists())

    def test_export_all_results_or_one_page(self):
        response = self.client.get("/listbuilder/export.csv?address=Batch&page_size=10&scope=all")
        rows = list(csv.reader(response.content.decode("utf-8-sig").splitlines()))
        self.assertEqual(len(rows), 61)  # header + all 60, not just a page
        self.assertIn("Owner Name", rows[0])
        self.assertIn("'=cmd1", [cell for row in rows for cell in row])
        response = self.client.get("/listbuilder/export.csv?address=Batch&page_size=10&page=2&scope=page")
        self.assertEqual(len(list(csv.reader(response.content.decode("utf-8-sig").splitlines()))), 11)


class GoogleMapsSettingTests(TestCase):
    def test_google_key_or_free_map(self):
        self.client.force_login(make_user("mapper"))
        self.assertContains(self.client.get("/listbuilder/"), 'data-google-key=""')
        with override_settings(GOOGLE_MAPS_API_KEY="AIza-test", GOOGLE_MAPS_MAP_ID="map123"):
            page = self.client.get("/listbuilder/")
        self.assertContains(page, 'data-google-key="AIza-test"')
        self.assertContains(page, 'data-google-map-id="map123"')
        self.assertEqual(self.client.get("/listbuilder/")["Referrer-Policy"], "strict-origin-when-cross-origin")

    def test_searches_update_without_reloading_map(self):
        self.client.force_login(make_user("mapper3"))
        page = self.client.get("/listbuilder/")
        self.assertContains(page, "listbuilder_live.js")
        self.assertContains(page, 'class="results-panel"')  # the part a live search swaps in

    def test_carto_key_reaches_the_free_map(self):
        self.client.force_login(make_user("mapper2"))
        self.assertContains(self.client.get("/listbuilder/"), 'data-carto-key=""')
        with override_settings(CARTO_API_KEY="carto-test-key"):
            self.assertContains(self.client.get("/listbuilder/"), 'data-carto-key="carto-test-key"')


class DistressFilterTests(LoggedInTestCase):
    username = "filters"

    def setUp(self):
        super().setUp()
        self.a = make_property("1 Probate Pl", probate=True, latitude=39.96, longitude=-83.0)
        self.a.zip_code = "43215"
        self.a.save()
        self.b = make_property("2 Divorce Dr", divorce=True, latitude=39.97, longitude=-83.01)
        self.b.zip_code = "43204"
        self.b.save()
        self.c = make_property("3 Far Away Rd", latitude=41.5, longitude=-81.69)
        self.c.zip_code = "44101"
        self.c.save()

    def found(self, query):
        page = self.client.get("/listbuilder/?hide_have=0&" + query).content.decode()
        return {name for name in ("1 Probate Pl", "2 Divorce Dr", "3 Far Away Rd") if name in page}

    def test_distress_any_vs_all(self):
        self.assertEqual(self.found("probate=yes&divorce=yes"), set())
        self.assertEqual(self.found("probate=yes&divorce=yes&distress_match=any"), {"1 Probate Pl", "2 Divorce Dr"})

    def test_several_zips_and_distance(self):
        self.assertEqual(self.found("zip_codes=43215%2C+44101"), {"1 Probate Pl", "3 Far Away Rd"})
        self.assertEqual(self.found("near=43215&miles=5"), {"1 Probate Pl", "2 Divorce Dr"})
        self.assertEqual(self.found("near=Cleveland&miles=10"), {"3 Far Away Rd"})
        self.assertContains(self.client.get("/listbuilder/?near=Nowhereville&miles=5"), "Couldn")


class SearchPopularityTests(TestCase):
    def setUp(self):
        self.props = [make_property(f"{n} Radar Rd") for n in range(10)]
        Property.objects.filter(id__in=[prop.id for prop in self.props]).update(county="Franklin")
        self.people = [make_user(f"searcher{n}") for n in range(6)]

    def see(self, person, props, day=None):
        for prop in props:
            SearchSighting.objects.get_or_create(property=prop, searcher=person.pk, day=day or timezone.localdate())

    def category(self, prop):
        prop.refresh_from_db()
        return prop.popularity

    def test_shares_of_searchers_make_the_categories(self):
        hot, some, quiet = self.props[0], self.props[1], self.props[2]
        for person in self.people:  # 6 people searched Franklin county
            self.see(person, [self.props[9]])
        self.see(self.people[0], [hot, some])
        self.see(self.people[1], [hot])
        self.see(self.people[2], [hot])  # hot: 3 of 6 = 50% -> Popular; some: 1 of 6 = 17% -> Seen occasionally
        update()
        self.assertEqual((self.category(hot), self.category(some), self.category(quiet)), ("popular", "occasional", ""))
        page = make_user("radarviewer")
        self.client.force_login(page)
        response = self.client.get("/listbuilder/?hide_have=0&county=Franklin&search_popularity=under")
        self.assertContains(response, "2 Radar Rd")
        self.assertNotContains(response, "0 Radar Rd")
        self.assertContains(response, "radar-badge")
        response = self.client.get("/listbuilder/?hide_have=0&county=Franklin&search_popularity=more_lately")
        self.assertContains(response, "1 Radar Rd")  # was under the radar until today

    def test_runs_once_a_day(self):
        self.assertTrue(run_daily())
        self.assertFalse(run_daily())


class OwnerDemographicFilterTests(TestCase):
    def setUp(self):
        self.client.force_login(make_user("viewer"))

    def test_owner_demographic_params_are_ignored(self):
        params = {
            "owner_age_min": "65",
            "marital_status": "widowed",
            "household_income_max": "1",
            "estimated_net_worth_min": "1",
            "zip_code": "43215",
        }
        self.assertEqual(active_filter_params(params), {"zip_code": "43215"})

    def test_not_shown_on_the_property_page(self):
        prop = make_property(owner_age=70, marital_status="widowed")
        response = self.client.get(f"/property/{prop.id}/")
        self.assertNotContains(response, "Owner Age")
        self.assertNotContains(response, "Marital Status")
