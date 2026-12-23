"""The screen the three kinds of website request share (decision 0182): the
same parts in the same order, and each priced, booked and declined with
what its own form posts. Then the match screens' choices, sent by their
own buttons. Every name and number is made up."""

import re

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from appointments.models import MatchFlag
from publicapi.models import QuoteRequest, SecondVehicleRequest, TimeRequest
from publicapi.testing import eastern, open_day

# The module, so its tests don't run again here.
from . import test_website_bookings as bookings
from .fixtures import TailnetClient

NOT_CONTACTED = "The customer isn’t contacted automatically."


def form_of(html, form_id=None, action=None):
    """(action, {name: value}) of the form with this id or action, as a
    browser would send it: ticked chips, picked options, filled inputs."""
    for tag, body in re.findall(r"(<form\b[^>]*>)(.*?)</form>", html, re.S):
        found = re.search(r'action="([^"]*)"', tag)
        if (form_id and f'id="{form_id}"' in tag) or (action and found and found.group(1) == action):
            data = {}
            for field in re.findall(r"<input\b[^>]*>", body):
                name, value = re.search(r'name="([^"]*)"', field), re.search(r'value="([^"]*)"', field)
                if name is None or name.group(1) == "csrfmiddlewaretoken" or (re.search(r'type="(radio|checkbox)"', field) and " checked" not in field):
                    continue
                data.setdefault(name.group(1), []).append(value.group(1) if value else "")
            return found.group(1), data
    raise AssertionError(f"No form {form_id or action}")


class RequestScreenTestCase(bookings.ControlTestCase):
    __test__ = False

    def setUp(self):
        super().setUp()
        self.helper_client = TailnetClient()
        self.helper_client.force_login(get_user_model().objects.create_user("helper", password="an-invented-password-1"))

    def html(self, item, client=None):
        page = (client or self.tailnet).get(self.url(item))
        self.assertEqual(page.status_code, 200)
        return page.content.decode()

    def check_layout(self, html):
        """Who, vehicle, service, place; then Price, Book, the buttons and the line."""
        html = html.split('<ul class="facts-list">')[1]
        places = [html.index(part) for part in ("#person", "#directions_car", "#place", 'id="price"', 'class="actions"')]
        self.assertEqual(places, sorted(places))
        self.assertIn(NOT_CONTACTED, html.split('class="actions"')[1])

    def check_booked(self, item):
        self.check_layout(self.html(item))
        self.assertIn("Only Book texts them", self.html(item))
        self.assertIn('<button type="submit" form="book-form" class="primary">Book</button>', self.html(item))
        self.book_it(item)

    def book_it(self, item):
        html = self.html(item)
        action, data = form_of(html, "book-form")
        data = {**data, "book-date": open_day(4).isoformat(), "book-time": "08:00"}
        response = self.tailnet.post(action, data)
        self.assertEqual(response.status_code, 302, response.content)
        item.refresh_from_db()
        self.assertEqual(item.status, type(item).Status.BOOKED)
        self.assertEqual(item.appointment.scheduled_start, eastern(open_day(4), 8))
        done = self.html(item)
        self.assertNotIn('class="actions"', done)
        self.assertNotIn('id="decline"', done)

    def check_declined(self, item):
        html = self.html(item)
        self.assertIn('data-opens="decline"', html)
        popup = html.split('<dialog id="decline"')[1].split("</dialog>")[0]
        action, data = form_of(popup, action=re.search(r'action="([^"]+)"', popup).group(1))
        response = self.tailnet.post(action, {**data, "decline-reason": "Too far away."}, follow=True)
        self.assertContains(response, "Declined. The customer wasn&#x27;t told.")
        item.refresh_from_db()
        self.assertEqual((item.status, item.decline_reason), (type(item).Status.DECLINED, "Too far away."))

    def check_staff(self, item):
        """Staff can look and book, and are offered neither the price form nor Decline."""
        html = self.html(item, self.helper_client)
        self.assertNotIn('id="price-form"', html)
        self.assertNotIn('data-opens="decline"', html)
        self.assertNotIn('id="decline"', html)


class QuoteScreenTests(RequestScreenTestCase):
    __test__ = True
    send, price = bookings.QuoteRequestScreenTests.send, bookings.QuoteRequestScreenTests.price

    def url(self, item):
        return reverse("quote-request", args=[item.pk])

    def test_priced_then_booked(self):
        item = self.send()
        html = self.html(item)
        self.check_layout(html)
        self.assertEqual(html.count("/requests/photos/") // 2, 2)
        self.assertIn('<button type="submit" form="price-form" class="primary">Save price</button>', html)
        self.assertNotIn('form="book-form"', html)
        self.assertNotIn("Only Book texts them", html)
        action, data = form_of(html, "price-form")
        data.update({"price-service": self.full_detail.pk, "price-vehicle_class": self.vans.pk, "price-amount": "425.00",
                     "price-time_on_site_minutes": "360", "price-crew": [self.owner.pk]})
        response = self.tailnet.post(action, data, follow=True)
        self.assertContains(response, "Quote saved. Contact the customer and book a date below.")
        item.refresh_from_db()
        self.assertEqual(str(item.quote.total_before_tax), "425.00")
        # Text at the top starts with the price.
        text = re.search(r'href="(sms:[^"]*)"', self.html(item)).group(1)
        self.assertIn(f"{item.quote.total:,.2f}", text)
        self.book_it(item)

    def test_a_price_that_wont_save_says_why_in_an_open_form(self):
        item = self.send()
        self.price(item)
        response = self.price(item, amount="")
        self.assertEqual(response.status_code, 422)
        self.assertIn('<div id="change-price" class="change-price is-open">', response.content.decode())

    def test_declined(self):
        self.check_declined(self.send())

    def test_staff(self):
        item = self.send()
        self.check_staff(item)
        self.assertEqual(self.price(item, client=self.helper_client).status_code, 403)


class OfflineScreenTests(RequestScreenTestCase):
    __test__ = True
    send = bookings.OfflineRequestScreenTests.send

    def url(self, item):
        return reverse("time-request", args=[item.pk])

    def test_booked_at_todays_price(self):
        item = self.send()
        self.check_booked(item)
        self.assertEqual(item.appointment.quote.total_before_tax, item.quote.total_before_tax)

    def test_declined(self):
        self.check_declined(self.send())

    def test_staff(self):
        self.check_staff(self.send())


class SecondVehicleRequestTests(RequestScreenTestCase):
    __test__ = True
    MOTORCYCLE = bookings.SecondVehicleScreenTests.MOTORCYCLE
    motorcycle_quote, same_day_start = bookings.SecondVehicleScreenTests.motorcycle_quote, bookings.SecondVehicleScreenTests.same_day_start
    two_motorcycles = bookings.SecondVehicleScreenTests.two_motorcycles

    def send(self):
        return bookings.SecondVehicleScreenTests.request(self)[1]

    def url(self, item):
        return reverse("second-vehicle-request", args=[item.pk])

    def test_booked(self):
        item = self.send()
        self.assertIn(f'value="{timezone.localtime(item.start).date().isoformat()}"', self.html(item))
        self.check_booked(item)

    def test_declined(self):
        self.check_declined(self.send())

    def test_staff(self):
        self.check_staff(self.send())


class RequestListTests(bookings.ControlTestCase):
    send = bookings.QuoteRequestScreenTests.send

    def test_only_kinds_with_something_and_all_shows_the_closed_ones(self):
        self.assertContains(self.tailnet.get(reverse("requests")), "None open.")
        item = self.send(photos=1)
        page = self.tailnet.get(reverse("requests"))
        self.assertContains(page, "Quote requests")
        self.assertNotContains(page, "Offline requests")
        self.assertNotContains(page, "Booking requests")
        QuoteRequest.objects.update(status=QuoteRequest.Status.DECLINED)
        self.assertNotContains(self.tailnet.get(reverse("requests")), self.item_url(item))
        self.assertContains(self.tailnet.get(reverse("requests"), {"show": "all"}), self.item_url(item))
        self.assertFalse(TimeRequest.objects.exists() or SecondVehicleRequest.objects.exists())

    def item_url(self, item):
        return reverse("quote-request", args=[item.pk])


class MatchChoiceTests(bookings.ControlTestCase):
    """Each choice of each difference, sent by its own button. What each
    does is tested in test_website_bookings."""

    def differing(self):
        customer = self.returning()
        customer.addresses.update(line1="9 Elsewhere Road", zip_code="37312")
        customer.vehicles.update(make="Honda", model="CR-V")
        appointment, _ = self.book(first_name="Casey", last_name="Other")
        return customer, appointment

    def page(self, appointment):
        return self.tailnet.get(reverse("customer-match", args=[appointment.pk])).content.decode()

    def card(self, html, flag):
        return re.search(rf'<section class="card review-flag" aria-labelledby="flag-{flag.pk}">.*?</section>', html, re.S).group(0)

    def test_one_difference_a_card_booked_beside_on_record(self):
        _, appointment = self.differing()
        html = self.page(appointment)
        flags = list(appointment.match_flags.all())
        self.assertEqual(len(flags), 3)
        self.assertEqual(html.count('class="card review-flag"'), 3)
        for flag in flags:
            card = self.card(html, flag)
            self.assertLess(card.index("<h3>Booked</h3>"), card.index("<h3>On record</h3>"))
            self.assertEqual(card.count('name="resolution"'), 3)
            self.assertNotIn("<select", card)
            self.assertNotIn("Make new customer", card)

    def test_each_button_settles_its_difference(self):
        labels = {
            MatchFlag.Field.NAME: ["Change the record", "Keep the record", "Add second contact"],
            MatchFlag.Field.ADDRESS: ["Replace the address", "Keep the record", "Add an address"],
            MatchFlag.Field.VEHICLE: ["Replace the vehicle", "Keep the record", "Add a vehicle"],
        }
        values = [MatchFlag.Resolution.UPDATE_RECORD, MatchFlag.Resolution.KEEP_RECORD, MatchFlag.Resolution.ADD_ALONGSIDE]
        for number, value in enumerate(values):
            with self.subTest(resolution=value):
                # A new number each time, so each booking has its own record to match.
                mobile = f"423555017{number}"
                customer = self.returning(mobile=mobile)
                customer.addresses.update(line1="9 Elsewhere Road", zip_code="37312")
                customer.vehicles.update(make="Honda", model="CR-V")
                appointment, _ = self.book(start=eastern(open_day(3 + 3 * number), 8), first_name="Casey", last_name="Other", mobile=mobile)
                for flag in appointment.match_flags.all():
                    card = self.card(self.page(appointment), flag)
                    buttons = re.findall(r'<button type="submit" name="resolution" value="([^"]+)">([^<]+)</button>', card)
                    self.assertEqual(buttons, list(zip([str(value) for value in values], labels[flag.field], strict=True)))
                    action, data = form_of(card, action=reverse("customer-match-resolve", args=[flag.pk]))
                    response = self.tailnet.post(action, {**data, "resolution": value})
                    self.assertEqual(response.status_code, 302)
                    flag.refresh_from_db()
                    self.assertEqual(flag.resolution, value)
                    self.assertNotIn('name="resolution" value="keep', self.card(self.page(appointment), flag))

    def test_identical_vehicles_are_picked_from_chips(self):
        self.returning(vehicles=(("White",), ("Silver",)))
        appointment, _ = self.book(color="Red")
        flag = appointment.match_flags.get()
        card = self.card(self.page(appointment), flag)
        self.assertIn("Which vehicle?", card)
        self.assertEqual(card.count('type="radio" name="choice"'), 2)
        self.assertEqual(re.findall(r'name="resolution" value="[^"]+">([^<]+)<', card), ["Save the color", "Keep the record", "Add a vehicle"])

    def test_move_to_a_new_customer_asks_once_more(self):
        customer, appointment = self.differing()
        html = self.page(appointment)
        self.assertEqual(html.count('data-opens="move-booking"'), 1)
        before, popup = html.split('<dialog id="move-booking"')
        self.assertNotIn(str(MatchFlag.Resolution.MOVE_TO_NEW_CUSTOMER.value), before)
        self.assertIn("Casey Other", popup)
        action = re.search(r'action="([^"]+)"', popup).group(1)
        self.assertEqual(self.tailnet.post(action, {"resolution": "move_to_new_customer"}).status_code, 302)
        appointment.refresh_from_db()
        self.assertNotEqual(appointment.customer, customer)
        self.assertFalse(appointment.match_flags.filter(resolution="").exists())
        self.assertNotIn("move-booking", self.page(appointment))
