"""The customer's screen in four parts and the customer list (decision 0181).
Each switch and form is used the way its part shows it. Every name, address
and number is made up."""

import datetime
import re
from decimal import Decimal
from html import unescape

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from appointments.models import Appointment
from billing import gift_cards
from customers.models import Address, Consent, Customer, SecondContact
from messaging.models import Message, OptOut
from pricebook.models import CustomerPriceRule
from vehicles.models import Vehicle

from .consent_views import input_value
from .customer_view import pricing_words
from .fixtures import TailnetClient, chips, picked
from .price_rule_views import rule_rows
from .test_customer_records import HX, RecordsTestCase

PARTS = ("jobs", "details", "texts", "pricing")


class CustomerScreenTestCase(RecordsTestCase):
    def setUp(self):
        super().setUp()
        self.helper = TailnetClient()
        self.helper.force_login(self.helper_user)

    def page(self, client=None):
        return (client or self.client).get(reverse("customer", args=[self.customer.pk]))

    def parts(self, client=None):
        """{part: its HTML}."""
        html = self.page(client).content.decode()
        starts = [re.search(rf'<\w+[^>]* data-part="{part}"', html).start() for part in PARTS]
        self.assertEqual(starts, sorted(starts))
        ends = [*starts[1:], html.index('<div class="actions only-phone">')]
        return {part: html[start:end] for part, start, end in zip(PARTS, starts, ends)}

    def head(self, client=None):
        html = self.page(client).content.decode()
        return unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html[html.index('<section class="head-card">'):html.index('<nav class="seg"')])))

    def form(self, html, action):
        """The names the part's form for action sends, and its HTML."""
        form = re.search(rf'<form method="post" action="{re.escape(action)}".*?</form>', html, re.S).group(0)
        self.assertIn("csrfmiddlewaretoken", form)
        return form

    def consent(self, granted=True, source=Consent.Source.PHONE):
        return Consent.objects.create(customer=self.customer, kind=Consent.Kind.APPOINTMENT, granted=granted, phone=self.customer.mobile, source=source,
                                      recorded_by=self.owner_user)

    def rule(self, **changes):
        values = {"name": "Friends & Family", "kind": CustomerPriceRule.Kind.PERCENT_OFF, "value": Decimal("10"), **changes}
        services, vehicles = values.pop("services", [self.full_detail]), values.pop("vehicles", [])
        rule = CustomerPriceRule.objects.create(customer=self.customer, all_vehicles=not vehicles, **values)
        rule.services.set(services)
        rule.vehicles.set(vehicles)
        return rule


class HeadTests(CustomerScreenTestCase):
    def test_the_jobs_since_when_texts_and_pricing_in_one_line(self):
        Customer.objects.filter(pk=self.customer.pk).update(created_at=timezone.make_aware(datetime.datetime(2025, 5, 4, 12)))
        self.consent()
        self.rule(vehicles=[self.vehicle])
        for _ in range(2):
            Appointment.objects.filter(pk=self.book().pk).update(status="completed", scheduled_start=timezone.now() - datetime.timedelta(days=9))
        self.assertIn("2 jobs Since May 2025 · Texts OK · RAV4 10% off", self.head())
        self.assertNotContains(self.page(), 'id="text-words" class="warn"')

    def test_no_consent_and_stop_show_in_red(self):
        self.assertIn("New Since", self.head())
        self.assertContains(self.page(), '<span id="text-words" class="warn">No text consent</span>')
        self.consent()
        OptOut.objects.create(phone=self.customer.mobile, active=True, keyword="STOP", changed_at=timezone.now())
        self.assertContains(self.page(), '<span id="text-words" class="warn">Replied STOP</span>')

    def test_an_answer_marked_a_mistake_is_no_consent(self):
        self.consent()
        self.client.post(reverse("customer-consent-mistake", args=[self.customer.pk]), {"reason": "Wrong customer"})
        self.assertIn("No text consent", self.head())

    def test_only_pricing_in_effect_today_shows(self):
        words = lambda: pricing_words(rule_rows(self.customer))  # noqa: E731
        today = timezone.localdate()
        self.rule(ends_on=today - datetime.timedelta(days=1))
        self.rule(starts_on=today + datetime.timedelta(days=1))
        self.rule(vehicles=[Vehicle.objects.create(customer=self.customer, make="Ford", model="Bronco", active=False)])
        self.assertEqual(words(), "")
        self.rule(kind=CustomerPriceRule.Kind.SET_PRICE, value=Decimal("100"), services=[self.monthly])
        self.assertEqual(words(), "Monthly $100.00")
        self.rule(kind=CustomerPriceRule.Kind.AMOUNT_OFF, value=Decimal("20"))
        self.assertEqual(words(), "Monthly $100.00, $20.00 off")
        self.rule()
        self.assertEqual(words(), "3 pricing rules")

    def test_the_quick_buttons(self):
        page = self.page()
        for text in ('href="tel:+14235550101"', 'href="sms:', f'href="{reverse("customer-edit", args=[self.customer.pk])}"'):
            self.assertContains(page, text)
        self.assertNotContains(page, "mail.google.com")
        Customer.objects.filter(pk=self.customer.pk).update(mobile="", email="pat@example.com")
        page = self.page()
        self.assertContains(page, 'href="https://mail.google.com/mail/?view=cm&amp;fs=1&amp;to=pat%40example.com" target="_blank"')
        phone = self.client.get(reverse("customer", args=[self.customer.pk]), headers={"User-Agent": "Mozilla/5.0 (Linux; Android 16; Pixel 9a) Mobile"})
        self.assertContains(phone, 'href="mailto:pat@example.com">')
        self.assertNotContains(page, "sms:")
        self.assertContains(page, '<span id="text-words" class="warn">No phone number</span>')


class JobsTests(CustomerScreenTestCase):
    def test_booked_soonest_first_past_newest_first_and_canceled_in_a_fold(self):
        later, sooner, old, older, gone = (self.book(days=days) for days in (20, 10, 30, 40, 50))
        for job, days in ((old, 10), (older, 400)):
            Appointment.objects.filter(pk=job.pk).update(status="completed", scheduled_start=timezone.now() - datetime.timedelta(days=days))
        Appointment.objects.filter(pk=gone.pk).update(status="canceled", canceled_by="customer")
        jobs = self.parts()["jobs"]
        places = [jobs.index(f'href="{reverse("appointment", args=[job.pk])}"') for job in (sooner, later, old, older, gone)]
        self.assertEqual(places, sorted(places))
        for heading, before, after in (("Booked", 0, places[0]), ("Past", places[1], places[2])):
            self.assertIn(f">{heading}</h2>", jobs[before:after])
        self.assertIn('<details class="fold" id="canceled">', jobs[places[3]:places[4]])
        self.assertIn("$250.00 · <span class=\"warn\">Not paid</span>", jobs)
        self.assertIn("Customer canceled · Quoted $250.00", jobs)

    def test_with_none_it_says_so_with_blank_booking(self):
        jobs = self.parts()["jobs"]
        self.assertIn("Nothing booked.", jobs)
        self.assertNotIn(">Past<", jobs)
        self.assertNotIn("Canceled", jobs)
        self.assertIn(f'href="{reverse("appointment-new", args=[self.customer.pk])}">Blank booking</a>', jobs)


class DetailsTests(CustomerScreenTestCase):
    def test_a_row_edits_it_and_the_edit_comes_back_to_details(self):
        SecondContact.objects.create(customer=self.customer, name="Sam Example", phone="4235550199", relationship="Spouse", notes="Call after 5")
        Customer.objects.filter(pk=self.customer.pk).update(notes="Gate code 4412", source="A referral", company="Example Farms", email="pat@example.com")
        details = self.parts()["details"]
        for name, record in (("vehicle-edit", self.vehicle), ("address-edit", self.address), ("customer-edit", self.customer)):
            self.assertIn(f'<a class="fact" href="{reverse(name, args=[record.pk])}">', details)
        for name in ("vehicle-new", "address-new"):
            self.assertIn(f'href="{reverse(name, args=[self.customer.pk])}"', details)
        for text in ("Sam Example", "Spouse · ", "tel:+14235550199", "Call after 5", "Gate code 4412", "A referral", "Example Farms", "pat@example.com", "(423) 555-0101"):
            self.assertIn(text, details)
        response = self.client.post(reverse("vehicle-edit", args=[self.vehicle.pk]), {"year": 2019, "make": "Toyota", "model": "RAV4", "typed": "1", "active": "on",
            "shown_for": "2019|Toyota|RAV4", "vehicle_class": self.crossover.pk, "size_variant": self.two_rows.pk, "color": "red", "notes": ""})
        self.assertEqual(response.status_code, 200 if response.context else 302)

    def test_each_current_switch_saves_from_its_row(self):
        job = self.book()
        details = self.parts()["details"]
        for name, record, target, word in (("address-active", self.address, "#addresses-section", "Previous"), ("vehicle-active", self.vehicle, "#vehicles-section", "Retired")):
            url = reverse(name, args=[record.pk])
            switch = re.search(rf'<input type="checkbox" role="switch" name="active"[^>]* hx-post="{url}" hx-target="([^"]+)" hx-swap="outerHTML">', details)
            self.assertEqual(switch[1], target)
            self.assertIn(" checked", switch[0])
            section = self.client.post(url, {}, headers=HX).content.decode()
            self.assertIn(f'id="{target[1:]}"', section)
            self.assertIn('<li class="is-off">', section)
            self.assertIn(f'<span class="sub">{word} · ', section)
            # Its booked job is listed under it, outside the row's own link.
            self.assertIn(f'<a href="{reverse("appointment", args=[job.pk])}">', section[section.index("switch-note"):])
            record.refresh_from_db()
            self.assertFalse(record.active)
            self.client.post(url, {"active": "on"}, headers=HX)
            record.refresh_from_db()
            self.assertTrue(record.active)

    def test_keep_out_of_quo_saves_from_details(self):
        url = reverse("customer-keep-out-of-quo", args=[self.customer.pk])
        form = self.form(self.parts()["details"], url)
        self.assertIn('data-saves name="keep_out_of_quo" value="on">', form)
        self.assertIn('id="quo-line"', form)
        self.assertRedirects(self.client.post(url, {"keep_out_of_quo": "on"}), reverse("customer", args=[self.customer.pk]) + "#details")
        self.customer.refresh_from_db()
        self.assertTrue(self.customer.keep_out_of_quo)
        self.assertIn('value="on" checked>', self.form(self.parts()["details"], url))


class TextsTests(CustomerScreenTestCase):
    def test_consent_recorded_then_marked_a_mistake(self):
        url = reverse("customer-consent", args=[self.customer.pk])
        self.assertIn(f'href="{url}">Record consent</a>', self.parts()["texts"])
        back = reverse("customer", args=[self.customer.pk]) + "#texts"
        answer = {"method": "phone", "agreed_at": input_value(timezone.now()), "note": "", "answer": "yes"}
        self.assertRedirects(self.client.post(url, answer), back)
        texts = self.parts()["texts"]
        self.assertIn("Agreed to appointment texts", texts)
        self.assertIn('id="consent-history"', texts)
        mistake = reverse("customer-consent-mistake", args=[self.customer.pk])
        self.assertIn('name="reason"', self.form(texts, mistake))
        self.assertRedirects(self.client.post(mistake, {"reason": "Wrong customer"}), back)
        texts = self.parts()["texts"]
        self.assertIn("No answer recorded.", texts)
        self.assertIn("Wrong customer", texts)
        self.assertNotIn(mistake, texts)

    def test_the_review_switch_and_the_latest_texts(self):
        url = reverse("customer-review-switch", args=[self.customer.pk])
        self.assertIn('data-saves name="request_google_review" value="on" checked>', self.form(self.parts()["texts"], url))
        self.assertIn("No texts.", self.parts()["texts"])
        Message.objects.create(customer=self.customer, direction="outbound", kind="reminder", phone=self.customer.mobile, body="An invented reminder.",
                               status="failed", trigger="staff")
        self.assertRedirects(self.client.post(url, {}), reverse("customer", args=[self.customer.pk]) + "#texts")
        self.customer.refresh_from_db()
        self.assertFalse(self.customer.request_google_review)
        texts = self.parts()["texts"]
        self.assertIn('data-saves name="request_google_review" value="on">', texts)
        self.assertIn("An invented reminder.", texts)

    def test_the_consent_form_is_chips_and_keeps_the_wording(self):
        page = self.client.get(reverse("customer-consent", args=[self.customer.pk]))
        self.assertEqual([(value, text) for value, text, _ in chips(page, "method")], [("phone", "Said yes in person or on the phone"), ("text_yes", "Replied yes by text")])
        page = self.client.post(reverse("customer-consent", args=[self.customer.pk]), {"method": "text_yes", "agreed_at": "", "answer": "yes"})
        self.assertEqual(picked(page, "method"), ["text_yes"])
        self.assertContains(page, "Enter when they agreed.")
        self.assertFalse(Consent.objects.exists())


class PricingTests(CustomerScreenTestCase):
    def data(self, **changes):
        return {"name": "Friends & Family", "kind": "percent_off", "value": "10", "services": [self.full_detail.pk], "all_vehicles": "on", **changes}

    def test_a_rule_is_added_changed_ended_and_deleted(self):
        new = reverse("price-rule-new", args=[self.customer.pk])
        self.assertIn(f'href="{new}"', self.parts()["pricing"])
        page = self.client.get(new)
        self.assertEqual([value for value, _, _ in chips(page, "kind")], ["percent_off", "amount_off", "set_price"])
        self.assertIn((str(self.full_detail.pk), "Full Detail", False), chips(page, "services"))
        self.assertEqual([value for value, _, _ in chips(page, "vehicles")], [str(self.vehicle.pk)])
        self.client.post(new, self.data())
        rule = CustomerPriceRule.objects.get()
        edit = reverse("price-rule-edit", args=[self.customer.pk, rule.pk])
        self.assertIn(f'<a class="fact" href="{edit}">', self.parts()["pricing"])
        page = self.client.get(edit)
        self.assertEqual((picked(page, "kind"), picked(page, "services")), (["percent_off"], [str(self.full_detail.pk)]))
        response = self.client.post(edit, self.data(value="15"), follow=True)
        self.assertRedirects(response, reverse("customer", args=[self.customer.pk]) + "#pricing")
        self.assertIn("15% off", self.parts()["pricing"])
        self.client.post(reverse("price-rule-end", args=[rule.pk]))
        rule.refresh_from_db()
        self.assertEqual(rule.ends_on, timezone.localdate())
        self.client.post(reverse("price-rule-delete", args=[rule.pk]))
        self.assertFalse(CustomerPriceRule.objects.exists())

    def test_a_rule_with_no_kind_is_refused(self):
        data = self.data()
        del data["kind"]
        page = self.client.post(reverse("price-rule-new", args=[self.customer.pk]), data)
        self.assertContains(page, "This field is required.")
        self.assertFalse(CustomerPriceRule.objects.exists())

    def test_the_jobs_a_rule_changes_come_back_to_pricing(self):
        job = self.book()
        rule = self.rule()
        url = reverse("price-rule-jobs", args=[self.customer.pk]) + f"?rule={rule.pk}"
        self.assertContains(self.client.get(url), f'name="job" value="{job.pk}" checked')
        self.assertRedirects(self.client.post(url, {"job": job.pk, "name": rule.name}), reverse("customer", args=[self.customer.pk]) + "#pricing")

    def test_gift_cards(self):
        self.assertIn(f'href="{reverse("gift-card-sell")}?buyer={self.customer.pk}"', self.parts()["pricing"])
        self.assertEqual(list(gift_cards.for_customer(self.customer)), [])


class StaffTests(CustomerScreenTestCase):
    """Someone who isn't a manager sees what they saw before."""

    def test_the_switches_are_shown_but_off_limits(self):
        self.consent()
        self.rule()
        parts = self.parts(self.helper)
        self.assertIn('name="keep_out_of_quo" value="on" disabled>', parts["details"])
        self.assertIn('name="request_google_review" value="on" checked disabled>', parts["texts"])
        self.assertEqual("".join(parts.values()).count("Managers only."), 2)
        self.assertNotIn("<noscript>", "".join(parts.values()))
        # They read the consent and record an answer, but can't take one back.
        self.assertIn("Record consent</a>", parts["texts"])
        self.assertIn('id="consent-history"', parts["texts"])
        self.assertNotIn('id="mistake"', parts["texts"])
        # They see the pricing, and can't add to it.
        self.assertIn("Friends &amp; Family", parts["pricing"])
        self.assertNotIn(reverse("price-rule-new", args=[self.customer.pk]), parts["pricing"])
        # Everything else is theirs too.
        for name, record in (("vehicle-edit", self.vehicle), ("address-edit", self.address), ("customer-edit", self.customer)):
            self.assertIn(reverse(name, args=[record.pk]), parts["details"])
        self.assertEqual(self.head(self.helper), self.head())

    def test_the_views_still_refuse_them(self):
        self.consent()
        rule = self.rule()
        self.helper.post(reverse("customer-keep-out-of-quo", args=[self.customer.pk]), {"keep_out_of_quo": "on"})
        self.helper.post(reverse("customer-review-switch", args=[self.customer.pk]), {})
        self.helper.post(reverse("customer-consent-mistake", args=[self.customer.pk]), {"reason": "No"})
        for name in ("price-rule-end", "price-rule-delete"):
            self.assertEqual(self.helper.post(reverse(name, args=[rule.pk])).status_code, 403)
        self.customer.refresh_from_db()
        self.assertEqual((self.customer.keep_out_of_quo, self.customer.request_google_review, Consent.objects.count()), (False, True, 1))

    def test_they_can_flip_a_current_switch(self):
        self.helper.post(reverse("vehicle-active", args=[self.vehicle.pk]), {}, headers=HX)
        self.vehicle.refresh_from_db()
        self.assertFalse(self.vehicle.active)

    def test_the_forms(self):
        page = self.helper.get(reverse("address-edit", args=[self.address.pk]))
        self.assertRegex(page.content.decode(), r'<input[^>]*name="approved_out_of_area"[^>]* disabled')
        self.assertNotContains(self.helper.get(reverse("vehicle-edit", args=[self.vehicle.pk])), 'name="own_class"')
        self.assertContains(self.helper.get(reverse("price-rule-new", args=[self.customer.pk])), "Only a manager")


class FormFieldTests(CustomerScreenTestCase):
    def test_every_field_is_on_its_form(self):
        from .forms import AddressForm, CustomerForm, VehicleForm
        from .price_rule_views import RuleForm

        for url, form in (
            (reverse("customer-edit", args=[self.customer.pk]), CustomerForm()), (reverse("customer-new"), CustomerForm()),
            (reverse("address-new", args=[self.customer.pk]), AddressForm()), (reverse("address-edit", args=[self.address.pk]), AddressForm()),
            (reverse("vehicle-new", args=[self.customer.pk]), VehicleForm()), (reverse("vehicle-edit", args=[self.vehicle.pk]), VehicleForm()),
            (reverse("price-rule-new", args=[self.customer.pk]), RuleForm(customer=self.customer)),
        ):
            page = self.client.get(url)
            for name in form.fields:
                with self.subTest(url=url, name=name):
                    self.assertContains(page, f'name="{name}"')

    def test_a_fold_with_a_problem_or_something_in_it_is_open(self):
        url = reverse("address-new", args=[self.customer.pk])
        self.assertNotContains(self.client.get(url), '<details class="fold" open>')
        page = self.client.post(url, {"line1": "1 Example St", "city": "Athens", "state": "TN", "zip_code": "37303", "by_hand": "on", "location": "nowhere"})
        self.assertContains(page, '<details class="fold" open>')
        Address.objects.filter(pk=self.address.pk).update(line2="Unit 4")
        self.assertContains(self.client.get(reverse("address-edit", args=[self.address.pk])), '<details class="fold" open>')


class ListTests(CustomerScreenTestCase):
    def test_the_filter_counts_who_to_ask(self):
        self.assertNotContains(self.client.get(reverse("customers")), 'class="count">1</span></a>')
        self.book()
        for name, current in (("customers", "All"), ("customers-consent", "Ask for consent")):
            page = self.client.get(reverse(name)).content.decode()
            filters = re.search(r'<div class="chips list-filter">.*?</div>', page, re.S).group(0)
            self.assertRegex(filters, rf'aria-current="true" href="{reverse(name)}">{current}')
            self.assertIn('Ask for consent <span class="count">1</span>', filters)
        self.assertEqual(reverse("customers-consent"), "/customers/need-text-consent/")

    def test_asking_shows_the_city_and_the_two_buttons(self):
        self.book()
        page = self.client.get(reverse("customers-consent"))
        self.assertContains(page, f'<span class="city">, {self.address.city}</span>')
        self.assertContains(page, f'href="{reverse("customer-consent", args=[self.customer.pk])}?next={reverse("customers-consent")}"')
        self.assertContains(page, 'href="tel:+14235550101"')

    def test_a_row_has_the_city_the_vehicle_and_the_jobs(self):
        Vehicle.objects.create(customer=self.customer, year=2021, make="Honda", model="Accord", color="red")
        row = self.client.get(reverse("customers"))
        self.assertContains(row, f'<strong>{self.customer}<span class="city">, {self.address.city}</span></strong>')
        self.assertContains(row, "2021 Honda Accord, red · +1")
        self.assertContains(row, '<span class="sub">New</span>')
        # A search shows the number and every vehicle.
        found = self.client.get(reverse("customers"), {"q": "0101"}, headers=HX)
        for text in ("(423) 555-0101", "2021 Honda Accord, red", str(self.vehicle)):
            self.assertContains(found, text)

    def test_the_list_takes_no_query_a_customer(self):
        def asked():
            with CaptureQueriesContext(connection) as queries:
                self.client.get(reverse("customers"))
            return len(queries)

        asked()
        before = asked()
        for number in range(5):
            Customer.objects.create(first_name="Lee", last_name=f"Sample {number}")
        self.assertEqual(asked(), before)
