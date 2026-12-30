"""Selling a gift card for a service, and using it (decision 0199), with
Stripe faked. Every name, number, code and amount is made up."""

import datetime
import re
import threading
from decimal import Decimal
from unittest import mock

from django.core.management import CommandError, call_command
from django.db import IntegrityError, connection, transaction
from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from appointments import booking
from appointments.models import Appointment
from control.fixtures import chips, local, open_day
from control.test_promotions import PromotionsTestCase
from control.availability_views import priced_services
from customers.models import Address, Consent, Customer
from messaging.models import Message
from pricebook.models import Price, PricebookVersion, PricedLine
from pricebook.pricing import BookedByQuote, PricingError
from promotions import offers
from promotions.models import Promotion
from publicapi.testing import PublicClient, add_model
from vehicles.models import SizeVariant, VehicleClass

from . import covers, gift_cards, payments
from .methods import PaymentMethod
from .models import CardWait, GiftCard, GiftCardCover, GiftCardSale, PayLink, Payment, StripeCharge, TaxJurisdiction, TaxRate
from .payments import PaymentError
from .testing import FakeStripe, charge, event, post_event

D = Decimal
GIFT_CARDS, BOTH, BOOKINGS = Promotion.AppliesTo.GIFT_CARDS, Promotion.AppliesTo.BOTH, Promotion.AppliesTo.BOOKINGS
CASH = PaymentMethod.CASH
Kind = PricedLine.Kind
# 10% of $355.00, rounded to a whole dollar as the pricing engine does.
CONDITION_2 = D("36.00")


class WorkTestCase(PromotionsTestCase):
    """Full Detail on a two-row Medium is $355.00, and the highest rate on
    file is Bradley County's 9.75%."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.price(cls.full_detail, "355.00")
        add_model("Toyota", "RAV4", cls.crossover, 2)
        cls.near = cls.place("Hamilton", "TN", "2.25", "7")
        cls.georgia = cls.place("Whitfield", "GA", "0", "0")
        cls.other_customer = Customer.objects.create(first_name="Lee", last_name="Sample", mobile="4235550122")

    @classmethod
    def place(cls, county, state, local_rate, state_rate):
        where = TaxJurisdiction.objects.create(state=state, name=f"{county} County", county=county, code=f"9{len(county)}",
                                               kind=TaxJurisdiction.Kind.COUNTY if state == "TN" else TaxJurisdiction.Kind.STATE)
        TaxRate.objects.create(jurisdiction=where, state_rate=D(state_rate), local_rate=D(local_rate), effective_from=datetime.date(2020, 1, 1),
                               approved_at=timezone.now())
        return Address.objects.create(customer=cls.customer, line1="2 Sample Rd", city="Sampleton", state=state, zip_code="37000", county=county)

    @classmethod
    def price(cls, service, amount):
        Price.objects.filter(version=PricebookVersion.current(), service=service, vehicle_class=cls.crossover).update(price=D(amount))

    def setUp(self):
        super().setUp()
        self.stripe = FakeStripe()
        patch = self.stripe.patch()
        patch.start()
        self.addCleanup(patch.stop)
        self.public = PublicClient(origin=None, visitor="203.0.113.61")

    def work(self, service=None, level=1, add_ons=(), sent="", vehicle_class=None, size=None):
        vehicle_class = vehicle_class or self.crossover
        return gift_cards.price_work(service or self.full_detail, vehicle_class, size or self.two_rows, level, list(add_ons), sent)

    def start(self, **work):
        return gift_cards.start_sale(buyer=self.other_customer, work=self.work(**work), user=self.owner_user, recipient_name="Sam Sample")

    def full(self, **work):
        return gift_cards.pay_sale(self.start(**work), method=CASH, user=self.owner_user)

    def cash_card(self, amount):
        return gift_cards.sell(amount=D(amount), buyer=self.other_customer, method=CASH, user=self.owner_user)

    def use(self, job, card, **how):
        payment = gift_cards.use(job, card, user=how.pop("user", self.owner_user), **how)
        job.refresh_from_db()
        card.refresh_from_db()
        return payment

    def job_at(self, address, **booked):
        return self.fresh(self.book(address=address, **booked))

    def bill(self, job):
        return payments.bill(self.fresh(job))

    def shape(self, job):
        """Every line of a job, to tell whether it changed."""
        return [(line.kind, line.description, line.amount, line.covered, line.service_id, line.promotion_id, line.condition_level)
                for line in self.fresh(job).lines.order_by("position", "id")]

    def tapped(self, amount):
        made = charge(int(D(amount) * 100))
        self.assertEqual(post_event(self.public, event("charge.succeeded", made)).status_code, 200)
        return StripeCharge.objects.get(charge_id=made["id"])

    def paid_link(self, sale_link, amount, event_id=None):
        intent = self.stripe.paid_intent(int(D(amount) * 100))
        session = {"id": "cs_fake_gc", "payment_status": "paid", "payment_intent": intent["payment_intent"], "metadata": {"pay_code": sale_link}}
        data = event("checkout.session.completed", session, event_id)
        self.assertEqual(post_event(self.public, data).status_code, 200)
        return data, intent["id"]


class PriceTests(WorkTestCase):
    def test_the_price_and_the_highest_rate_on_file(self):
        work = self.work()
        self.assertEqual((work.before_tax, work.tax_rate, work.tax, work.total), (D("355.00"), D("9.750"), D("34.61"), D("389.61")))

    def test_a_condition_and_add_ons_are_in_the_amount(self):
        carpet = self.standard(PricebookVersion.current(), self.carpet)
        work = self.work(level=2, add_ons=[self.carpet])
        self.assertEqual(work.before_tax, D("355.00") + CONDITION_2 + carpet)
        self.assertEqual(work.total, work.before_tax + payments.money(work.before_tax * D("9.75") / 100))
        card = gift_cards.pay_sale(gift_cards.start_sale(buyer=self.customer, work=work), method=CASH, user=self.owner_user)
        self.assertEqual((card.amount, card.service, card.vehicle_class, card.size_variant, card.condition_level, list(card.add_ons.all())),
                         (work.total, self.full_detail, self.crossover, self.two_rows, 2, [self.carpet]))

    def test_a_buyers_own_pricing_never_applies(self):
        self.rule("percent_off", "50", [self.full_detail])
        sale = gift_cards.start_sale(buyer=self.customer, work=self.work())
        self.assertEqual(sale.amount, D("389.61"))

    def test_no_set_price_cant_be_sold_this_way(self):
        with self.assertRaises(BookedByQuote):
            self.work(level=3)
        custom = next(found for found in VehicleClass.objects.offered() if not priced_services(found, found.size_variants.first(), PricebookVersion.current()))
        size = custom.size_variants.first()
        data = {"kind": "full_service", "buyer": self.customer.pk, "vehicle_by": "type", "vehicle_class": custom.pk, "size": size.value if size else "",
                "service": self.full_detail.pk, "condition_level": "1"}
        page = self.sell_part(**data)
        self.assertContains(page, "Use Cash value instead")
        self.assertNotContains(page, "data-price")
        self.assertContains(self.client.post(reverse("gift-card-sell"), data), "Use Cash value instead", status_code=400)
        by_condition = {**data, "vehicle_class": self.crossover.pk, "size": "2", "condition_level": "3"}
        self.assertContains(self.client.post(reverse("gift-card-sell"), by_condition), "Use Cash value instead", status_code=400)
        self.assertFalse(GiftCardSale.objects.exists())

    def sell_part(self, **data):
        return self.client.post(reverse("gift-card-sell"), {"part": "1", "kind": "full_service", **data})

    def total_shown(self, page):
        return re.search(r"data-price>\$([\d.,]+)<", page.content.decode()).group(1)

    def test_both_ways_to_give_the_vehicle_reach_the_same_price(self):
        by_type = self.sell_part(vehicle_by="type", vehicle_class=self.crossover.pk, size="2",
                                 service=self.full_detail.pk, condition_level="1")
        by_model = self.sell_part(vehicle_by="model", year="2019", make="Toyota", model="RAV4", size="2",
                                  service=self.full_detail.pk, condition_level="1")
        self.assertEqual((self.total_shown(by_type), self.total_shown(by_model)), ("389.61", "389.61"))

    def test_the_form_sells_full_service_and_keeps_the_vehicle(self):
        response = self.client.post(reverse("gift-card-sell"), {
            "kind": "full_service", "buyer": self.customer.pk, "recipient_name": "Sam Sample", "vehicle_by": "model", "year": "2019", "make": "Toyota",
            "model": "RAV4", "size": "2", "service": self.full_detail.pk, "condition_level": "1", "amount": "1.00"})
        sale = GiftCardSale.objects.get()
        self.assertRedirects(response, reverse("gift-card-sale", args=[sale.pk]))
        # A typed amount is never read for Full service.
        self.assertEqual((sale.amount, sale.vehicle_words, sale.recipient_name), (D("389.61"), "2019 Toyota RAV4", "Sam Sample"))
        page = self.client.get(response["Location"])
        for shown in ("$389.61", "$355.00 + $34.61 tax", "2019 Toyota RAV4", "Tap to Pay", "Text link", "QR code"):
            self.assertContains(page, shown)
        self.client.post(reverse("gift-card-sale-record", args=[sale.pk]), {"method": "cash", "received": sale.amount})
        card = GiftCard.objects.get()
        page = self.client.get(reverse("gift-card", args=[card.pk]))
        for shown in (card.code, "Full Detail", card.vehicle_type, "2019 Toyota RAV4", "For Sam Sample"):
            self.assertContains(page, shown)

    def test_a_price_that_moved_since_the_screen_was_drawn_is_shown_first(self):
        data = {"kind": "full_service", "buyer": self.customer.pk, "vehicle_by": "type", "vehicle_class": self.crossover.pk,
                "size": "2", "service": self.full_detail.pk, "condition_level": "1", "shown_total": "300.00"}
        self.assertContains(self.client.post(reverse("gift-card-sell"), data), "The price is now $389.61", status_code=400)
        self.assertFalse(GiftCardSale.objects.exists())

    def test_the_form_asks_for_the_type_and_labels_both_name_boxes(self):
        page = self.client.get(reverse("gift-card-sell")).content.decode()
        for shown in ("Buyer first and last name", 'aria-label="Buyer first name"', 'aria-label="Buyer last name"', "Buyer phone number", "Full service", "Cash value"):
            self.assertIn(shown, page)
        response = self.client.post(reverse("gift-card-sell"), {"buyer": self.customer.pk, "amount": "50"})
        self.assertContains(response, "Pick the type of sale.", status_code=400)


class NoBuyerTests(WorkTestCase):
    """The buyer's name and number and the recipient are optional (decision 0200)."""

    def sold(self, **typed):
        """The card, sold through the screens."""
        customers = Customer.objects.count()
        response = self.client.post(reverse("gift-card-sell"), {"kind": "cash_value", "amount": "50.00", **typed})
        self.assertEqual(response.status_code, 302, response.content.decode()[-2000:])
        sale = GiftCardSale.objects.get()
        self.assertIsNone(sale.buyer)
        for page in (response["Location"], reverse("gift-cards"), reverse("gift-card-sale-qr", args=[sale.pk])):
            self.assertEqual(self.client.get(page).status_code, 200)
        self.client.post(reverse("gift-card-sale-text-link", args=[sale.pk]))
        self.assertFalse(Message.objects.exists())
        self.client.post(reverse("gift-card-sale-record", args=[sale.pk]), {"method": "cash", "received": sale.amount})
        self.assertEqual(Customer.objects.count(), customers)
        return GiftCard.objects.get()

    def test_nothing_known_of_the_buyer(self):
        card = self.sold()
        self.assertEqual((card.buyer, card.bought_by, card.recipient_name), (None, "", ""))
        self.assertContains(self.client.get(reverse("gift-card", args=[card.pk])), card.code)
        self.assertContains(self.client.get(reverse("gift-cards")), "No buyer name")
        self.use(self.job_at(self.near), card)
        self.assertEqual(card.balance, D("0.00"))

    def test_a_name_with_no_number_stays_on_the_card(self):
        card = self.sold(first_name="Robin", last_name="Sample", recipient_name="Sam Sample")
        page = self.client.get(reverse("gift-card", args=[card.pk]))
        self.assertContains(page, "For Sam Sample, from Robin")
        self.assertContains(page, "to Robin Sample")

    def test_a_number_with_no_name_stays_on_the_card(self):
        card = self.sold(mobile="(423) 555-0166")
        self.assertEqual(card.buyer_phone, "4235550166")
        self.assertContains(self.client.get(reverse("gift-card", args=[card.pk])), "(423) 555-0166")

    def test_the_channel_is_kept_on_the_card(self):
        page = self.client.get(reverse("gift-card-sell"))
        self.assertEqual([text for _, text, _ in chips(page, "channel")], ["Phone", "Text", "Email", "In person", "Other"])
        for typed, shown in (({"channel": "other", "channel_other": "Facebook Messenger"}, "Facebook Messenger"),
                             ({"channel": "other"}, "Other"), ({"channel": "text"}, "Text"), ({"channel": "in_person", "channel_other": "Left over"}, "In person"), ({}, "")):
            with self.subTest(typed=typed), transaction.atomic():
                card = self.sold(first_name="Robin", **typed)
                self.assertEqual(card.sold_by_way_of, shown)
                page = self.client.get(reverse("gift-card", args=[card.pk]))
                self.assertContains(page, f"Channel: {shown}", count=1 if shown else 0)
                transaction.set_rollback(True)

    def test_a_number_on_record_is_still_that_customer(self):
        self.client.post(reverse("gift-card-sell"), {"kind": "cash_value", "amount": "50.00", "mobile": "4235550122"})
        self.assertEqual(GiftCardSale.objects.get().buyer, self.other_customer)

    @override_settings(PAYMENTS_LIVE=True)
    def test_paying_by_link_or_tap_to_pay(self):
        sale = gift_cards.start_sale(amount=D("50.00"))
        code = payments.pay_link(sale).code
        self.assertIn("checkout.stripe.com", self.public.get(f"/pay/{code}")["Location"])
        self.client.post(reverse("gift-card-sale-tap-to-pay", args=[sale.pk]))
        self.tapped("50.00")
        self.assertContains(self.client.get(reverse("gift-card-sale-offer", args=[sale.pk])), "$50.00")
        self.paid_link(code, "50.00")
        self.assertIsNone(GiftCard.objects.get().buyer)
        self.assertContains(self.public.get(f"/pay/{code}", follow=True), "Paid in full")


class PromotionTests(WorkTestCase):
    def test_which_promotions_a_sale_and_a_booking_get(self):
        for applies_to, card, job in ((BOOKINGS, "355.00", "284.00"), (GIFT_CARDS, "284.00", "355.00"), (BOTH, "284.00", "284.00")):
            with self.subTest(applies_to=applies_to), transaction.atomic():
                self.sale(applies_to=applies_to)
                self.assertEqual(self.work().before_tax, D(card))
                inputs = booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1)
                inputs.pick_promotions(self.today, "")
                self.assertEqual(inputs.priced(self.today).total_before_tax, D(job))
                website = self.public.get("/api/public/v1/services").json()
                cell = next(cell for service in website["services"] if service["name"] == "Full Detail" for cell in service["prices"]
                            if cell["class_id"] == self.crossover.pk and cell["price"] == "355.00")
                self.assertEqual(cell["sale_price"], job if job != "355.00" else None)
                transaction.set_rollback(True)

    def test_reprice_never_offers_one_for_gift_cards_only(self):
        job = self.book()
        self.sale(applies_to=GIFT_CARDS, name="Card Sale")
        self.assertNotContains(self.client.get(reverse("appointment-reprice", args=[job.pk])), "Card Sale")
        self.sale(applies_to=BOTH, name="Everywhere Sale")
        self.assertContains(self.client.get(reverse("appointment-reprice", args=[job.pk])), "Everywhere Sale")

    def test_tax_is_on_the_sale_price_and_none_can_be_picked(self):
        promotion = self.sale(applies_to=GIFT_CARDS)
        work = self.work()
        self.assertEqual((work.before_tax, work.tax, work.regular), (D("284.00"), D("27.69"), D("355.00")))
        self.assertEqual([(row["regular"], row["sale_name"], row["sale"]) for row in work.rows], [(D("355.00"), promotion.name, D("284.00"))])
        self.assertEqual(self.work(sent="none").before_tax, D("355.00"))
        better = self.sale("30", applies_to=BOTH, name="Better Sale")
        self.assertEqual(self.work().before_tax, D("248.50"))
        self.assertEqual(self.work(sent=str(promotion.pk)).before_tax, D("284.00"))
        self.assertEqual(self.work(sent=str(better.pk)).before_tax, D("248.50"))

    def test_the_form_shows_the_regular_and_the_sale_price(self):
        self.sale(applies_to=GIFT_CARDS)
        page = self.client.post(reverse("gift-card-sell"), {"part": "1", "kind": "full_service", "vehicle_by": "type", "vehicle_class": self.crossover.pk,
                                                            "size": "2", "service": self.full_detail.pk, "condition_level": "1"})
        for shown in ("Regular price </span>$355.00</s>", "Invented Sale", "Sale price </span>$284.00", "$311.69"):
            self.assertContains(page, shown)

    def test_one_that_doesnt_cover_the_service_isnt_given(self):
        self.sale(services=[self.monthly], applies_to=BOTH)
        self.assertEqual(self.work().before_tax, D("355.00"))

    def test_cash_value_never_gets_one(self):
        self.sale(applies_to=BOTH)
        sale = gift_cards.start_sale(buyer=self.customer, amount=D("355.00"))
        self.assertEqual((sale.amount, sale.promotions.count()), (D("355.00"), 0))

    def test_an_unpaid_sale_keeps_its_price_after_the_promotion_ends_or_changes(self):
        promotion = self.sale(applies_to=GIFT_CARDS)
        sale = self.start()
        promotion.value, promotion.ends_on = D("5"), self.today - datetime.timedelta(days=1)
        promotion.starts_on = promotion.ends_on
        promotion.save()
        card = gift_cards.pay_sale(sale, method=CASH, user=self.owner_user)
        self.assertEqual((card.amount, card.before_tax), (D("311.69"), D("284.00")))

    def test_one_made_before_this_change_is_for_new_bookings(self):
        with connection.cursor() as cursor:
            # As a row from before the column existed: the database fills it in.
            cursor.execute("SELECT column_default FROM information_schema.columns WHERE table_name = %s AND column_name = 'applies_to'",
                           [Promotion._meta.db_table])
            self.assertIn("bookings", cursor.fetchone()[0])
        promotion = self.sale()
        self.assertEqual(promotion.applies_to, BOOKINGS)
        self.assertEqual(offers.active_at(applies_to=offers.GIFT_CARDS), [])

    def test_the_old_adjustments_command_refuses_one_for_gift_cards_only(self):
        self.sale(applies_to=GIFT_CARDS, name="Card Sale")
        with self.assertRaisesMessage(CommandError, "gift cards only"):
            call_command("adjustments_to_promotion", "sale", "--promotion", "Card Sale")

    def test_the_screens_pick_and_show_it(self):
        page = self.client.get(reverse("promotion-new")).content.decode()
        self.assertRegex(page, r'name="applies_to"[^>]*value="bookings"[^>]*checked')
        self.assertLess(page.index("Applies to"), page.index("Services</legend>"))
        self.sale(applies_to=GIFT_CARDS)
        self.assertContains(self.client.get(reverse("promotions")), "· Gift cards ·")


class PayTests(WorkTestCase):
    def test_every_method_makes_the_card(self):
        for method in gift_cards.SALE_METHODS:
            with self.subTest(method=method):
                sale = self.start()
                response = self.client.post(reverse("gift-card-sale-record", args=[sale.pk]), {"method": method.value, "received": "389.61", "reference": "Note 5"})
                sale.refresh_from_db()
                self.assertRedirects(response, reverse("gift-card", args=[sale.gift_card_id]))
                self.assertEqual((sale.gift_card.sale_method, sale.gift_card.amount, sale.gift_card.sale_reference), (method, D("389.61"), "Note 5"))

    def test_a_helper_takes_no_check(self):
        sale = self.start()
        self.client.force_login(self.helper_user)
        self.assertEqual(self.client.post(reverse("gift-card-sale-record", args=[sale.pk]), {"method": "check", "received": "389.61"}).status_code, 400)
        self.assertFalse(GiftCard.objects.exists())

    def test_an_unpaid_sale_is_in_no_total_and_cant_be_used(self):
        before = (gift_cards.totals(), list(gift_cards.cards("active")), list(gift_cards.cards("all")))
        sale = self.start()
        self.assertEqual((gift_cards.totals(), list(gift_cards.cards("active")), list(gift_cards.cards("all"))), before)
        self.assertFalse(GiftCard.objects.exists())
        page = self.client.get(reverse("gift-cards"))
        self.assertContains(page, "Unpaid sales")
        self.assertContains(page, reverse("gift-card-sale", args=[sale.pk]))
        link = payments.pay_link(sale)
        self.assertIsNone(gift_cards.find(link.code))
        self.assertEqual(self.public.get(f"/receipt/{link.code}").status_code, 404)

    def test_the_pay_link_makes_the_card_once_however_often_the_webhook_comes(self):
        sale = self.start()
        link = payments.pay_link(sale)
        self.assertIn("checkout.stripe.com", self.public.get(f"/pay/{link.code}")["Location"])
        params = self.stripe.sessions()[-1]
        self.assertEqual(params["line_items"][0]["price_data"]["unit_amount"], 38961)
        data, _ = self.paid_link(link.code, "389.61")
        post_event(self.public, data)
        post_event(self.public, {**data, "id": "evt_another"})
        card = GiftCard.objects.get()
        self.assertEqual((card.amount, card.sale_method, StripeCharge.objects.get().gift_card), (D("389.61"), PaymentMethod.CARD, card))
        self.assertFalse(Payment.objects.exists())
        page = self.public.get(f"/pay/{link.code}", follow=True)
        for shown in ("Full Detail gift card", "$389.61", "Paid in full"):
            self.assertContains(page, shown)
        self.assertNotContains(page, card.code)
        self.assertNotContains(page, card.code[3:7])

    def test_a_link_paid_after_cash_goes_to_the_unmatched_payments(self):
        sale = self.start()
        code = payments.pay_link(sale).code
        gift_cards.pay_sale(sale, method=CASH, user=self.owner_user)
        _, charge_id = self.paid_link(code, "389.61")
        self.assertEqual(GiftCard.objects.count(), 1)
        self.assertIn(charge_id, [found.charge_id for found in payments.open_charges()])

    def test_a_deleted_sales_link_is_closed(self):
        sale = self.start()
        code = payments.pay_link(sale).code
        queued = Message.objects.create(customer=self.other_customer, gift_card_sale=sale, direction=Message.Direction.OUTBOUND, kind=Message.Kind.PAYMENT_LINK,
                                        phone="4235550122", body="Dixie Detail: a link.", status=Message.Status.QUEUED)
        self.client.post(reverse("gift-card-sale-delete", args=[sale.pk]))
        self.assertFalse(GiftCardSale.objects.exists())
        self.assertEqual(self.public.get(f"/pay/{code}").status_code, 404)
        queued.refresh_from_db()
        self.assertNotEqual(queued.status, Message.Status.QUEUED)
        # Paid on Stripe's page just before: listed unmatched.
        self.paid_link(code, "389.61")
        self.assertFalse(GiftCard.objects.exists())
        self.assertEqual(len(payments.open_charges()), 1)

    def test_a_paid_sale_isnt_deleted(self):
        sale = self.start()
        gift_cards.pay_sale(sale, method=CASH, user=self.owner_user)
        with self.assertRaisesMessage(PaymentError, "already paid for"):
            gift_cards.delete_sale(sale)
        with self.assertRaisesMessage(PaymentError, "already paid for"):
            gift_cards.pay_sale(sale, method=CASH, user=self.owner_user)

    def test_a_link_is_for_a_job_or_a_sale_never_both_or_neither(self):
        sale, job = self.start(), self.book()
        for fields in ({}, {"appointment": job, "gift_card_sale": gift_cards.start_sale(buyer=self.customer, amount=D("50"))}):
            with self.subTest(fields=fields), self.assertRaises(IntegrityError), transaction.atomic():
                PayLink.objects.filter(gift_card_sale=fields.get("gift_card_sale")).delete()
                PayLink.objects.create(code=f"made{len(fields)}", **fields)
        self.assertEqual(payments.pay_link(sale).gift_card_sale, sale)

    def test_a_jobs_link_still_pays_the_job(self):
        job = self.book()
        code = payments.pay_link(job).code
        self.assertIn("checkout.stripe.com", self.public.get(f"/pay/{code}")["Location"])
        self.paid_link(code, payments.balance(job))
        self.assertIsNotNone(self.fresh(job).paid_at)
        self.assertFalse(GiftCard.objects.exists())

    def test_text_link_needs_consent(self):
        sale = self.start()
        self.assertContains(self.client.get(reverse("gift-card-sale", args=[sale.pk])), "No text consent")
        self.client.post(reverse("gift-card-sale-text-link", args=[sale.pk]))
        self.assertFalse(Message.objects.exists())
        self.assertContains(self.client.get(reverse("gift-card-sale", args=[sale.pk])), payments.pay_url(payments.pay_link(sale)))
        Consent.objects.create(customer=self.other_customer, kind=Consent.Kind.APPOINTMENT, granted=True, phone="4235550122", source=Consent.Source.PHONE)
        self.client.post(reverse("gift-card-sale-text-link", args=[sale.pk]))
        message = Message.objects.get()
        self.assertEqual((message.gift_card_sale, message.customer, message.kind), (sale, self.other_customer, Message.Kind.PAYMENT_LINK))
        self.assertIn(payments.pay_link(sale).code, message.body)

    @override_settings(PAYMENTS_LIVE=True)
    def test_tap_to_pay_offers_the_amount_or_more_with_the_rest_a_tip(self):
        for taken, tip in (("389.61", "0.00"), ("400.00", "10.39")):
            with self.subTest(taken=taken):
                sale = self.start()
                self.client.post(reverse("gift-card-sale-tap-to-pay", args=[sale.pk]))
                self.tapped("389.60")
                offered = reverse("gift-card-sale-offer", args=[sale.pk])
                self.assertNotContains(self.client.get(offered), "Match")
                stored = self.tapped(taken)
                self.assertContains(self.client.get(offered), f"${taken}")
                self.assertContains(self.client.get(offered), "$10.39 over is a tip", count=1 if tip != "0.00" else 0)
                self.client.post(reverse("gift-card-sale-match", args=[sale.pk, stored.pk]))
                stored.refresh_from_db()
                self.assertEqual((stored.gift_card.amount, stored.gift_card.sale_tip, stored.gift_card.sale), (D("389.61"), D(tip), sale))
                self.assertFalse(CardWait.objects.filter(ended_at__isnull=True).exists())

    def test_more_received_by_hand_is_a_tip_and_never_on_the_card(self):
        before = gift_cards.totals()
        sale = gift_cards.start_sale(buyer=self.other_customer, amount=D("50.00"), user=self.owner_user)
        split = reverse("gift-card-sale-split", args=[sale.pk])
        for typed, shown in (("50", "$50.00 for the card"), ("60", "$50.00 for the card, $10.00 tip"), ("45", "$5.00 short of the card's $50.00"), ("x", "$50.00 short")):
            self.assertIn(shown, self.client.get(split, {"received": typed}).content.decode())
        self.assertContains(self.client.get(reverse("gift-card-sale", args=[sale.pk])), 'value="50.00"')
        record = reverse("gift-card-sale-record", args=[sale.pk])
        for refused in ("49.99", "", "-1"):
            self.assertEqual(self.client.post(record, {"method": "venmo", "received": refused}).status_code, 400)
        self.assertFalse(GiftCard.objects.exists())
        page = self.client.post(record, {"method": "venmo", "received": "60.00"}, follow=True)
        card = GiftCard.objects.get()
        self.assertEqual((card.amount, card.sale_tip, card.balance, card.sale_received), (D("50.00"), D("10.00"), D("50.00"), D("60.00")))
        self.assertContains(page, "$60.00 with a $10.00 tip")
        after = gift_cards.totals()
        self.assertEqual((after.sold - before.sold, after.outstanding - before.outstanding), (D("50.00"), D("50.00")))
        self.assertContains(self.public.get(f"/pay/{payments.pay_link(sale).code}", follow=True), "<td>Tip</td><td>$10.00</td>", html=True)
        gift_cards.void(card, self.owner_user, "Invented")
        card.refresh_from_db()
        self.assertEqual(card.void_balance, D("50.00"))

    def test_the_qr_code(self):
        self.assertContains(self.client.get(reverse("gift-card-sale-qr", args=[self.start().pk])), "$389.61")


class UseTests(WorkTestCase):
    def assertCovered(self, job, card, before_tax="356.62", tax="32.99", rest="0.00"):
        bill = self.bill(job)
        card.refresh_from_db()
        cover = GiftCardCover.objects.get(appointment=job, released_at__isnull=True)
        self.assertEqual((cover.before_tax, cover.sales_tax, card.balance), (D(before_tax), D(tax), D("0.00")))
        self.assertEqual(sum(line.amount for line in self.fresh(job).lines.filter(covered=True)), cover.before_tax)
        self.assertEqual(cover.before_tax + cover.sales_tax, card.amount)
        self.assertEqual(bill.balance, D(rest))
        self.assertEqual(bill.total, bill.before_tax + bill.tax)
        return cover

    def test_the_owners_example_to_the_cent(self):
        card = self.full()
        self.assertEqual(card.amount, D("389.61"))
        job = self.job_at(self.near)
        self.use(job, card)
        self.assertCovered(job, card)
        bill = self.bill(job)
        self.assertEqual((bill.before_tax, bill.tax, bill.total), (D("356.62"), D("32.99"), D("389.61")))
        self.assertIsNotNone(job.paid_at)
        page = self.client.get(reverse("appointment-payments", args=[job.pk]))
        self.assertContains(page, "$32.99")

    def test_a_price_raised_or_lowered_since(self):
        for amount in ("425.00", "300.00"):
            with self.subTest(amount=amount), transaction.atomic():
                card = self.full()
                self.price(self.full_detail, amount)
                job = self.job_at(self.near)
                self.assertEqual(job.total_before_tax, D(amount))
                self.use(job, card)
                self.assertCovered(job, card)
                transaction.set_rollback(True)

    def test_a_card_sold_on_sale_used_after_the_sale(self):
        with self.at(self.today):
            promotion = self.sale(applies_to=GIFT_CARDS)
            card = self.full()
        Promotion.objects.filter(pk=promotion.pk).update(starts_on=self.today - datetime.timedelta(days=9), ends_on=self.today - datetime.timedelta(days=8))
        self.assertEqual(card.amount, D("311.69"))
        job = self.job_at(self.near)
        self.use(job, card)
        self.assertCovered(job, card, "285.30", "26.39")

    def test_a_job_booked_with_a_promotion(self):
        card = self.full()
        self.sale()
        job = self.job_at(self.near)
        self.assertEqual(job.total_before_tax, D("284.00"))
        before = self.shape(job)
        payment = self.use(job, card)
        self.assertCovered(job, card)
        self.assertFalse(job.lines.filter(kind=Kind.PROMOTION).exists())
        payments.remove(payment, self.owner_user)
        self.assertEqual(self.shape(job), before)

    def test_a_customers_own_pricing_comes_off_the_covered_lines(self):
        card = self.full()
        self.rule("percent_off", "10", [self.full_detail])
        job = self.job_at(self.near, customer=self.customer, vehicle=self.vehicle)
        self.assertEqual(job.total_before_tax, D("319.50"))
        self.use(job, card)
        self.assertCovered(job, card)

    def test_a_job_with_no_sales_tax(self):
        card = self.full()
        job = self.job_at(self.georgia)
        self.use(job, card)
        self.assertCovered(job, card, "389.61", "0.00")

    def test_an_address_with_no_known_rate_is_verified_first(self):
        card = self.full()
        unknown = Address.objects.create(customer=self.customer, line1="3 Sample Rd", city="Sampleton", state="TN", zip_code="37000")
        job = self.job_at(unknown)
        before = self.shape(job)
        with self.assertRaisesMessage(PaymentError, "Verify the address first"):
            self.use(job, card)
        self.assertEqual((self.shape(job), Payment.objects.count()), (before, 0))

    def test_an_extra_add_on_and_a_higher_condition_are_paid_another_way(self):
        card = self.full()
        carpet = self.standard(PricebookVersion.current(), self.carpet)
        higher = CONDITION_2
        job = self.job_at(self.near, level=2, add_ons=[self.carpet])
        self.use(job, card)
        bill = self.bill(job)
        self.assertEqual(bill.before_tax, D("356.62") + carpet + higher)
        self.assertEqual(sorted(job.lines.filter(covered=False).values_list("amount", flat=True)), sorted([carpet, higher]))
        self.assertCovered(job, card, rest=str(bill.total - D("389.61")))
        self.assertIsNone(job.paid_at)
        payments.record(job, CASH, payments.balance(job), user=self.owner_user)
        self.assertIsNotNone(self.fresh(job).paid_at)

    def test_the_cards_own_condition_and_add_ons_are_covered(self):
        card = self.full(level=2, add_ons=[self.carpet])
        job = self.job_at(self.address, level=2, add_ons=[self.carpet])
        self.use(job, card)
        self.assertEqual((self.bill(job).balance, job.lines.filter(covered=False).count()), (D("0.00"), 0))
        # Used where it was sold, at the same prices, nothing moves.
        self.assertEqual(self.bill(job).before_tax, card.before_tax)

    def test_reprice_leaves_the_covered_lines_alone(self):
        card = self.full()
        job = self.job_at(self.near)
        payment = self.use(job, card)
        covered = [row for row in self.shape(job) if row[3]]
        inputs = booking.inputs_from_appointment(self.fresh(job))
        inputs.add_ons = [self.carpet]
        booking.reprice(self.fresh(job), inputs, "An added carpet")
        carpet = self.standard(PricebookVersion.current(), self.carpet)
        self.assertEqual([row for row in self.shape(job) if row[3]], covered)
        self.assertEqual(self.bill(job).before_tax, D("356.62") + carpet)
        payments.remove(payment, self.owner_user)
        self.assertEqual(self.bill(job).before_tax, D("355.00") + carpet)
        self.assertContains(self.client.get(reverse("appointment-reprice", args=[job.pk])), "Reprice")

    def test_reprice_to_a_higher_condition_charges_only_what_is_over_the_card(self):
        card = self.full()
        job = self.job_at(self.near)
        self.use(job, card)
        inputs = booking.inputs_from_appointment(self.fresh(job))
        inputs.condition_level = 2
        booking.reprice(self.fresh(job), inputs, "Invented sand")
        self.assertEqual(self.bill(job).before_tax, D("356.62") + CONDITION_2)
        self.assertCovered(job, card, rest=str(self.bill(job).total - D("389.61")))

    def test_what_the_card_covers_cant_be_changed_until_its_payment_is_off(self):
        card = self.full(add_ons=[self.carpet])
        job = self.job_at(self.near, add_ons=[self.carpet])
        self.use(job, card)
        for change in ({"add_ons": []}, {"service": self.interior}):
            with self.subTest(change=change):
                inputs = booking.inputs_from_appointment(self.fresh(job))
                for name, value in change.items():
                    setattr(inputs, name, value)
                with self.assertRaisesMessage(PricingError, "Take its payment off first"):
                    booking.reprice(self.fresh(job), inputs, "Invented")

    def test_a_different_vehicle_or_service_as_dollars(self):
        small = VehicleClass.objects.exclude(pk=self.crossover.pk).filter(size_variants__isnull=False).first()
        cards = {"service": self.full(service=self.interior),
                 "vehicle": self.full(vehicle_class=small, size=SizeVariant.objects.filter(vehicle_class=small).first())}
        for what, card in cards.items():
            with self.subTest(what=what), transaction.atomic():
                job = self.job_at(self.near)
                before, amount = self.shape(job), card.amount
                with self.assertRaises(gift_cards.DoesNotMatch):
                    self.use(job, card)
                self.assertFalse(Payment.objects.exists())
                owed = payments.balance(job)
                self.use(job, card, how=gift_cards.DOLLARS)
                self.assertEqual(self.shape(job), before)
                self.assertEqual((card.balance, payments.balance(job)), (amount - min(amount, owed), owed - min(amount, owed)))
                transaction.set_rollback(True)

    def test_dollars_left_over_stay_on_the_card(self):
        card = self.full()
        job = self.job_at(self.near, service=self.interior)
        owed = payments.balance(job)
        self.assertLess(owed, card.amount)
        self.use(job, card, how=gift_cards.DOLLARS)
        self.assertEqual(card.balance, D("389.61") - owed)
        # Partly used, it is dollars from then on, even on a job that matches.
        other = self.job_at(self.near, hour=13)
        self.use(other, card)
        self.assertEqual((card.balance, GiftCardCover.objects.count()), (D("0.00"), 0))

    def test_cover_it_anyway_is_for_managers_with_a_reason_in_the_log(self):
        card = self.full()
        job = self.job_at(self.near, service=self.interior)
        with self.assertRaisesMessage(PaymentError, "Only a manager"):
            self.use(job, card, how=gift_cards.ANYWAY, reason="Invented", user=self.helper_user)
        with self.assertRaisesMessage(PaymentError, "Give the reason"):
            self.use(job, card, how=gift_cards.ANYWAY, reason=" ")
        self.use(job, card, how=gift_cards.ANYWAY, reason="An invented mix-up")
        self.assertCovered(job, card)
        said = " ".join(entry.history_change_reason or "" for entry in job.history.all())
        self.assertIn("An invented mix-up", said)
        self.assertNotIn(card.code, said)

    def test_a_class_retired_since(self):
        card = self.full()
        job = self.job_at(self.near)
        for name in ("is_active", "active"):
            if name in {field.name for field in VehicleClass._meta.get_fields()}:
                VehicleClass.objects.filter(pk=self.crossover.pk).update(**{name: False})
        draft = PricebookVersion.new_draft()
        Price.objects.filter(version=draft, vehicle_class=self.crossover).delete()
        draft.publish(self.today)
        self.use(job, card)
        self.assertCovered(job, card)

    def test_an_earlier_payment_that_leaves_too_little_changes_nothing(self):
        card = self.full()
        job = self.job_at(self.near)
        payments.record(job, CASH, D("50.00"), user=self.owner_user)
        before = self.shape(job)
        with self.assertRaisesMessage(PaymentError, "is left to pay, less than the card's $389.61"):
            self.use(job, card)
        card.refresh_from_db()
        self.assertEqual((self.shape(job), card.balance, Payment.objects.count()), (before, D("389.61"), 1))
        self.assertFalse(GiftCardCover.objects.exists())

    def test_an_earlier_payment_for_the_rest_is_fine(self):
        card = self.full()
        job = self.job_at(self.near, add_ons=[self.carpet])
        payments.record(job, CASH, D("20.00"), user=self.owner_user)
        self.use(job, card)
        self.assertEqual(self.bill(job).balance, self.bill(job).total - D("409.61"))

    def test_the_code_works_once_until_its_payment_comes_off(self):
        card = self.full()
        job, other = self.job_at(self.near), self.job_at(self.near, hour=13)
        before = self.shape(job)
        payment = self.use(job, card)
        for again in (job, other):
            with self.assertRaises(PaymentError):
                self.use(again, card)
        payments.remove(payment, self.owner_user)
        card.refresh_from_db()
        self.assertEqual((self.shape(job), card.balance, self.fresh(job).paid_at), (before, D("389.61"), None))
        self.use(other, card)
        self.assertCovered(other, card)

    def test_a_refund_is_the_whole_card_and_puts_the_lines_back(self):
        card = self.full()
        job = self.job_at(self.near)
        before = self.shape(job)
        payment = self.use(job, card)
        with self.assertRaises(PaymentError):
            payments.refund_by_hand(payment, D("100.00"), "Invented", self.owner_user)
        refund = payments.refund_by_hand(payment, D("389.61"), "Invented", self.owner_user)
        card.refresh_from_db()
        self.assertEqual((refund.tax_refunded, card.balance), (D("32.99"), D("389.61")))
        self.assertEqual((self.shape(job), payments.balance(self.fresh(job))), (before, D("355.00") + D("32.84")))
        with self.assertRaises(PaymentError):
            payments.refund_by_hand(payment, D("389.61"), "Again", self.owner_user)
        self.use(job, card)
        self.assertCovered(job, card)

    def test_a_card_from_before_this_change_is_cash_value(self):
        card = self.cash_card("100.00")
        self.assertEqual((card.kind, card.service), (GiftCard.Kind.CASH_VALUE, None))
        job = self.job_at(self.near)
        before = self.shape(job)
        self.use(job, card, amount=D("60.00"))
        self.assertEqual((self.shape(job), card.balance), (before, D("40.00")))

    def test_the_exports_figures_balance(self):
        """Per bookkeeping-gnucash.md: the card's liability, the income and
        the sales tax come to what was sold, and the rest is paid in cash."""
        card = self.full()
        job = self.job_at(self.near, add_ons=[self.carpet])
        self.use(job, card)
        cash = payments.record(job, CASH, payments.balance(job), user=self.owner_user)
        bill, cover = self.bill(job), covers.active_cover(self.fresh(job))
        cash_tax = payments.tax_in(cash, cash.amount)
        self.assertEqual(cover.before_tax + cover.sales_tax, card.amount)
        self.assertEqual(payments.tax_in(cover.payment, card.amount), cover.sales_tax)
        self.assertEqual(cover.sales_tax + cash_tax, bill.tax)
        self.assertEqual(cover.before_tax + cash.amount - cash_tax, bill.before_tax)
        self.assertEqual(gift_cards.totals().outstanding, D("0.00"))

    def test_moving_to_another_rate_keeps_the_cards_amount(self):
        card = self.full()
        job = self.job_at(self.near)
        self.use(job, card)
        job.service_address = self.address
        job.save()
        payments.resplit(job, "Moved", self.owner_user)
        self.assertCovered(job, card, "355.00", "34.61")

    def test_the_screen_shows_the_card_beside_the_job_then_covers_it(self):
        card = self.full(add_ons=[self.carpet])
        job = self.job_at(self.near)
        url = reverse("payment-gift-card", args=[job.pk])
        page = self.client.post(url, {"code": card.code, "check": "1"})
        for shown in ("Full Detail", "Not on this job: Carpet Extraction.", "Covers the whole job."):
            self.assertContains(page, shown)
        self.assertNotIn(card.code, url)
        self.client.post(url, {"code": card.code, "apply": "yes"})
        self.assertIsNotNone(self.fresh(job).paid_at)

    def test_the_screen_offers_both_ways_when_it_doesnt_match(self):
        card, job = self.full(), self.job_at(self.near, service=self.interior)
        url = reverse("payment-gift-card", args=[job.pk])
        page = self.client.post(url, {"code": card.code, "check": "1"})
        self.assertContains(page, "Dollar value")
        self.assertContains(page, "Cover it anyway")
        self.assertEqual(self.client.post(url, {"code": card.code, "apply": "yes", "how": "anyway"}).status_code, 400)
        self.client.force_login(self.helper_user)
        self.assertNotContains(self.client.post(url, {"code": card.code, "check": "1"}), "Cover it anyway")
        self.client.post(url, {"code": card.code, "apply": "yes", "how": "anyway", "reason": "Invented"})
        self.assertFalse(Payment.objects.exists())

    def test_a_completed_job(self):
        card, job = self.full(), self.job_at(self.near)
        Appointment.objects.filter(pk=job.pk).update(status=Appointment.Status.COMPLETED)
        self.use(self.fresh(job), card)
        self.assertCovered(job, card)


class AtOnceTests(TransactionTestCase):
    """The same code on two jobs at the same moment, on two connections."""

    def test_the_code_is_used_on_one_job_only(self):
        WorkTestCase.setUpTestData.__func__(WorkTestCase)
        fields = {name: getattr(WorkTestCase, name) for name in ("near", "full_detail", "crossover", "two_rows", "customer", "vehicle", "owner_user", "other_customer")}
        work = gift_cards.price_work(fields["full_detail"], fields["crossover"], fields["two_rows"], 1)
        card = gift_cards.pay_sale(gift_cards.start_sale(buyer=fields["other_customer"], work=work), method=CASH, user=fields["owner_user"])
        jobs = [booking.book(fields["customer"], fields["vehicle"], local(open_day(14), hour),
                             booking.JobInputs(fields["full_detail"], fields["crossover"], fields["two_rows"], 1), address=fields["near"]) for hour in (8, 13)]
        results, ready = [], threading.Barrier(2)

        def spend(job):
            try:
                ready.wait(10)
                gift_cards.use(job, card.code, user=fields["owner_user"])
                results.append("used")
            except PaymentError:
                results.append("refused")
            finally:
                connection.close()

        threads = [threading.Thread(target=spend, args=(job,)) for job in jobs]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        self.assertEqual(sorted(results), ["refused", "used"])
        self.assertEqual((Payment.objects.count(), GiftCardCover.objects.count()), (1, 1))
