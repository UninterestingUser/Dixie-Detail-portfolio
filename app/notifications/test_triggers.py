"""Notifications from the public service's paths (decision 0148): a website
booking, a test booking (the bug of 2026-12-02), a request booked in the
control app, and Quo's texts: an ordinary one under SMS text notifications,
STOP and HELP as action items whatever that setting says. Each goes
through notify.send. Every name, number and key is made up."""

import datetime
import json

from cryptography.hazmat.primitives.asymmetric import ec
from django.conf import settings
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from control import test_website_bookings as website
from control.fixtures import TailnetClient
from messaging.models import Message
from messaging.testing import FakeQuo, post_webhook, received
from publicapi.testing import PublicClient, eastern, open_day
from staff.models import StaffMember

from . import notify, webpush
from .models import Log, Preference, State, Subscription
from .tests import FCM, FakePushService, decrypt

NO_TEXTS = {"version": "2026-11-25", "appointment": False}


# Through the module, so pytest doesn't collect its test classes here again.
set_default_staff = website.set_default_staff


class TriggerTestCase(website.ControlTestCase):
    """The owner (self.user, the default staff) and a second manager, each
    with a device; the owner is signed in to the control app."""

    def setUp(self):
        super().setUp()
        self.service = FakePushService()
        for patch in (self.service.patch(), FakeQuo().patch()):
            patch.start()
            self.addCleanup(patch.stop)
        State.objects.create(pk=1, started_at=timezone.now() - datetime.timedelta(days=1))
        set_default_staff(self.owner)
        self.manager = get_user_model().objects.create_user("manager", password="an-invented-password-1")
        self.manager_member = StaffMember.objects.create(name="Second Manager", role=StaffMember.Role.OWNER, user=self.manager)
        self.keys = {}
        self.device(self.user, "owner")
        self.device(self.manager, "manager")

    def device(self, user, name):
        private = ec.generate_private_key(ec.SECP256R1())
        auth = f"made-up-auth-{name}".encode()[:16].ljust(16, b"x")
        Subscription.objects.create(user=user, endpoint=FCM + name, p256dh=webpush.b64encode(webpush.public_bytes(private)),
                                    auth=webpush.b64encode(auth))
        self.keys[FCM + name] = (private, auth)

    def pushes(self):
        """{"owner": [payload], "manager": [payload]} once everything waiting has gone."""
        notify.deliver(timezone.now() + notify.GROUP_WINDOW + datetime.timedelta(seconds=1))
        found = {"owner": [], "manager": []}
        for endpoint, body, _ in self.service.pushes:
            found[endpoint.removeprefix(FCM)].append(json.loads(decrypt(body, *self.keys[endpoint])))
        self.service.pushes.clear()
        return found

    def collect(self):
        """The worker's look for new action items (not run(), whose digest
        would go too, whatever the time the tests run at)."""
        notify.collect(timezone.now())

    def text(self, words, phone="4235550142"):
        response = post_webhook(PublicClient(origin=None, visitor="203.0.113.50"), received(words, phone), settings.QUO_WEBHOOK_SECRET)
        self.assertEqual(response.status_code, 200, response.content)
        return Message.objects.filter(direction=Message.Direction.INBOUND).latest("created_at")


class WebsiteBookingTests(TriggerTestCase):
    def test_a_website_booking_tells_its_assigned_staff(self):
        job, _ = self.book()
        start = timezone.localtime(job.scheduled_start)
        found = self.pushes()
        self.assertEqual([(p["title"], p["body"]) for p in found["owner"]],
                         [("New appointment, unconfirmed", f"Jordan, Full Detail, {start:%a %b} {start.day}")])
        self.assertEqual(found["manager"], [], "not assigned to it")

    def test_a_test_booking_notifies_like_a_real_one_marked_test(self):
        """The bug of 2026-12-02: a test number and no text consent made a
        "Call to confirm" item and no push at all."""
        with self.settings(TEST_PHONE_NUMBERS=["(423) 555-0100"]):
            job, _ = self.book(mobile="4235550100", consents=NO_TEXTS)
        self.assertTrue(job.is_test)
        self.collect()
        found = self.pushes()
        self.assertEqual(len(found["owner"]), 1, found["owner"])
        [owner] = found["owner"]
        self.assertEqual(owner["title"], "1 new appointment, 1 action item")
        self.assertEqual([line.split(":")[0] for line in owner["body"].split("\n")],
                         ["New appointment, unconfirmed (test)", "Call to confirm (test)"])
        self.assertEqual([p["title"] for p in found["manager"]], ["Call to confirm (test)"])


class RequestBookingTests(TriggerTestCase):
    send = website.OfflineRequestScreenTests.send
    book_request = website.OfflineRequestScreenTests.book

    def test_a_request_booked_in_the_control_app_tells_the_staff_but_not_whoever_booked_it(self):
        item = self.send()
        set_default_staff(self.manager_member)
        response = self.book_request(item, item.preferred_start)
        self.assertEqual(response.status_code, 302, response.content)
        self.assertEqual([p["title"] for p in self.pushes()["manager"]], ["New appointment"])
        set_default_staff(self.owner)
        later = self.send(preferred_start=eastern(open_day(5), 8).isoformat(), mobile="4235550124")
        response = self.book_request(later, later.preferred_start, **{"book-override_reason": "Customer asked"})
        self.assertEqual(response.status_code, 302, response.content)
        self.assertEqual(self.pushes()["owner"], [])
        entry = Log.objects.filter(user=self.user, category="booking").latest("pk")
        self.assertEqual(entry.reason, "You booked it yourself")


class TextTests(TriggerTestCase):
    def setUp(self):
        super().setUp()
        self.job, _ = self.book()
        self.pushes()
        self.manager_client = TailnetClient()
        self.manager_client.force_login(self.manager)

    def test_an_ordinary_text_with_the_setting_off_notifies_nobody_and_isnt_on_alerts(self):
        message = self.text("Can you come at 9 instead?")
        self.assertEqual(message.kind, Message.Kind.REPLY)
        self.collect()
        self.assertEqual(self.pushes(), {"owner": [], "manager": []})
        self.assertNotContains(self.tailnet.get(reverse("alerts")), "Customer replied")
        self.assertEqual(Log.objects.filter(category="text").values_list("reason", flat=True).distinct().get(),
                         "SMS text notifications is off")
        # Still on the customer's record.
        self.assertTrue(Message.objects.filter(pk=message.pk, customer=self.job.customer).exists())

    def test_with_the_setting_on_a_text_notifies_and_is_on_alerts(self):
        Preference.objects.create(user=self.manager, texts=True)
        self.text("Can you come at 9 instead?")
        self.collect()
        found = self.pushes()
        self.assertEqual([(p["title"], p["body"]) for p in found["manager"]], [("New text message", "Jordan")])
        self.assertEqual(found["owner"], [])
        page = self.manager_client.get(reverse("alerts"))
        self.assertContains(page, "<strong>Customer replied</strong>")
        self.assertContains(page, "Jordan ·")
        self.assertNotContains(self.tailnet.get(reverse("alerts")), "<strong>Customer replied</strong>")

    def test_stop_and_help_are_action_items_whatever_the_text_setting(self):
        self.text("HELP")
        self.collect()
        found = self.pushes()
        self.assertEqual([p["title"] for p in found["owner"]], ["Customer replied HELP"])
        self.assertEqual([p["title"] for p in found["manager"]], ["Customer replied HELP"])
        self.assertContains(self.tailnet.get(reverse("alerts")), "<strong>Customer replied HELP</strong>")
        Preference.objects.create(user=self.manager, action_items=False)
        self.text("STOP")
        self.collect()
        found = self.pushes()
        self.assertEqual([p["title"] for p in found["owner"]], ["Customer replied STOP"])
        self.assertEqual(found["manager"], [])
        self.assertEqual(Log.objects.filter(user=self.manager, title="Customer replied STOP").get().reason, "New action items is off")
