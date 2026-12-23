"""The job and payment screens (decision 0179): each part and fold a link can
open, the next step shared with Today, the notices, the log, who sees what,
every form posting from its place, and the payment screen's chips, split line
and Reference. Everything is made up."""

import datetime
import re
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from appointments import booking, day_of
from appointments.models import Appointment, Recorded, VisitTimeEdit
from billing import gift_cards, payments
from billing.models import Payment, PaymentMethod
from calendars.models import CalendarFlag
from messaging.models import Message
from scheduling.models import RuleOverride
from staff.models import Assignment

from .fixtures import TailnetClient, local
from .test_today import TodayTestCase, at


class JobScreenTestCase(TodayTestCase):
    def setUp(self):
        super().setUp()
        self.url = reverse("appointment", args=[self.job.pk])
        self.pay = reverse("appointment-payments", args=[self.job.pk])
        self.helper_client = TailnetClient()
        self.helper_client.force_login(self.helper_user)

    def html(self, client=None, url=None):
        response = (client or self.client).get(url or self.url)
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def fresh(self):
        self.job.refresh_from_db()
        return self.job

    def fold(self, html, name):
        """A fold's opening tag, and all of it."""
        found = re.search(rf'<details class="fold" id="{name}"( open)?>(.*?)</details>', html, re.S)
        self.assertIsNotNone(found, name)
        return bool(found[1]), found[2]


class PartTests(JobScreenTestCase):
    def test_every_part_is_on_the_page_with_a_link_that_opens_it(self):
        html = self.html()
        for part in ("job", "price", "texts", "log"):
            with self.subTest(part):
                self.assertIn(f'href="#{part}" data-shows-part="{part}"', html)
                self.assertRegex(html, rf'<(?:div|section)[^>]*(?:id="{part}"[^>]*data-part="{part}"|data-part="{part}"[^>]*id="{part}")')

    def test_v1_addresses_still_lead_somewhere(self):
        html = self.html()
        for name in ("day-of", "crew", "times", "on-my-way", "cancel-dialog"):
            self.assertEqual(html.count(f'id="{name}"'), 1, name)

    def test_an_error_is_inside_an_open_fold_in_its_part(self):
        response = self.client.post(reverse("appointment-staff", args=[self.job.pk]), {"staff": [self.helper.pk]})
        self.assertEqual(response.status_code, 400)
        opened, crew = self.fold(response.content.decode(), "crew")
        self.assertTrue(opened)
        self.assertIn('role="alert"', crew)
        self.assertIn("Not authorized", crew.split("</summary>")[0])
        self.assertFalse(self.fold(self.html(), "crew")[0])

    def test_a_time_refused_comes_back_to_the_times(self):
        response = self.client.post(reverse("appointment-visit-edit", args=[self.job.pk]),
                                    {"arrived_at": f"{self.day}T09:00", "departed_at": f"{self.day}T08:00"})
        self.assertRedirects(response, self.url + "#times", fetch_redirect_response=False)


class TopTests(JobScreenTestCase):
    def quick(self, html=None):
        return re.findall(r"</svg>([^<]+)</a>", (html or self.html()).split('<div class="quick">')[1].split("</div>")[0])

    def test_directions_shows_with_any_address_and_no_leave_time(self):
        Appointment.objects.filter(pk=self.job.pk).update(drive_minutes=None)
        self.assertIsNone(day_of.leave_at(self.fresh()))
        self.assertEqual(self.quick(), ["Call", "Directions", "Move"])
        Appointment.objects.filter(pk=self.job.pk).update(service_address=None)
        self.assertEqual(self.quick(), ["Call", "Move"])

    def test_text_needs_consent_and_move_a_booked_job(self):
        self.consent()
        self.assertEqual(self.quick(), ["Call", "Text", "Directions", "Move"])
        Appointment.objects.filter(pk=self.job.pk).update(status=Appointment.Status.CANCELED)
        self.assertEqual(self.quick(), ["Call", "Text", "Directions"])


class NextStepTests(JobScreenTestCase):
    def both(self, hour):
        """The main button and progress line, on Today and on the job."""
        today = self.today(hour)
        html = self.html()
        bar = html.split('<div class="actions only-phone"')[1].split("</div>")[0] if 'class="actions only-phone"' in html else ""
        button = re.findall(r'class="(?:button )?primary"[^>]*>([^<]+)<', bar)
        rail = re.findall(r'<li class="(\w*)">(\w+)', html.split('id="day-of"')[1].split("</section>")[0])
        self.assertEqual((self.main_button(today), self.rail(today)), (button, rail))
        return button

    def test_the_button_and_the_line_are_todays_at_every_step(self):
        self.assertEqual(self.both(7), ["Arrived"])
        self.tap("arrived", 8)
        self.assertEqual(self.both(9), ["Completed"])
        self.tap("departed", 13)
        self.assertEqual(self.both(13), ["Take payment"])

    def test_nothing_is_left_once_paid(self):
        self.tap("departed", 13)
        payments.record(self.fresh(), PaymentMethod.CASH, payments.balance(self.job), user=self.owner_user)
        self.assertNotIn('class="actions only-phone"', self.html())

    def test_there_is_no_mark_completed(self):
        html = self.html()
        self.assertNotIn("Mark completed", html)
        self.assertNotIn('value="completed"', html)

    def test_mark_booked_undoes_completed_and_completed_finishes_it_again(self):
        self.tap("arrived", 8)
        self.tap("departed", 13)
        html = self.html()
        self.assertIn('name="status" value="booked">Mark booked</button>', html)
        self.assertNotIn('data-opens="cancel-dialog"', html)
        self.client.post(reverse("appointment-status", args=[self.job.pk]), {"status": "booked"})
        job = self.fresh()
        self.assertEqual((job.status, job.departed_at, job.arrived_at), (Appointment.Status.BOOKED, None, local(self.day, 8)))
        cleared = VisitTimeEdit.objects.get()
        self.assertEqual((cleared.which, cleared.before, cleared.after, cleared.edited_by), ("departed", local(self.day, 13), None, self.owner_user))
        self.assertEqual(self.both(14), ["Completed"])
        self.tap("departed", 15)
        job = self.fresh()
        self.assertEqual((job.status, job.departed_at, job.completed_at), (Appointment.Status.COMPLETED, local(self.day, 15), local(self.day, 15)))

    def test_a_job_booked_again_before_this_change_can_be_finished(self):
        self.tap("departed", 13)
        booking.set_status(self.fresh(), Appointment.Status.BOOKED)
        self.assertEqual(self.fresh().departed_at, local(self.day, 13))
        self.tap("departed", 15)
        self.assertEqual((self.fresh().status, self.job.departed_at), (Appointment.Status.COMPLETED, local(self.day, 15)))

    def test_the_old_button_on_a_page_left_open_records_the_time(self):
        with at(local(self.day, 13)):
            self.client.post(reverse("appointment-status", args=[self.job.pk]), {"status": "completed"})
        job = self.fresh()
        self.assertEqual((job.status, job.departed_at, job.departed_how), (Appointment.Status.COMPLETED, local(self.day, 13), Recorded.JOB_SCREEN))


class JobPartTests(JobScreenTestCase):
    def flag(self, **fields):
        return CalendarFlag.objects.create(**{"kind": CalendarFlag.Kind.CLASH, "appointment": self.job, "summary": "A made-up trip", **fields})

    def override(self):
        return RuleOverride.objects.create(appointment=self.job, start=self.job.scheduled_start, rules_broken=["A made-up rule"],
                                           reason="A made-up reason", made_by=self.owner_user)

    def test_the_notices_come_before_the_facts(self):
        self.flag()
        self.override()
        html = self.html()
        facts = html.index('class="facts-list"')
        for words in ("Time Off clash: A made-up trip", "Booked outside the rules</strong>"):
            self.assertLess(html.index(words), facts)

    def test_a_clash_that_is_settled_is_only_in_the_log(self):
        self.flag(outcome=CalendarFlag.Outcome.KEPT, closed_by=self.owner_user)
        html = self.html()
        self.assertNotIn("Time Off clash", html)
        self.assertIn("Time Off: A made-up trip", html)

    def test_only_managers_see_a_time_off_title(self):
        self.flag()
        html = self.html(self.helper_client)
        self.assertIn("Time Off clash", html)
        self.assertNotIn("A made-up trip", html)

    def test_the_condition_reads_as_its_chip(self):
        self.assertIn("1: Regular", self.html())

    def test_the_crew_row_names_them_or_warns(self):
        Assignment.objects.filter(appointment=self.job).delete()
        self.assertIn("No one assigned</strong>", self.html())
        Assignment.objects.create(appointment=self.job, staff_member=self.helper)
        self.assertIn(f"<strong>{self.helper}</strong>", self.html())

    def test_on_my_way_is_optional_until_it_is_sent(self):
        self.consent()
        self.assertIn("Optional", self.fold(self.html(), "on-my-way")[1])
        self.tap("on_my_way", 7, 24)
        fold = self.fold(self.html(), "on-my-way")[1]
        self.assertNotIn("Optional", fold)
        self.assertIn("Texted ", fold)
        self.assertIn('name="again" value="yes"', fold)

    def test_a_text_that_did_not_go_says_so_on_the_closed_fold(self):
        self.consent()
        self.tap("on_my_way", 7, 24)
        Message.objects.filter(kind=Message.Kind.ON_MY_WAY).update(status=Message.Status.FAILED, reason="A made-up reason")
        self.assertIn("Not sent", self.fold(self.html(), "on-my-way")[1].split("</summary>")[0])

    def test_staff_get_everything_but_a_managers_controls(self):
        manager, staff = self.html(), self.html(self.helper_client)
        for words in ('data-opens="cancel-dialog"', "Save times"):
            self.assertIn(words, manager)
            self.assertNotIn(words, staff)
        for words in (">Edit</a>", "Save crew", "Reprice", "Take payment"):
            self.assertIn(words, staff)


class PostTests(JobScreenTestCase):
    """Every form on the job and payment screens, posted as the page has it."""

    def test_every_form_posts_from_its_new_place(self):
        self.consent()
        for url in (self.url, self.pay):
            actions = set(re.findall(r'<form method="post" action="([^"]+)"', self.html(url=url)))
            self.assertTrue(actions)
            for action in sorted(actions):
                if action.endswith("/cancel/"):
                    continue  # test_cancel.py has every choice
                with self.subTest(action):
                    response = self.client.post(action, {})
                    self.assertIn(response.status_code, (200, 302, 400))

    def test_the_review_switch_comes_back_to_texts(self):
        response = self.client.post(reverse("appointment-review-switch", args=[self.job.pk]), {})
        self.assertRedirects(response, self.url + "#texts", fetch_redirect_response=False)
        self.assertTrue(self.fresh().no_review_request)

    def test_every_text_is_listed(self):
        for number in range(35):
            Message.objects.create(customer=self.customer, appointment=self.job, direction=Message.Direction.OUTBOUND, kind=Message.Kind.REMINDER,
                                   phone=self.customer.mobile, body=f"Dixie Detail: made-up text {number}.", status=Message.Status.SENT, sent_at=timezone.now())
        self.assertContains(self.client.get(self.url), "Dixie Detail: made-up text", count=35)


class LogTests(JobScreenTestCase):
    def test_everything_is_in_one_list_newest_first(self):
        now = timezone.now()
        override = RuleOverride.objects.create(appointment=self.job, start=self.job.scheduled_start, rules_broken=["A made-up rule"], reason="A made-up reason", made_by=self.owner_user)
        flag = CalendarFlag.objects.create(kind=CalendarFlag.Kind.RESET, appointment=self.job, detail="Put back as the app has it.")
        VisitTimeEdit.objects.create(appointment=self.job, which="departed", before=None, after=local(self.day, 13), edited_by=self.owner_user, edited_at=now + datetime.timedelta(hours=1))
        RuleOverride.objects.filter(pk=override.pk).update(made_at=now + datetime.timedelta(hours=3))
        CalendarFlag.objects.filter(pk=flag.pk).update(created_at=now + datetime.timedelta(hours=2))
        page = self.client.get(self.url)
        log = page.context["log"]
        self.assertEqual([entry.kind for entry in log[:4]], ["override", "calendar", "time", "change"])
        self.assertEqual([entry.at for entry in log], sorted((entry.at for entry in log), reverse=True))
        for words in ("A made-up rule", "Reason: A made-up reason", "Put back as the app has it.", "Completed: none to ", f"{len(log)} changes"):
            self.assertContains(page, words)


class PricePartTests(JobScreenTestCase):
    def price(self):
        return self.html().split('id="price"')[1].split("</section>")[0]

    def test_take_payment_shows_until_it_is_paid(self):
        self.assertIn("Take payment", self.price())
        payments.record(self.job, PaymentMethod.CASH, Decimal("50.00"), user=self.owner_user, reference="A made-up note")
        price = self.price()
        for words in ("Take payment", "−$50.00", "A made-up note", "Balance", "Payments and refunds"):
            self.assertIn(words, price)
        payments.record(self.fresh(), PaymentMethod.CASH, payments.balance(self.job), user=self.owner_user)
        price = self.price()
        self.assertNotIn("Take payment", price)
        self.assertIn("Paid in full", price)
        self.assertIn("Reprice", price)


class PaymentScreenTests(JobScreenTestCase):
    def chips(self, html):
        return re.findall(r'name="method" value="(\w+)"( checked)?>([^<]+)<', html)

    def test_the_owner_has_every_method_and_staff_no_check_or_trade(self):
        owner = self.chips(self.html(url=self.pay))
        self.assertEqual([label for _, _, label in owner], ["Cash", "Venmo", "PayPal", "Cash App", "Gift card", "Check", "Trade", "Bitcoin"])
        self.assertEqual([value for value, picked, _ in owner if picked], ["cash"])
        staff = self.chips(self.html(self.helper_client, self.pay))
        self.assertEqual([label for _, _, label in staff], ["Cash", "Venmo", "PayPal", "Cash App", "Gift card", "Bitcoin"])

    def test_the_split_line_changes_over_and_under_the_balance(self):
        html = self.html(url=self.pay)
        owed = payments.balance(self.job)
        self.assertIn(f'value="{owed}"', html)
        field = re.search(r'<input[^>]*name="amount"[^>]*hx-get="([^"]+)"[^>]*>', html)
        self.assertIn('hx-target="#payment-split"', field[0])
        over = self.client.get(field[1], {"amount": owed + 20}).content.decode()
        under = self.client.get(field[1], {"amount": owed - 20}).content.decode()
        self.assertTrue(over.endswith("$20.00 tip"), over)
        self.assertTrue(under.endswith("$20.00 still owed"), under)

    def test_the_reference_is_saved_and_shown(self):
        self.client.post(reverse("payment-record", args=[self.job.pk]), {"method": "venmo", "amount": "40.00", "reference": "Made-up note 12"})
        self.assertEqual(Payment.objects.get().reference, "Made-up note 12")
        self.assertContains(self.client.get(self.pay), "Reference: Made-up note 12")

    def test_a_refused_payment_keeps_its_method_and_says_why(self):
        response = self.client.post(reverse("payment-record", args=[self.job.pk]), {"method": "trade", "amount": "40.00"})
        self.assertEqual(response.status_code, 400)
        html = response.content.decode()
        self.assertEqual([value for value, picked, _ in self.chips(html) if picked], ["trade"])
        self.assertIn('class="error"', html)

    def sell(self, amount):
        return gift_cards.sell(amount=Decimal(amount), method=PaymentMethod.CASH, user=self.owner_user, buyer=self.customer)

    def test_a_gift_card_is_checked_then_recorded(self):
        card = self.sell("60.00")
        url = reverse("payment-gift-card", args=[self.job.pk])
        page = self.client.post(url, {"code": card.code, "apply": "yes", "check": "yes"}, headers={"HX-Request": "true"})
        self.assertContains(page, "$60.00 left")
        self.assertEqual([value for value, picked, _ in self.chips(page.content.decode()) if picked], ["gift_card"])
        self.assertFalse(Payment.objects.exists())
        self.client.post(url, {"code": card.code, "apply": "yes", "amount": "60.00"})
        payment = Payment.objects.get()
        self.assertEqual((payment.method, payment.amount), ("gift_card", Decimal("60.00")))

    def test_a_gift_card_recorded_unchecked_pays_what_it_can(self):
        card = self.sell("60.00")
        self.client.post(reverse("payment-gift-card", args=[self.job.pk]), {"code": card.code, "apply": "yes"})
        self.assertEqual(Payment.objects.get().amount, Decimal("60.00"))

    def test_a_wrong_code_shows_through_htmx_too(self):
        url = reverse("payment-gift-card", args=[self.job.pk])
        for headers, status in (({"HX-Request": "true"}, 200), ({}, 400)):
            page = self.client.post(url, {"code": "DD-2222-2222", "apply": "yes", "check": "yes"}, headers=headers)
            self.assertContains(page, "No gift card has that code", status_code=status)

    def test_a_paid_job_has_nothing_left_to_take(self):
        payments.record(self.job, PaymentMethod.CASH, payments.balance(self.job), user=self.owner_user)
        html = self.html(url=self.pay)
        self.assertIn("Paid in full", html)
        for words in ("Tap to Pay</button>", "Record payment", 'name="method"'):
            self.assertNotIn(words, html)
