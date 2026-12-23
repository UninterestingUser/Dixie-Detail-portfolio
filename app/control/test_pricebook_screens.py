"""The pricebook and vehicle screens of V2 (decision 0184): every service's
table is in a draft's one form whichever chip shows, hours are typed either
way, a draft saved unchanged stays as it was, and no screen shows a decimal
hour. Forms are read from the page and sent as a browser would send them."""

import re
from decimal import Decimal
from html.parser import HTMLParser

from django.urls import NoReverseMatch, get_resolver, reverse
from django.utils import timezone

from customers.models import Customer
from pricebook.models import PricebookVersion
from vehicles.models import ModelYearClassification, VehicleClass

from .fixtures import TailnetClient
from .pricebook_views import hours_from
from .templatetags.control import dollars, table_hours
from .test_catalog import CatalogTestCase
from .test_pricebook import PricebookTestCase, ThreeBookedJobs
from .test_settings_screens import Page


class Words(HTMLParser):
    """The words a person can read on a page, its boxes' values included."""

    def __init__(self, html):
        super().__init__()
        self.words, self.off = [], 0
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.off += tag in ("script", "style")
        if tag == "input" and attrs.get("type") != "hidden" and "hours" in attrs.get("name", ""):
            self.words.append(f"{attrs.get('value', '')} hours")

    def handle_endtag(self, tag):
        self.off -= tag in ("script", "style")

    def handle_data(self, data):
        if not self.off:
            self.words.append(data)


class DraftFormTests(PricebookTestCase):
    def setUp(self):
        super().setUp()
        self.client.post(reverse("pricebook-new-draft"))
        self.draft = PricebookVersion.objects.get(status="draft")
        self.url = reverse("pricebook-version", args=[self.draft.number])
        self.save_url = reverse("pricebook-save", args=[self.draft.number])

    def form(self):
        """What a browser sends for the draft's form, as the screen shows it."""
        page = Page(self.client.get(self.url).content.decode())
        self.assertEqual(page.actions[None], self.save_url)
        return page.sent(None)

    def stored(self):
        return (
            list(self.draft.prices.order_by("pk").values()), list(self.draft.derived_price_rules.order_by("pk").values()),
            list(self.draft.condition_levels.order_by("pk").values()), PricebookVersion.objects.get(pk=self.draft.pk).notes,
        )

    def cell(self, service, **found):
        return self.draft.prices.filter(service__name=service, **found).order_by("pk").first()

    def odd_hours(self):
        """Hours no whole minute holds, as Monthly Maintenance, Full-size size 3."""
        cell = self.cell("Full Detail", vehicle_class__name="Full-size")
        cell.one_person_service_hours = Decimal("4.875")
        cell.save()
        return cell

    def test_every_price_is_in_the_one_form_and_each_service_has_a_chip(self):
        sent = self.form()
        for cell in self.draft.prices.all():
            self.assertIn(f"hours-{cell.pk}", sent)
            self.assertIn(f"price-{cell.pk}", sent)
        text = self.client.get(self.url).content.decode()
        chips = re.findall(r'data-shows-part="([^"]+)">([^<]+)<', text)
        self.assertEqual([name for _, name in chips], ["Full Detail", "Interior", "Exterior", "1-Step", "2-Step", "Motorcycle", "Monthly", "Quarterly", "Add-ons", "Rules"])
        for part, _ in chips:
            self.assertIn(f'data-part="{part}"', text)

    def test_an_unchanged_draft_saves_as_it_was(self):
        self.odd_hours()
        before = self.stored()
        response = self.client.post(self.save_url, self.form())
        self.assertRedirects(response, self.url)
        self.assertEqual(self.stored(), before)

    def test_hours_no_whole_minute_holds_show_rounded_and_stay(self):
        cell = self.odd_hours()
        sent = self.form()
        self.assertEqual(sent[f"hours-{cell.pk}"], "4:53")
        self.client.post(self.save_url, sent)
        cell.refresh_from_db()
        self.assertEqual(cell.one_person_service_hours, Decimal("4.875"))

    def test_a_save_while_another_service_shows_keeps_every_price(self):
        full = self.cell("Full Detail")
        interior = self.cell("Interior Only")
        before = {cell["id"]: cell for cell in self.stored()[0]}
        # Changed under one chip, saved with another showing.
        sent = {**self.form(), f"price-{full.pk}": "255.50", "part": f"service-{interior.service_id}"}
        response = self.client.post(self.save_url, sent)
        self.assertEqual(response["Location"], f"{self.url}#service-{interior.service_id}")
        before[full.pk]["price"] = Decimal("255.50")
        self.assertEqual({cell["id"]: cell for cell in self.stored()[0]}, before)

    def test_the_part_in_the_address_is_only_ever_a_part(self):
        response = self.client.post(self.save_url, {**self.form(), "part": "x\r\n//example.com"})
        self.assertEqual(response["Location"], self.url)

    def test_hours_typed_both_ways_save_the_same(self):
        first, second = self.draft.prices.order_by("pk")[:2]
        for clock, decimal, stored in (("6:30", "6.5", "6.5"), ("4:45", "4.75", "4.75"), ("7:00", "7", "7"), ("0:15", ".25", "0.25")):
            with self.subTest(hours=clock):
                self.client.post(self.save_url, {**self.form(), f"hours-{first.pk}": clock, f"hours-{second.pk}": decimal})
                first.refresh_from_db()
                second.refresh_from_db()
                self.assertEqual(first.one_person_service_hours, Decimal(stored))
                self.assertEqual(second.one_person_service_hours, Decimal(stored))

    def test_hours_that_cannot_be_read(self):
        for typed in ("", "6:75", "6:3", "-1", "nan", "six", "1e2", "6:30:00"):
            with self.subTest(typed=typed), self.assertRaisesMessage(ValueError, "enter hours as 6:30 or 6.5"):
                hours_from(typed, Decimal("4"), "Full Detail")

    def test_a_mistake_in_another_table_marks_its_chip_and_keeps_what_was_typed(self):
        cell, other = self.cell("Interior Only"), self.cell("Full Detail")
        before = self.stored()
        response = self.client.post(self.save_url, {**self.form(), f"hours-{cell.pk}": "soon", f"price-{other.pk}": "999"})
        self.assertEqual(self.stored(), before)
        text = response.content.decode()
        self.assertContains(response, 'role="alert"')
        self.assertContains(response, "Interior, ")
        self.assertRegex(text, rf'class="chip is-wrong" href="#service-{cell.service_id}"')
        self.assertEqual(text.count("chip is-wrong"), 1)
        sent = Page(text).sent(None)
        self.assertEqual((sent[f"hours-{cell.pk}"], sent[f"price-{other.pk}"]), ("soon", "999"))

    def test_cents_show_only_when_a_price_has_them(self):
        self.assertEqual([dollars(Decimal(price)) for price in ("330.00", "330.50", "1250")], ["$330", "$330.50", "$1,250"])
        self.assertEqual([table_hours(Decimal(hours)) for hours in ("6.5", "4.875", "2.25", "10")], ["6:30", "4:53", "2:15", "10:00"])


class PublishChoicesTests(ThreeBookedJobs):
    def page_url(self):
        return reverse("pricebook-publish", args=[2]) + f"?effective_date={timezone.localdate().isoformat()}"

    def test_the_form_as_it_opens_keeps_every_price(self):
        page = Page(self.client.get(self.page_url()).content.decode())
        choices = {name: value for name, value in page.sent(None).items() if name.startswith("choice-")}
        self.assertEqual(set(choices.values()), {"keep"})
        self.assertEqual(len(choices), 3)

    def test_custom_without_an_amount_publishes_nothing_and_keeps_the_picks(self):
        first, second = [job.pk for job in (self.first, self.second)]
        response = self.client.post(reverse("pricebook-publish", args=[2]), {
            "effective_date": timezone.localdate().isoformat(), "publish": "yes", f"choice-{first}": "custom", f"amount-{first}": "", f"choice-{second}": "use_new"})
        self.assertFalse(PricebookVersion.objects.get(number=2).is_published)
        sent = Page(response.content.decode()).sent(None)
        self.assertEqual((sent[f"choice-{first}"], sent[f"choice-{second}"]), ("custom", "use_new"))
        self.assertContains(response, "Enter an amount.", count=1)


class VehicleScreensTests(CatalogTestCase):
    def test_vehicles_counts_each_row(self):
        text = " ".join(self.client.get(reverse("catalog")).content.decode().split())
        waiting = ModelYearClassification.objects.filter(in_review=True).count()
        self.assertIn(f'<span class="count">{waiting}</span>', text)
        self.assertIn(f'<strong>Classes</strong><span class="val">{VehicleClass.objects.offered().count()}</span>', text)
        self.assertIn('<strong>Differences</strong><span class="val">None</span>', text)

    def test_a_refused_override_opens_its_folds_and_keeps_what_was_typed(self):
        for name, words in (("model-override", "Set class"), ("third-row", "Set third row")):
            with self.subTest(form=name):
                response = self.client.post(reverse(name, args=[self.rav4.pk]), {
                    "year": 2019, "year_from": "2021", "year_to": "2018", "vehicle_class": self.crossover.pk, "size": "", "flag": "never", "note": "invented"})
                self.assertEqual(response.status_code, 200)
                page = Page(response.content.decode())
                self.assertTrue(page.errors)
                self.assertTrue(all(fold["open"] for error in page.errors for fold in error["folds"]))
                self.assertTrue(page.fold(words)["open"])
                self.assertIn("Check this", page.fold("Overrides")["words"])
                self.assertContains(response, "invented")
        self.assertFalse(self.rav4.overrides.filter(archived_at=None).exists())

    def test_a_model_opens_with_every_fold_closed(self):
        page = Page(self.client.get(reverse("catalog"), {"model_id": self.rav4.pk, "year": 2019}).content.decode())
        self.assertFalse([fold["words"] for fold in page.folds if fold["open"]])
        for name in ("Facts", "Years", "Overrides", "Test price", "History", "Another vehicle"):
            page.fold(name)


class NoDecimalHoursTests(ThreeBookedJobs):
    """Every address that opens on its own, or with a job, customer, vehicle or
    pricebook version, read as a person would."""

    DECIMAL = re.compile(r"\d+\.\d+\s*(?:hours?|hrs?|h)\b", re.I)

    def addresses(self):
        job = self.first
        numbers = {"number": 2, "version": 2, "customer_id": job.customer_id, "vehicle_id": job.vehicle_id}
        for name, entries in get_resolver("control.urls").reverse_dict.lists():
            if not isinstance(name, str) or name in ("sign-out", "sign-in"):
                continue
            for possibilities, _, _, _ in entries:
                for _, params in possibilities:
                    tries = [{}] if not params else [dict.fromkeys(params, value) for value in dict.fromkeys((job.pk, job.customer_id, job.vehicle_id, 1, 2))]
                    for values in tries:
                        try:
                            yield reverse(name, kwargs={param: numbers.get(param, value) for param, value in values.items()})
                        except NoReverseMatch:
                            continue

    def test_no_screen_shows_a_decimal_hour(self):
        PricebookVersion.objects.get(number=2).prices.update(one_person_service_hours=Decimal("4.875"))
        day = timezone.localdate().isoformat()
        read = 0
        for url in sorted(set(self.addresses())) + [reverse("pricebook-publish", args=[2]) + f"?effective_date={day}"]:
            response = self.client.get(url)
            if response.status_code != 200 or "text/html" not in response.get("Content-Type", ""):
                continue
            read += 1
            words = " ".join(" ".join(Words(response.content.decode()).words).split())
            self.assertIsNone(self.DECIMAL.search(words), url)
        self.assertGreater(read, 40)
        self.assertContains(self.client.get(reverse("pricebook-version", args=[2])), "4:53")


class StaffTests(PricebookTestCase):
    def test_staff_see_the_prices_and_no_box(self):
        self.client.post(reverse("pricebook-new-draft"))
        staff = TailnetClient()
        staff.force_login(self.helper_user)
        text = staff.get(reverse("pricebook-version", args=[2])).content.decode()
        self.assertIn("4:00", text)
        self.assertNotIn('name="price-', text)
        self.assertNotIn("Save draft", text)
        self.assertNotIn("Publish", text)
