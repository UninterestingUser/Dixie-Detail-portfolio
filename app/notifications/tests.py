"""Push notifications (decision 0140): Web Push encryption against RFC 8291's
example, VAPID, the Notifications screen, what the worker announces and
groups, what a lock screen may show, expired devices and the morning
summary. The push service is replaced throughout (webpush.transport); each
test device has a made-up key pair, so the tests decrypt what was sent.
Every name, number and key is made up."""

import datetime
import json
import pathlib
from unittest import mock

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from appointments import booking
from appointments.models import Appointment
from control.fixtures import JobsTestCase, local, open_day
from customers.models import Address, Customer
from messaging.models import Message
from messaging.test_status import secrets_in

from . import notify, webpush
from .models import Announced, Pending, Preference, State, Subscription

APP = pathlib.Path(__file__).resolve().parent.parent

# RFC 8291, Appendix A.
RFC = {
    "plaintext": "V2hlbiBJIGdyb3cgdXAsIEkgd2FudCB0byBiZSBhIHdhdGVybWVsb24",
    "as_private": "yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw",
    "as_public": "BP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A8",
    "ua_private": "q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94",
    "ua_public": "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
    "salt": "DGv6ra1nlYgDCS1FRnbzlw",
    "auth": "BTBZMqHH6r4Tts7J_aSIgg",
    "header": "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A8",
    "ciphertext": "8pfeW0KbunFT06SuDKoJH9Ql87S1QUrdirN6GcG7sFz1y1sqLgVi1VhjVkHsUoEsbI_0LpXMuGvnzQ",
}
FCM = "https://fcm.googleapis.com/fcm/send/made-up-device-"


def b64(text):
    return webpush.b64decode(text)


def decrypt(body, ua_private, auth):
    """What the browser reads: the reverse of webpush.encrypt."""
    salt, record_size, id_length = body[:16], int.from_bytes(body[16:20], "big"), body[20]
    as_public, ciphertext = body[21:21 + id_length], body[21 + id_length:]
    assert record_size == webpush.RECORD_SIZE and len(ciphertext) <= record_size
    ua_public = webpush.public_bytes(ua_private)
    secret = ua_private.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public))
    ikm = webpush.hkdf(auth, secret, b"WebPush: info\x00" + ua_public + as_public, 32)
    cek = webpush.hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = webpush.hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    plaintext = AESGCM(cek).decrypt(nonce, ciphertext, None)
    assert plaintext.endswith(b"\x02")
    return plaintext[:-1]


class EncryptionTests(SimpleTestCase):
    def test_rfc_8291_example(self):
        as_private = webpush.private_key(RFC["as_private"])
        self.assertEqual(webpush.public_bytes(as_private), b64(RFC["as_public"]))
        self.assertEqual(webpush.public_bytes(webpush.private_key(RFC["ua_private"])), b64(RFC["ua_public"]))
        body = webpush.encrypt(b64(RFC["plaintext"]), b64(RFC["ua_public"]), b64(RFC["auth"]), as_private=as_private, salt=b64(RFC["salt"]))
        self.assertEqual(body, b64(RFC["header"]) + b64(RFC["ciphertext"]))

    def test_each_message_has_its_own_key_and_salt_and_the_browser_reads_it(self):
        ua_private = ec.generate_private_key(ec.SECP256R1())
        auth = b"made-up-auth-16b"
        one = webpush.encrypt(b'{"title":"Hi"}', webpush.public_bytes(ua_private), auth)
        two = webpush.encrypt(b'{"title":"Hi"}', webpush.public_bytes(ua_private), auth)
        self.assertNotEqual(one[:16], two[:16])
        self.assertNotEqual(one[21:86], two[21:86])
        self.assertEqual(decrypt(one, ua_private, auth), b'{"title":"Hi"}')


class VapidTests(SimpleTestCase):
    def test_the_header_is_a_jwt_for_the_push_service_signed_by_the_private_key(self):
        now = 1_800_000_000
        header = webpush.vapid_header(FCM + "1", settings.VAPID_PRIVATE_KEY, settings.VAPID_PUBLIC_KEY, "https://dixiedetail.com", now=now)
        token, key = header.removeprefix("vapid t=").split(", k=")
        self.assertEqual(key, settings.VAPID_PUBLIC_KEY)
        head, claims, signature = token.split(".")
        self.assertEqual(json.loads(b64(head)), {"typ": "JWT", "alg": "ES256"})
        self.assertEqual(json.loads(b64(claims)), {"aud": "https://fcm.googleapis.com", "exp": now + 12 * 3600, "sub": "https://dixiedetail.com"})
        raw = b64(signature)
        public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b64(key))
        der = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
        public.verify(der, f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))

    def test_key_problems_are_named_without_the_key(self):
        other = webpush.b64encode(webpush.public_bytes(ec.generate_private_key(ec.SECP256R1())))
        cases = {
            ("", settings.VAPID_PUBLIC_KEY): "No VAPID_PRIVATE_KEY in the calendar worker.",
            (settings.VAPID_PRIVATE_KEY, ""): "VAPID_PUBLIC_KEY isn't set.",
            ("c2hvcnQ", settings.VAPID_PUBLIC_KEY): "VAPID_PRIVATE_KEY isn't a 32-octet P-256 key.",
            (settings.VAPID_PRIVATE_KEY, other): "VAPID_PUBLIC_KEY isn't the public half of VAPID_PRIVATE_KEY.",
            (settings.VAPID_PRIVATE_KEY, settings.VAPID_PUBLIC_KEY): "",
        }
        for (private, public), problem in cases.items():
            self.assertEqual(webpush.key_problem(private, public), problem)
            if private:
                self.assertNotIn(private, problem)

    def test_only_known_push_services(self):
        for endpoint in (FCM + "1", "https://updates.push.services.mozilla.com/wpush/v2/made-up",
                         "https://wns2-par02p.notify.windows.com/w/?token=made-up", "https://web.push.apple.com/made-up"):
            self.assertTrue(webpush.allowed_endpoint(endpoint), endpoint)
        for endpoint in ("http://fcm.googleapis.com/fcm/send/x", "https://fcm.googleapis.com.example.com/x", "https://evil.example/x",
                         "https://user:pw@fcm.googleapis.com/x", "https://fcm.googleapis.com:8443/x", "https://localhost/x", "not a url"):
            self.assertFalse(webpush.allowed_endpoint(endpoint), endpoint)


class FakePushService:
    """webpush.transport replaced: records each push and answers with the
    status set for its endpoint (201 by default)."""

    def __init__(self):
        self.pushes, self.answers = [], {}

    def __call__(self, endpoint, body, headers):
        self.pushes.append((endpoint, body, headers))
        return webpush.Result(*self.answers.get(endpoint, (201,)))

    def patch(self):
        return mock.patch("notifications.webpush.transport", self)


class PushTestCase(JobsTestCase):
    def setUp(self):
        super().setUp()
        self.service = FakePushService()
        patch = self.service.patch()
        patch.start()
        self.addCleanup(patch.stop)
        self.devices = {}
        # Started: the first pass ever, which only records, has run.
        State.objects.create(pk=1, started_at=timezone.now() - datetime.timedelta(days=1))
        self.now = timezone.now()

    def device(self, user, name="1"):
        private = ec.generate_private_key(ec.SECP256R1())
        auth = f"made-up-auth-{name}".encode()[:16].ljust(16, b"x")
        subscription = Subscription.objects.create(
            user=user, endpoint=FCM + name, p256dh=webpush.b64encode(webpush.public_bytes(private)), auth=webpush.b64encode(auth),
            device="Chrome on Android",
        )
        self.devices[subscription.endpoint] = (private, auth)
        return subscription

    def received(self):
        """[(endpoint, payload, headers)] for every push sent, decrypted."""
        found = []
        for endpoint, body, headers in self.service.pushes:
            private, auth = self.devices[endpoint]
            found.append((endpoint, json.loads(decrypt(body, private, auth)), headers))
        return found

    def payloads(self):
        return [payload for _, payload, _ in self.received()]

    def collect(self, at=None):
        return notify.run(at or self.now, sending=True)

    def deliver(self, at=None):
        return notify.deliver(at or self.now)

    def after_window(self):
        return self.now + notify.GROUP_WINDOW

    def website_booking(self, customer=None, days=10, hour=8):
        job = booking.book(customer or self.customer, self.vehicle, local(open_day(days), hour),
                           booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1), address=self.address,
                           source=Appointment.Source.WEBSITE)
        return job

    def reply(self, text="Can you come at 9 instead? Call me at 423-555-0177", customer=None):
        customer = customer or self.customer
        return Message.objects.create(customer=customer, kind=Message.Kind.REPLY, direction=Message.Direction.INBOUND,
                                      phone=customer.mobile, body=text, status=Message.Status.RECEIVED)


class AnnouncingTests(PushTestCase):
    def test_a_website_booking_notifies_once_after_the_group_window(self):
        self.device(self.owner_user)
        job = self.website_booking()
        self.assertEqual(self.collect().queued, 1)
        self.deliver()
        self.assertEqual(self.service.pushes, [], "it waits for the group window")
        self.deliver(self.after_window())
        [payload] = self.payloads()
        start = timezone.localtime(job.scheduled_start)
        self.assertEqual(payload["title"], "New booking")
        self.assertEqual(payload["body"], f"Pat, Full Detail, {start:%a %b} {start.day}")
        self.assertEqual(payload["url"], reverse("appointment", args=[job.pk]))
        # Once: the next passes announce nothing more.
        self.collect(self.after_window())
        self.deliver(self.after_window() + notify.GROUP_WINDOW)
        self.assertEqual(len(self.service.pushes), 1)
        self.assertFalse(Pending.objects.exists())

    def test_an_unconfirmed_booking_says_so(self):
        self.device(self.owner_user)
        job = self.website_booking()
        Appointment.objects.filter(pk=job.pk).update(confirmation=Appointment.Confirmation.UNCONFIRMED,
                                                     unconfirmed_reason=Appointment.UnconfirmedReason.TEXT_REPLY)
        self.collect()
        self.deliver(self.after_window())
        self.assertEqual(self.payloads()[0]["title"], "New booking, unconfirmed")

    def test_a_booking_made_in_the_control_app_is_not_announced(self):
        self.device(self.owner_user)
        booking.book(self.customer, self.vehicle, local(open_day(10)), booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1),
                     address=self.address)
        self.assertEqual(self.collect().queued, 0)

    def test_a_needs_you_item_notifies_and_opens_its_screen(self):
        self.device(self.owner_user)
        self.reply()
        self.collect()
        self.deliver(self.after_window())
        [payload] = self.payloads()
        self.assertEqual((payload["title"], payload["body"]), ("Customer replied", "Pat"))
        self.assertEqual(payload["url"], reverse("customer", args=[self.customer.pk]))

    def test_ten_items_in_a_minute_make_one_notification(self):
        self.device(self.owner_user)
        for number in range(10):
            customer = Customer.objects.create(first_name=f"Name{number}", last_name="Example", mobile=f"42355502{number:02d}")
            self.reply(customer=customer)
            self.collect(self.now + datetime.timedelta(seconds=5 * number))
            self.deliver(self.now + datetime.timedelta(seconds=5 * number))
        self.assertEqual(self.service.pushes, [])
        self.deliver(self.after_window())
        [payload] = self.payloads()
        self.assertEqual(payload["title"], "10 need you")
        lines = payload["body"].split("\n")
        self.assertEqual(lines[0], "Customer replied: Name0")
        self.assertEqual(len(lines), notify.LINES + 1)
        self.assertEqual(lines[-1], "and 6 more")
        self.assertEqual(payload["url"], reverse("home"))

    def test_bookings_and_items_together(self):
        self.device(self.owner_user)
        self.website_booking()
        self.reply()
        self.collect()
        self.deliver(self.after_window())
        [payload] = self.payloads()
        self.assertEqual(payload["title"], "1 new booking, 1 needs you")

    def test_an_item_handled_before_it_goes_is_dropped(self):
        self.device(self.owner_user)
        reply = self.reply()
        self.collect()
        Message.objects.filter(pk=reply.pk).update(handled_at=self.now)
        self.collect(self.now + datetime.timedelta(seconds=30))
        self.deliver(self.after_window())
        self.assertEqual(self.service.pushes, [])
        self.assertFalse(Pending.objects.exists())

    def test_an_item_that_comes_back_is_announced_again(self):
        self.device(self.owner_user)
        reply = self.reply()
        self.collect()
        self.deliver(self.after_window())
        Message.objects.filter(pk=reply.pk).update(handled_at=self.now)
        self.collect(self.after_window())
        Message.objects.filter(pk=reply.pk).update(handled_at=None)
        later = self.after_window() + datetime.timedelta(seconds=30)
        self.collect(later)
        self.deliver(later + notify.GROUP_WINDOW)
        self.assertEqual(len(self.service.pushes), 2)

    def test_the_first_pass_ever_only_records_what_is_there(self):
        State.objects.all().delete()
        self.device(self.owner_user)
        self.reply()
        self.website_booking()
        self.assertEqual(self.collect().queued, 0)
        self.assertEqual(Announced.objects.count(), 2)
        self.collect(self.now + datetime.timedelta(seconds=30))
        self.deliver(self.after_window() + datetime.timedelta(minutes=5))
        self.assertEqual(self.service.pushes, [])

    def test_without_working_keys_nothing_is_queued_and_nothing_old_is_announced_later(self):
        self.device(self.owner_user)
        self.reply()
        self.assertEqual(notify.run(self.now, sending=False).queued, 0)
        self.assertFalse(Pending.objects.exists())
        self.collect(self.after_window())
        self.deliver(self.after_window() + notify.GROUP_WINDOW)
        self.assertEqual(self.service.pushes, [])

    def test_test_records_are_not_announced(self):
        self.device(self.owner_user)
        job = self.website_booking()
        Appointment.objects.filter(pk=job.pk).update(is_test=True)
        self.assertEqual(self.collect().queued, 0)


class WhoIsNotifiedTests(PushTestCase):
    def test_each_person_with_a_device_on_each_of_their_devices(self):
        self.device(self.owner_user, "owner-phone")
        self.device(self.owner_user, "owner-laptop")
        self.device(self.helper_user, "helper-phone")
        self.reply()
        self.collect()
        self.deliver(self.after_window())
        self.assertEqual(sorted(endpoint for endpoint, _, _ in self.received()),
                         [FCM + "helper-phone", FCM + "owner-laptop", FCM + "owner-phone"])

    def test_a_kind_turned_off_isnt_sent(self):
        self.device(self.owner_user)
        Preference.objects.create(user=self.owner_user, needs_you=False)
        self.reply()
        self.website_booking()
        self.collect()
        self.deliver(self.after_window())
        [payload] = self.payloads()
        self.assertEqual(payload["title"], "New booking")

    def test_no_device_no_push(self):
        self.reply()
        self.assertEqual(self.collect().queued, 0)

    def test_a_signed_out_for_good_person_gets_none(self):
        self.device(self.helper_user)
        get_user_model().objects.filter(pk=self.helper_user.pk).update(is_active=False)
        self.reply()
        self.assertEqual(self.collect().queued, 0)


class LockScreenTests(PushTestCase):
    def test_only_first_name_service_and_date(self):
        self.device(self.owner_user)
        customer = Customer.objects.create(first_name="Alexandra", last_name="Lastname", mobile="4235550188", email="made-up@example.com")
        Address.objects.create(customer=customer, line1="12345 Long Example Mountain Road", city="Calhoun", state="TN", zip_code="37309")
        job = self.website_booking(customer)
        self.reply("Please use the side gate code 4417, my number is 423-555-0177", customer=customer)
        self.collect()
        self.deliver(self.after_window())
        [(_, payload, headers)] = self.received()
        text = json.dumps(payload)
        self.assertIn("Alexandra", text)
        self.assertIn("Full Detail", text)
        start = timezone.localtime(job.scheduled_start)
        self.assertIn(f"{start:%a %b} {start.day}", text)
        for private in ("Lastname", "4235550188", "423", "555", "Long Example", "Sample Rd", "Calhoun", "37309", "gate", "4417", "made-up@example.com"):
            self.assertNotIn(private, text)
        self.assertEqual(headers["Urgency"], "high")
        self.assertEqual(headers["Content-Encoding"], "aes128gcm")

    def test_an_unknown_number_shows_no_number(self):
        self.device(self.owner_user)
        Message.objects.create(kind=Message.Kind.REPLY, direction=Message.Direction.INBOUND, phone="4235550166",
                               body="Who is this?", status=Message.Status.RECEIVED)
        self.collect()
        self.deliver(self.after_window())
        [payload] = self.payloads()
        self.assertEqual((payload["title"], payload["body"]), ("Customer replied", ""))
        self.assertNotIn("0166", json.dumps(payload))


class ExpiredDeviceTests(PushTestCase):
    def test_a_device_the_push_service_reports_gone_is_removed(self):
        for status in (404, 410):
            with self.subTest(status=status):
                gone = self.device(self.owner_user, f"gone-{status}")
                kept = self.device(self.owner_user, f"kept-{status}")
                self.service.answers[gone.endpoint] = (status, "Gone")
                notify.queue_test(self.owner_user, self.now)
                report = self.deliver()
                self.assertEqual((report.sent, report.gone), (1, 1))
                self.assertFalse(Subscription.objects.filter(pk=gone.pk).exists())
                kept.refresh_from_db()
                self.assertEqual(kept.last_sent_at, self.now)
                kept.delete()

    def test_another_refusal_keeps_the_device_and_shows_why(self):
        device = self.device(self.owner_user)
        self.service.answers[device.endpoint] = (500, "Internal Server Error")
        notify.queue_test(self.owner_user, self.now)
        self.assertEqual(self.deliver().failed, 1)
        device.refresh_from_db()
        self.assertEqual(device.last_error, "500: Internal Server Error")
        page = self.client.get(reverse("notifications"))
        self.assertContains(page, "last refused: 500: Internal Server Error")
        self.assertFalse(Pending.objects.exists(), "a push isn't retried")
        self.service.answers.clear()
        notify.queue_test(self.owner_user, self.now)
        self.deliver()
        device.refresh_from_db()
        self.assertEqual(device.last_error, "")

    def test_a_device_at_an_unknown_service_is_never_posted_to(self):
        Subscription.objects.create(user=self.owner_user, endpoint="https://evil.example/push", p256dh=RFC["ua_public"], auth=RFC["auth"])
        notify.queue_test(self.owner_user, self.now)
        self.assertEqual(self.deliver().failed, 1)
        self.assertEqual(self.service.pushes, [])


class DigestTests(PushTestCase):
    def setUp(self):
        super().setUp()
        self.device(self.owner_user)
        self.day = open_day(10)
        self.seven = local(self.day, 7)

    def job(self, day, hour, customer=None, unconfirmed=False):
        job = booking.book(customer or self.customer, self.vehicle, local(day, hour),
                           booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1), address=self.address)
        if unconfirmed:
            Appointment.objects.filter(pk=job.pk).update(confirmation=Appointment.Confirmation.UNCONFIRMED,
                                                         unconfirmed_reason=Appointment.UnconfirmedReason.CALL)
        return job

    def test_todays_jobs_and_the_unconfirmed_ones_in_48_hours_at_7(self):
        self.job(self.day, 9)
        jordan = Customer.objects.create(first_name="Jordan", last_name="Example", mobile="4235550155")
        later = self.job(self.day + datetime.timedelta(days=1), 10, customer=jordan, unconfirmed=True)
        self.job(self.day + datetime.timedelta(days=5), 10, customer=jordan, unconfirmed=True)
        self.assertEqual(notify.digest(self.seven - datetime.timedelta(minutes=1)), 0)
        self.assertEqual(notify.digest(self.seven), 1)
        self.deliver(self.seven)
        [payload] = self.payloads()
        start = timezone.localtime(later.scheduled_start)
        self.assertEqual(payload["title"], "Today: 1 job, 1 unconfirmed in 48 hours")
        self.assertEqual(payload["body"], f"Pat, Full Detail\nUnconfirmed: Jordan, Full Detail, {start:%a %b} {start.day}")
        self.assertEqual(payload["url"], reverse("schedule"))
        self.assertEqual(payload["tag"], "digest")
        # Once a day.
        self.assertEqual(notify.digest(self.seven + datetime.timedelta(hours=1)), 0)

    def test_a_missed_summary_still_goes_until_noon_but_not_after(self):
        self.job(self.day, 13)
        self.assertEqual(notify.digest(local(self.day, 12, 1)), 0)
        self.assertEqual(notify.digest(local(self.day, 11, 59)), 1)

    def test_nothing_to_say_sends_nothing(self):
        self.assertEqual(notify.digest(self.seven), 0)

    def test_turned_off(self):
        self.job(self.day, 9)
        Preference.objects.create(user=self.owner_user, digest=False)
        self.assertEqual(notify.digest(self.seven), 0)


class ScreenTests(PushTestCase):
    def test_turning_on_stores_this_device_for_this_person(self):
        private = ec.generate_private_key(ec.SECP256R1())
        response = self.client.post(reverse("notification-subscribe"), {
            "endpoint": FCM + "new", "p256dh": webpush.b64encode(webpush.public_bytes(private)), "auth": webpush.b64encode(b"0123456789abcdef"),
        }, HTTP_USER_AGENT="Mozilla/5.0 (Linux; Android 16; Pixel 9a) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0 Mobile Safari/537.36")
        self.assertEqual(response.status_code, 204)
        device = Subscription.objects.get()
        self.assertEqual((device.user, device.endpoint, device.device), (self.owner_user, FCM + "new", "Chrome on Android"))
        page = self.client.get(reverse("notifications"))
        self.assertContains(page, "Chrome on Android")
        self.assertContains(page, f'data-public-key="{settings.VAPID_PUBLIC_KEY}"')
        self.assertContains(page, "Turn on notifications on this device")

    def test_a_device_another_person_had_on_becomes_this_persons(self):
        device = self.device(self.helper_user, "shared")
        self.client.post(reverse("notification-subscribe"), {"endpoint": device.endpoint, "p256dh": device.p256dh, "auth": device.auth})
        device.refresh_from_db()
        self.assertEqual(device.user, self.owner_user)
        self.assertEqual(Subscription.objects.count(), 1)

    def test_bad_subscriptions_are_refused(self):
        good = {"endpoint": FCM + "x", "p256dh": RFC["ua_public"], "auth": RFC["auth"]}
        for change in ({"endpoint": "https://evil.example/push"}, {"p256dh": "bm90LWEta2V5"}, {"auth": "c2hvcnQ"}):
            with self.subTest(change=change):
                self.assertEqual(self.client.post(reverse("notification-subscribe"), {**good, **change}).status_code, 400)
        with override_settings(VAPID_PUBLIC_KEY=""):
            self.assertEqual(self.client.post(reverse("notification-subscribe"), good).status_code, 400)
            self.assertContains(self.client.get(reverse("notifications")), 'data-public-key=""')
        self.assertFalse(Subscription.objects.exists())

    def test_turning_off_and_removing_only_touch_this_persons_devices(self):
        mine = self.device(self.owner_user, "mine")
        theirs = self.device(self.helper_user, "theirs")
        self.client.post(reverse("notification-unsubscribe"), {"endpoint": theirs.endpoint})
        self.assertEqual(self.client.post(reverse("notification-device-remove", args=[theirs.pk])).status_code, 404)
        self.assertTrue(Subscription.objects.filter(pk=theirs.pk).exists())
        self.client.post(reverse("notification-unsubscribe"), {"endpoint": mine.endpoint})
        self.assertFalse(Subscription.objects.filter(pk=mine.pk).exists())
        again = self.device(self.owner_user, "again")
        self.client.post(reverse("notification-device-remove", args=[again.pk]))
        self.assertFalse(Subscription.objects.filter(pk=again.pk).exists())

    def test_a_test_notification_goes_at_once(self):
        self.device(self.owner_user)
        self.assertContains(self.client.post(reverse("notification-test"), follow=True), "within a few seconds")
        self.deliver()
        [payload] = self.payloads()
        self.assertEqual((payload["title"], payload["url"]), ("Test notification", reverse("notifications")))

    def test_preferences_are_per_person(self):
        self.client.post(reverse("notifications"), {"bookings": "on", "digest": "on"})
        preference = Preference.objects.get(user=self.owner_user)
        self.assertEqual((preference.job_alerts, preference.bookings, preference.needs_you, preference.digest), (False, True, False, True))
        self.assertFalse(Preference.objects.filter(user=self.helper_user).exists())

    def test_the_screen_shows_the_workers_key_check(self):
        url = reverse("notifications")
        State.objects.filter(pk=1).update(keys_checked_at=None)
        self.assertContains(self.client.get(url), "Not checked yet: the calendar worker hasn&#x27;t reported.")
        with override_settings(VAPID_PRIVATE_KEY=""):
            notify.check_keys(timezone.now())
        self.assertContains(self.client.get(url), "Not sending: No VAPID_PRIVATE_KEY in the calendar worker.")
        notify.check_keys(timezone.now())
        self.assertContains(self.client.get(url), "Ready (checked")
        State.objects.filter(pk=1).update(keys_checked_at=timezone.now() - datetime.timedelta(hours=1))
        self.assertContains(self.client.get(url), "it may be stopped")

    def test_the_account_screen_links_to_it(self):
        self.assertContains(self.client.get(reverse("account")), reverse("notifications"))


class ActionTests(PushTestCase):
    """Buttons on a notification, a general feature for Step 4."""

    def test_actions_go_with_the_push(self):
        self.device(self.owner_user)
        notify.queue(Pending.Category.TEST, self.now, title="Call to confirm", body="Pat", url="/appointments/1/",
                     actions=[notify.Action("confirm", "Mark confirmed", "/appointments/1/#confirm")], users=[self.owner_user])
        self.deliver()
        [payload] = self.payloads()
        self.assertEqual(payload["actions"], [{"action": "confirm", "title": "Mark confirmed", "url": "/appointments/1/#confirm", "post": False}])

    def test_the_service_worker_shows_pushes_and_opens_their_screen_or_action(self):
        script = self.client.get(reverse("service-worker")).content.decode()
        for part in ('addEventListener("push"', "showNotification", 'addEventListener("notificationclick"', "event.action", "openWindow"):
            self.assertIn(part, script)


class WorkerTests(PushTestCase):
    def test_the_worker_checks_its_keys_and_sends(self):
        self.device(self.owner_user)
        notify.queue_test(self.owner_user, timezone.now())
        with mock.patch("messaging.quo.transport", return_value=(200, {"data": []})):
            call_command("calendar_worker", "--once", stdout=mock.MagicMock())
        state = State.get()
        self.assertIsNotNone(state.keys_checked_at)
        self.assertEqual(state.key_problem, "")
        self.assertEqual(len(self.service.pushes), 1)

    def test_without_the_private_key_it_sends_nothing(self):
        self.device(self.owner_user)
        notify.queue_test(self.owner_user, timezone.now())
        with override_settings(VAPID_PRIVATE_KEY=""), mock.patch("messaging.quo.transport", return_value=(200, {"data": []})):
            call_command("calendar_worker", "--once", stdout=mock.MagicMock())
        self.assertEqual(State.get().key_problem, "No VAPID_PRIVATE_KEY in the calendar worker.")
        self.assertEqual(self.service.pushes, [])


class SecretTests(SimpleTestCase):
    def test_only_the_calendar_worker_has_the_vapid_private_key(self):
        self.assertEqual(secrets_in("calendar-worker", ["VAPID_PRIVATE_KEY"]), [True])
        for service in ("app", "public"):
            self.assertEqual(secrets_in(service, ["VAPID_PRIVATE_KEY"]), [False], service)

    def test_the_control_app_code_never_reads_the_private_key(self):
        control = APP / "control"
        for path in control.rglob("*"):
            if path.suffix in {".py", ".html", ".js"} and path.is_file():
                self.assertNotIn("VAPID_PRIVATE_KEY", path.read_text(), path.relative_to(control))
