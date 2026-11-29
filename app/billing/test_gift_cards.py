"""Gift cards (decisions 0054 and 0146), with Stripe faked: the code, the
sale (no sales tax, the buyer, Tap to Pay), partial use and use across jobs,
a used-up card, a wrong code, refunds back onto a card, the void, and the
totals. Every name, number, code and amount is made up."""

import re
from decimal import Decimal

from django.urls import reverse

from customers.models import Consent, Customer
from messaging.models import Message

from . import gift_cards, payments
from .methods import PaymentMethod
from .models import GiftCard, Payment, StripeCharge
from .payments import CODE_ALPHABET, PaymentError
from .test_payments import LIVE, PaymentsTestCase, cents
from .testing import charge, event, post_event

CODE = re.compile(rf"^DD-[{CODE_ALPHABET}]{{4}}-[{CODE_ALPHABET}]{{4}}$")


class GiftCardsTestCase(PaymentsTestCase):
    def sell(self, amount="100.00", method=PaymentMethod.CASH, **fields):
        fields.setdefault("buyer", self.customer)
        return gift_cards.sell(amount=Decimal(amount), method=method, user=self.owner_user, **fields)

    def fresh_card(self, card):
        return GiftCard.objects.get(pk=card.pk)


class CodeTests(GiftCardsTestCase):
    def test_a_code_is_readable_and_has_no_look_alike_characters(self):
        codes = {gift_cards.new_code() for _ in range(200)}
        self.assertEqual(len(codes), 200)
        for code in codes:
            self.assertRegex(code, CODE)
            self.assertFalse(set(code[3:].replace("-", "")) & set("0O1ILU"))

    def test_a_code_is_found_however_it_is_typed(self):
        card = self.sell()
        bare = card.code.replace("-", "")[2:]
        for typed in (card.code, card.code.lower(), f" {bare[:4]} {bare[4:]} ", bare, f"dd{bare}"):
            self.assertEqual(gift_cards.find(typed), card, typed)

    def test_a_wrong_code_finds_nothing(self):
        card = self.sell()
        other = "".join("2" if ch != "2" else "3" for ch in card.code.replace("-", "")[2:])
        for typed in ("", "DD-", "DD-2222", f"DD-{other[:4]}-{other[4:]}", card.code + "X"):
            self.assertIsNone(gift_cards.find(typed), typed)


class SaleTests(GiftCardsTestCase):
    def test_a_sale_is_the_whole_amount_with_no_sales_tax_and_no_text(self):
        card = self.sell("150.00", recipient_name="Sam Sample", reference="Note 12")
        self.assertRegex(card.code, CODE)
        self.assertEqual((card.amount, card.balance, card.sale_method), (Decimal("150.00"), Decimal("150.00"), PaymentMethod.CASH))
        self.assertEqual((card.buyer, card.recipient_name, card.sold_by, card.sale_reference),
                         (self.customer, "Sam Sample", self.owner_user, "Note 12"))
        # The sale is not a job: no payment, no tax, no text to anyone.
        self.assertFalse(Payment.objects.exists())
        self.assertFalse(Message.objects.exists())
        self.assertEqual(card.history.first().history_change_reason, "Sold")

    def test_the_buyer_by_name_and_phone_is_the_customer_on_record_or_a_new_one(self):
        found, made = gift_cards.buyer_for(first_name="Pat", mobile=self.customer.mobile)
        self.assertEqual((found, made), (self.customer, False))
        new, made = gift_cards.buyer_for(first_name="Robin", last_name="Sample", mobile="4235550188")
        self.assertTrue(made)
        self.assertEqual((new.first_name, new.mobile), ("Robin", "4235550188"))
        # Buying a card records no text consent.
        self.assertFalse(Consent.objects.filter(customer=new).exists())
        with self.assertRaisesMessage(PaymentError, "first name and mobile"):
            gift_cards.buyer_for(first_name="Robin", mobile="")

    def test_check_is_the_owners_only_and_a_trade_or_gift_card_isnt_taken(self):
        with self.assertRaisesMessage(PaymentError, "Only the owner"):
            gift_cards.sell(amount=Decimal("50.00"), buyer=self.customer, method=PaymentMethod.CHECK, user=self.helper_user)
        self.sell("50.00", method=PaymentMethod.CHECK)
        for method in (PaymentMethod.TRADE, PaymentMethod.GIFT_CARD, PaymentMethod.CARD):
            with self.assertRaisesMessage(PaymentError, "sold for money"):
                self.sell("50.00", method=method)

    def test_the_amount_has_limits(self):
        for amount in ("0.00", "4.99", "2000.01"):
            with self.assertRaisesMessage(PaymentError, "A gift card is from"):
                self.sell(amount)

    def test_a_tap_to_pay_sale_takes_a_stripe_payment_of_the_same_amount_with_its_fee(self):
        stored = self.tap_to_pay(Decimal("100.00"))
        with self.assertRaisesMessage(PaymentError, "the same amount"):
            gift_cards.sell(amount=Decimal("90.00"), buyer=self.customer, charge=stored, user=self.owner_user)
        card = gift_cards.sell(amount=Decimal("100.00"), buyer=self.customer, charge=stored, user=self.owner_user)
        stored.refresh_from_db()
        self.assertEqual(stored.gift_card, card)
        self.assertEqual((card.sale_method, card.sale_reference, card.processor_fee, card.net_amount),
                         (PaymentMethod.CARD, stored.charge_id, stored.fee, stored.net))
        # It is no longer unmatched, offered to a job, or for another card.
        self.assertNotIn(stored, payments.open_charges())
        with self.assertRaisesMessage(PaymentError, "already on a job or a gift card"):
            gift_cards.sell(amount=Decimal("100.00"), buyer=self.customer, charge=stored, user=self.owner_user)
        with self.assertRaisesMessage(PaymentError, "paid for a gift card"):
            payments.record_charge_on(self.job, stored, user=self.owner_user)

    def test_a_fee_stripe_settles_later_fills_in_the_card(self):
        made = charge(cents(Decimal("60.00")), settled=False)
        post_event(self.public, event("charge.succeeded", made))
        stored = StripeCharge.objects.get(charge_id=made["id"])
        card = gift_cards.sell(amount=Decimal("60.00"), buyer=self.customer, charge=stored, user=self.owner_user)
        self.assertIsNone(card.processor_fee)
        settled = {**made, "balance_transaction": {"id": "txn_fake_gc", "fee": 204, "net": 5796}}
        post_event(self.public, event("charge.updated", settled))
        card = self.fresh_card(card)
        self.assertEqual((card.processor_fee, card.net_amount), (Decimal("2.04"), Decimal("57.96")))

    def test_the_sell_screen_sells_to_a_new_buyer_and_shows_the_card(self):
        response = self.client.post(reverse("gift-card-sell"), {
            "amount": "75.00", "first_name": "Robin", "last_name": "Sample", "mobile": "(423) 555-0177",
            "recipient_name": "Sam Sample", "paid_by": "venmo", "reference": "Venmo note"})
        card = GiftCard.objects.get()
        self.assertRedirects(response, reverse("gift-card", args=[card.pk]))
        self.assertEqual((card.buyer.first_name, card.buyer.mobile, card.sale_method), ("Robin", "4235550177", PaymentMethod.VENMO))
        page = self.client.get(reverse("gift-card", args=[card.pk])).content.decode()
        for shown in (card.code, "$75.00", "For Sam Sample", "(423) 380-9120", "dixiedetail.com", "Copy code", "Print"):
            self.assertIn(shown, page)
        self.assertFalse(Message.objects.exists())

    def test_the_sell_screen_from_a_customers_page_and_by_tap_to_pay(self):
        stored = self.tap_to_pay(Decimal("80.00"))
        page = self.client.get(reverse("gift-card-sell"), {"buyer": self.customer.pk, "charge": stored.pk})
        self.assertContains(page, "Bought by <strong>Pat Example</strong>")
        self.assertContains(page, "Tap to Pay: $80.00")
        response = self.client.post(f"{reverse('gift-card-sell')}?buyer={self.customer.pk}",
                                    {"amount": "80.00", "buyer": self.customer.pk, "paid_by": f"stripe:{stored.pk}"})
        card = GiftCard.objects.get()
        self.assertRedirects(response, reverse("gift-card", args=[card.pk]))
        self.assertEqual((card.buyer, card.sale_reference), (self.customer, stored.charge_id))
        self.assertContains(self.client.get(reverse("customer", args=[self.customer.pk])), card.code)

    def test_a_helper_isnt_offered_check(self):
        self.client.force_login(self.helper_user)
        page = self.client.get(reverse("gift-card-sell"))
        self.assertNotContains(page, 'value="check"')
        self.assertNotContains(page, 'value="trade"')


class RedeemTests(GiftCardsTestCase):
    def test_a_card_smaller_than_the_bill_pays_part_and_the_rest_is_paid_another_way(self):
        owed = self.owed()
        card = self.sell("100.00")
        payment = gift_cards.redeem(self.job, card, user=self.owner_user)
        self.assertEqual((payment.method, payment.amount, payment.tip, payment.gift_card, payment.reference),
                         (PaymentMethod.GIFT_CARD, Decimal("100.00"), Decimal("0.00"), card, card.code))
        self.assertEqual(self.fresh_card(card).balance, Decimal("0.00"))
        self.assertEqual(self.owed(), owed - Decimal("100.00"))
        self.assertIsNone(self.fresh().paid_at)
        payments.record(self.job, PaymentMethod.CASH, self.owed(), user=self.owner_user)
        self.assertIsNotNone(self.fresh().paid_at)

    def test_part_of_a_card_pays_a_job_and_the_rest_spans_the_next(self):
        owed = self.owed()
        card = self.sell(str(owed + Decimal("50.00")))
        gift_cards.redeem(self.job, card, user=self.owner_user)
        self.assertIsNotNone(self.fresh().paid_at)
        self.assertEqual(self.fresh_card(card).balance, Decimal("50.00"))
        second = self.book(13)
        payment = gift_cards.redeem(second, card, user=self.owner_user)
        self.assertEqual(payment.amount, Decimal("50.00"))
        self.assertEqual(self.owed(second), owed - Decimal("50.00"))
        self.assertEqual([entry.kind for entry in gift_cards.history(self.fresh_card(card))], ["sold", "used", "used"])
        self.assertEqual(gift_cards.history(self.fresh_card(card))[-1].after, Decimal("0.00"))

    def test_less_than_the_most_can_be_taken(self):
        card = self.sell("100.00")
        gift_cards.redeem(self.job, card, Decimal("40.00"), user=self.owner_user)
        self.assertEqual(self.fresh_card(card).balance, Decimal("60.00"))
        with self.assertRaisesMessage(PaymentError, "The most the card can pay here is $60.00"):
            gift_cards.redeem(self.job, card, Decimal("60.01"), user=self.owner_user)

    def test_a_used_up_card_pays_nothing(self):
        card = self.sell("50.00")
        gift_cards.redeem(self.job, card, user=self.owner_user)
        with self.assertRaisesMessage(PaymentError, "used up"):
            gift_cards.redeem(self.job, card, user=self.owner_user)
        page = self.client.post(reverse("payment-gift-card", args=[self.job.pk]), {"code": card.code})
        self.assertContains(page, "Used up. Take the")
        self.assertNotContains(page, "Apply gift card")

    def test_a_wrong_code_on_the_payment_screen_says_so_and_records_nothing(self):
        self.sell("50.00")
        response = self.client.post(reverse("payment-gift-card", args=[self.job.pk]),
                                    {"code": "DD-2222-2222", "apply": "yes", "amount": "10.00"})
        self.assertContains(response, "No gift card has that code", status_code=400)
        self.assertFalse(Payment.objects.exists())
        found = self.client.post(reverse("gift-card-find"), {"code": "DD-2222-2222"}, follow=True)
        self.assertContains(found, "No gift card has that code")

    def test_the_payment_screen_shows_the_balance_then_applies_it(self):
        card = self.sell("60.00")
        page = self.client.post(reverse("payment-gift-card", args=[self.job.pk]), {"code": card.code.lower()})
        self.assertContains(page, "$60.00 left")
        self.assertContains(page, "Apply gift card")
        self.assertContains(page, f"The other {payments.dollars(self.owed() - Decimal('60.00'))} is paid another way")
        response = self.client.post(reverse("payment-gift-card", args=[self.job.pk]),
                                    {"code": card.code, "apply": "yes", "amount": "60.00"})
        self.assertRedirects(response, payments.payment_screen(self.job))
        self.assertEqual(self.fresh_card(card).balance, Decimal("0.00"))
        self.assertContains(self.client.get(payments.payment_screen(self.job)), "by Gift card")

    def test_paying_in_full_with_a_card_texts_the_receipt_by_gift_card(self):
        card = self.sell(str(self.owed()))
        gift_cards.redeem(self.job, card, user=self.owner_user)
        receipt = Message.objects.get(kind=Message.Kind.RECEIPT)
        self.assertIn("by gift card", receipt.body)

    def test_a_refund_of_a_gift_card_payment_goes_back_onto_the_card(self):
        card = self.sell("100.00")
        payment = gift_cards.redeem(self.job, card, user=self.owner_user)
        payments.refund_by_hand(payment, Decimal("30.00"), "A made-up complaint", self.owner_user)
        card = self.fresh_card(card)
        self.assertEqual(card.balance, Decimal("30.00"))
        self.assertEqual([entry.kind for entry in gift_cards.history(card)], ["sold", "used", "refund"])
        self.assertEqual(gift_cards.totals().outstanding, Decimal("30.00"))

    def test_a_payment_taken_off_puts_the_balance_back(self):
        card = self.sell("100.00")
        payment = gift_cards.redeem(self.job, card, user=self.owner_user)
        payments.remove(payment, self.owner_user)
        self.assertEqual(self.fresh_card(card).balance, Decimal("100.00"))


class VoidTests(GiftCardsTestCase):
    def test_only_a_manager_voids_with_a_reason(self):
        card = self.sell("100.00")
        with self.assertRaisesMessage(PaymentError, "Only a manager"):
            gift_cards.void(card, self.helper_user, "Sold by mistake")
        with self.assertRaisesMessage(PaymentError, "reason"):
            gift_cards.void(card, self.owner_user, "  ")
        self.client.force_login(self.helper_user)
        self.client.post(reverse("gift-card-void", args=[card.pk]), {"reason": "Sold by mistake"})
        self.assertFalse(self.fresh_card(card).is_voided)
        self.assertNotContains(self.client.get(reverse("gift-card", args=[card.pk])), "Void card")

    def test_a_void_records_what_it_released_and_how_it_went_back_and_ends_the_card(self):
        card = self.sell("100.00")
        gift_cards.redeem(self.job, card, Decimal("40.00"), user=self.owner_user)
        response = self.client.post(reverse("gift-card-void", args=[card.pk]),
                                    {"reason": "The buyer asked for the rest back", "given_back": "cash", "reference": "Cash, by hand"})
        self.assertRedirects(response, reverse("gift-card", args=[card.pk]))
        card = self.fresh_card(card)
        self.assertEqual((card.void_balance, card.void_given_back_method, card.void_given_back_reference, card.voided_by),
                         (Decimal("60.00"), PaymentMethod.CASH, "Cash, by hand", self.owner_user))
        self.assertEqual(card.balance, Decimal("0.00"))
        self.assertEqual(card.history.first().history_change_reason, "Voided")
        # What it already paid stays on its job.
        self.assertEqual(Payment.objects.get(gift_card=card).amount, Decimal("40.00"))
        with self.assertRaisesMessage(PaymentError, "voided"):
            gift_cards.redeem(self.book(13), card, user=self.owner_user)
        with self.assertRaisesMessage(PaymentError, "already voided"):
            gift_cards.void(card, self.owner_user, "Again")
        self.assertEqual(gift_cards.history(card)[-1].kind, "void")

    def test_a_void_not_given_back_and_a_used_up_card(self):
        card = self.sell("100.00")
        card = gift_cards.void(card, self.owner_user, "Reported lost and reissued")
        self.assertEqual((card.void_balance, card.void_given_back_method), (Decimal("100.00"), ""))
        used = self.sell("50.00")
        gift_cards.redeem(self.job, used, user=self.owner_user)
        with self.assertRaisesMessage(PaymentError, "nothing to void"):
            gift_cards.void(used, self.owner_user, "No reason")

    def test_a_voided_cards_payment_cant_be_refunded_back_onto_it(self):
        card = self.sell("100.00")
        payment = gift_cards.redeem(self.job, card, Decimal("40.00"), user=self.owner_user)
        gift_cards.void(card, self.owner_user, "Sold by mistake", given_back_method=PaymentMethod.CASH)
        with self.assertRaisesMessage(PaymentError, "voided"):
            payments.refund_by_hand(Payment.objects.get(pk=payment.pk), Decimal("10.00"), "No", self.owner_user)


class TotalsTests(GiftCardsTestCase):
    def test_outstanding_is_what_cards_not_voided_have_left(self):
        whole = self.sell("100.00")
        partly = self.sell("200.00")
        used_up = self.sell("50.00")
        voided = self.sell("80.00")
        gift_cards.redeem(self.job, used_up, user=self.owner_user)
        gift_cards.redeem(self.job, partly, Decimal("75.00"), user=self.owner_user)
        gift_cards.void(voided, self.owner_user, "Sold by mistake", given_back_method=PaymentMethod.CASH)
        totals = gift_cards.totals()
        self.assertEqual((totals.sold, totals.used, totals.voided, totals.outstanding, totals.open_cards),
                         (Decimal("430.00"), Decimal("125.00"), Decimal("80.00"), Decimal("225.00"), 2))
        self.assertEqual(totals.outstanding, sum(card.balance for card in GiftCard.objects.all()))
        self.assertEqual(set(gift_cards.cards("open")), {whole, partly})
        self.assertEqual(gift_cards.cards("used"), [used_up])
        self.assertEqual(gift_cards.cards("voided"), [voided])
        page = self.client.get(reverse("gift-cards"))
        self.assertContains(page, "$225.00")
        self.assertContains(page, "2 cards with a balance")

    def test_nothing_sold_nothing_outstanding(self):
        totals = gift_cards.totals()
        self.assertEqual((totals.sold, totals.outstanding, totals.open_cards), (Decimal("0.00"), Decimal("0.00"), 0))


@LIVE
class StripeRefundOfASaleTests(GiftCardsTestCase):
    def test_a_refund_of_a_tap_to_pay_sale_is_shown_on_the_card(self):
        stored = self.tap_to_pay(Decimal("100.00"))
        card = gift_cards.sell(amount=Decimal("100.00"), buyer=self.customer, charge=stored, user=self.owner_user)
        refund = {"id": "re_fake_gc", "object": "refund", "amount": 10000, "charge": stored.charge_id, "status": "succeeded",
                  "created": 1_800_000_000}
        post_event(self.public, event("refund.created", refund))
        self.assertContains(self.client.get(reverse("gift-card", args=[card.pk])), "Refunded $100.00 in Stripe")
        self.assertEqual(self.fresh_card(card).balance, Decimal("100.00"))
