"""The weekly tax rate check's two outcomes, source unavailable and rate
differs, the TAX_RATES_* settings, and tax_rate_source (decision 0173). The
state's map service is replaced by geo.fixtures.FakeServices (no network)."""

import datetime
import io
from decimal import Decimal

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings

from billing import tax_rates
from billing.models import TaxJurisdiction, TaxRate
from geo import http
from geo.fixtures import FakeServices, import_fixture_rates, load

TODAY = datetime.date(2026, 11, 6)
TODAYS_SERVICE = "https://tnmap.tn.gov/arcgis/rest/services/COMMUNITY/REVENUE_TAX_RATE_BOUNDARIES/MapServer"
RENAMED = {"SITUS": "SITUS_CODE", "COUNTY": "COUNTY_NAME", "CITY": "CITY_NAME", "TAXRATE": "LOCAL_RATE"}


class StateService(FakeServices):
    """FakeServices with the state's service changed: layer is the layer's
    description (a dict, or an exception to raise), features rewrites each
    query's features, rename renames the fields everywhere."""

    def __init__(self, layer=None, features=None, rename=None):
        super().__init__()
        self.layer, self.features, self.rename = layer, features, rename or {}

    def __call__(self, url, **kwargs):
        if not url.startswith("https://tnmap.tn.gov/") and not url.startswith("https://example.gov/"):
            return super().__call__(url, **kwargs)
        self.calls.append((url, kwargs))
        if not url.endswith("/query"):
            if isinstance(self.layer, Exception):
                raise self.layer
            answer = self.layer if self.layer is not None else load("tn_tax_layer.json")
            for field in answer.get("fields") or []:
                field["name"] = self.rename.get(field["name"], field["name"])
            return answer
        where = kwargs["params"]["where"]
        answer = load("tn_unincorporated.geojson" if "Unincorporated" in where else "tn_five_counties.geojson")
        for feature in answer["features"]:
            feature["properties"] = {self.rename.get(key, key): value for key, value in feature["properties"].items()}
        if self.features is not None:
            answer["features"] = self.features(answer["features"])
        return answer


def check(service):
    """Run the weekly check against service: (exit status, output)."""
    out = io.StringIO()
    with service.patch():
        try:
            call_command("import_tax_rates", "--check", stdout=out)
        except SystemExit as exit_:
            return exit_.code, out.getvalue()
    return 0, out.getvalue()


def without(name):
    """Every feature with the field name taken out."""
    def rewrite(features):
        for feature in features:
            feature["properties"].pop(name)
        return features
    return rewrite


class SourceUnavailableTests(TestCase):
    """The state's service is missing, unreachable or shaped differently: the
    check says why, compares nothing and exits 3."""

    def setUp(self):
        import_fixture_rates(today=TODAY)
        self.rates = list(TaxRate.objects.values_list("pk", "local_rate", "approved_at"))

    def assertUnavailable(self, service, reason):
        status, out = check(service)
        self.assertEqual(status, 3)
        last = out.splitlines()[-1]
        self.assertTrue(last.startswith("Tax rate check: source unavailable, nothing compared: "), last)
        self.assertIn(reason, last)
        self.assertEqual(list(TaxRate.objects.values_list("pk", "local_rate", "approved_at")), self.rates)

    def test_a_service_that_cannot_be_reached(self):
        self.assertUnavailable(StateService(layer=http.FetchError("tnmap.tn.gov could not be reached: timed out")), "could not be reached")

    def test_a_missing_service(self):
        missing = {"error": {"code": 404, "message": "Service not found", "details": []}}
        self.assertUnavailable(StateService(layer=missing), 'is missing: the service answered "Service not found"')

    def test_a_layer_that_is_not_a_feature_layer_or_table(self):
        group = {"id": 0, "name": "Boundaries", "type": "Group Layer", "fields": None}
        self.assertUnavailable(StateService(layer=group), "is a Group Layer, not a feature layer or table")

    def test_a_layer_without_a_field(self):
        layer = load("tn_tax_layer.json")
        layer["fields"] = [field for field in layer["fields"] if field["name"] != "TAXRATE"]
        self.assertUnavailable(StateService(layer=layer), "has no field TAXRATE (rate)")

    def test_an_area_without_a_field(self):
        self.assertUnavailable(StateService(features=without("CITY")), "has no field CITY")

    def test_an_area_whose_rate_is_not_a_number(self):
        def garble(features):
            features[0]["properties"]["TAXRATE"] = "n/a"
            return features
        self.assertUnavailable(StateService(features=garble), "could not be read")

    def test_a_service_that_lists_no_areas(self):
        self.assertUnavailable(StateService(features=lambda features: []), "listed no county areas")

    def test_a_query_answered_with_an_error(self):
        class Failing(StateService):
            def __call__(self, url, **kwargs):
                if url.endswith("/query"):
                    return {"error": {"code": 400, "message": "Invalid query"}}
                return super().__call__(url, **kwargs)
        self.assertUnavailable(Failing(), "answered with an error")

    def test_the_import_stops_with_the_reason(self):
        missing = {"error": {"code": 404, "message": "Service not found"}}
        with StateService(layer=missing).patch(), self.assertRaisesMessage(CommandError, "Source unavailable"):
            call_command("import_tax_rates", stdout=io.StringIO())

    def test_the_import_needs_boundaries_the_check_does_not(self):
        table = load("tn_tax_layer.json") | {"type": "Table", "geometryType": None}
        with StateService(layer=table).patch(), self.assertRaisesMessage(CommandError, "has no polygon boundaries"):
            call_command("import_tax_rates", stdout=io.StringIO())
        self.assertEqual(check(StateService(layer=table))[0], 0)


class RateDiffersTests(TestCase):
    """A completed comparison exits 0; a changed rate waits for approval."""

    def setUp(self):
        import_fixture_rates(today=TODAY)

    def test_a_changed_rate_waits_for_approval_and_the_check_completes(self):
        def raise_cleveland(features):
            for feature in features:
                if feature["properties"]["SITUS"] == "0601":
                    feature["properties"]["TAXRATE"] = "3.00"
            return features

        status, out = check(StateService(features=raise_cleveland))
        self.assertEqual(status, 0)
        self.assertIn("Cleveland, TN: rate changed from 7% + 2.75% = 9.75% to 7% + 3% = 10%; waiting for the owner's approval", out)
        self.assertIn("1 rate change(s) found", out.splitlines()[-1])
        pending = TaxRate.objects.get(jurisdiction__code="0601", approved_at__isnull=True)
        self.assertTrue(pending.is_pending)
        self.assertEqual(pending.local_rate, Decimal("3.000"))

    def test_nothing_changed(self):
        status, out = check(StateService())
        self.assertEqual(status, 0)
        self.assertIn("0 rate change(s) found", out.splitlines()[-1])
        self.assertFalse(TaxRate.objects.filter(approved_at__isnull=True).exists())


class SettingsTests(TestCase):
    def test_the_defaults_are_todays_service(self):
        self.assertEqual(settings.TAX_RATES_SERVICE_URL, TODAYS_SERVICE)
        source = tax_rates.configured_source()
        self.assertEqual((source.url, source.layer), (TODAYS_SERVICE, "0"))
        self.assertEqual(source.fields, {"code": "SITUS", "county": "COUNTY", "city": "CITY", "rate": "TAXRATE"})

    def test_todays_service_is_asked_for_its_layer_then_queried(self):
        service = StateService()
        with service.patch():
            tax_rates.fetch_rows(geometry=False)
        urls = [url for url, _ in service.calls]
        self.assertEqual(urls[0], f"{TODAYS_SERVICE}/0")
        self.assertEqual(urls[1:], [f"{TODAYS_SERVICE}/0/query"] * 2)
        params = service.calls[1][1]["params"]
        self.assertEqual((params["where"], params["outFields"]), ("CITY = '(Unincorporated)'", "SITUS,COUNTY,CITY,TAXRATE"))

    @override_settings(
        TAX_RATES_SERVICE_URL="https://example.gov/arcgis/rest/services/TAX/MapServer", TAX_RATES_LAYER="4",
        TAX_RATES_FIELD_CODE="SITUS_CODE", TAX_RATES_FIELD_COUNTY="COUNTY_NAME", TAX_RATES_FIELD_CITY="CITY_NAME",
        TAX_RATES_FIELD_RATE="LOCAL_RATE",
    )
    def test_another_service_layer_and_field_names(self):
        service = StateService(rename=RENAMED)
        status, out = check(service)
        self.assertEqual(status, 0, out)
        self.assertIn("0 rate change(s) found", out.splitlines()[-1])
        urls = {url for url, _ in service.calls}
        self.assertEqual(urls, {"https://example.gov/arcgis/rest/services/TAX/MapServer/4", "https://example.gov/arcgis/rest/services/TAX/MapServer/4/query"})
        wheres = [kwargs["params"]["where"] for url, kwargs in service.calls if url.endswith("/query")]
        self.assertEqual(wheres[0], "CITY_NAME = '(Unincorporated)'")
        self.assertTrue(wheres[1].startswith("COUNTY_NAME IN ("))

    @override_settings(TAX_RATES_FIELD_RATE="RATE")
    def test_a_field_name_setting_the_service_lacks(self):
        status, out = check(StateService())
        self.assertEqual(status, 3)
        self.assertIn("has no field RATE (rate)", out)

    def test_settings_that_cannot_be_right_never_reach_the_network(self):
        for setting, value, reason in [
            ("TAX_RATES_SERVICE_URL", "http://tnmap.tn.gov/arcgis", "must start with https://"),
            ("TAX_RATES_LAYER", "zero", "must be the layer or table's number"),
            ("TAX_RATES_FIELD_CITY", "CITY = '' OR 1=1 --", "TAX_RATES_FIELD_CITY is not a field name"),
        ]:
            with self.subTest(setting), override_settings(**{setting: value}):
                service = StateService()
                status, out = check(service)
                self.assertEqual(status, 3)
                self.assertIn(reason, out)
                self.assertEqual(service.calls, [])


class TaxRateSourceCommandTests(SimpleTestCase):
    """tax_rate_source tests the configured source and changes nothing; it
    needs no database."""

    def run_command(self, service):
        out = io.StringIO()
        with service.patch():
            try:
                call_command("tax_rate_source", stdout=out)
            except SystemExit as exit_:
                return exit_.code, out.getvalue()
        return 0, out.getvalue()

    def test_it_prints_what_it_found(self):
        status, out = self.run_command(StateService())
        self.assertEqual(status, 0)
        self.assertIn(f"Service: {TODAYS_SERVICE} (TAX_RATES_SERVICE_URL)", out)
        self.assertIn("Field for the rate: TAXRATE (TAX_RATES_FIELD_RATE)", out)
        self.assertIn("Found: Tax Rate Boundaries (Feature Layer, esriGeometryPolygon)", out)
        self.assertIn("Its fields: OBJECTID, SITUS, COUNTY, COUNTYFIPS, CITY, TAXRATE", out)
        self.assertIn("Boundaries for the import: yes", out)
        self.assertIn("  0601 Cleveland (Bradley County): local rate 2.75%", out)
        self.assertNotIn("Knox", out)  # outside the five counties: counted, not listed
        self.assertEqual(out.splitlines()[-1], "Tax rate source: OK")

    def test_it_says_why_a_source_is_unavailable(self):
        layer = load("tn_tax_layer.json")
        layer["fields"] = [field for field in layer["fields"] if field["name"] != "SITUS"]
        status, out = self.run_command(StateService(layer=layer))
        self.assertEqual(status, 3)
        self.assertIn("Its fields: OBJECTID, COUNTY, COUNTYFIPS, CITY, TAXRATE", out)
        self.assertEqual(out.splitlines()[-1], "Tax rate source: unavailable: Layer 0 (Tax Rate Boundaries) has no field SITUS (code)")

    def test_a_missing_service(self):
        status, out = self.run_command(StateService(layer={"error": {"code": 404, "message": "Service not found"}}))
        self.assertEqual(status, 3)
        self.assertIn('Tax rate source: unavailable: https://tnmap.tn.gov/', out)
        self.assertIn('is missing: the service answered "Service not found"', out)


class NoJurisdictionChangesTests(TestCase):
    def test_an_unavailable_source_adds_no_jurisdiction(self):
        check(StateService(layer=http.FetchError("down")))
        self.assertFalse(TaxJurisdiction.objects.exists())
