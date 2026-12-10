"""Push notifications (decisions 0140 and 0148): Web Push encryption against
RFC 8291's example, VAPID, the Notifications screen and its settings and
log, action items, new appointments, changes and cancellations made in the
control app, who is told and who isn't (and why), grouping, what a lock
screen may show, expired devices and the morning digest. The website's,
Quo's and offline requests' triggers are in test_triggers. The push service
is replaced throughout (webpush.transport); each test device has a made-up
key pair, so the tests decrypt what was sent. Every name, number and key is
made up."""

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
from pricebook.models import Service
from messaging.models import Message
from messaging.test_status import secrets_in

from . import notify, webpush
from .models import Announced, Log, Pending, Preference, State, Subscription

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
        """The worker's look for new action items, as a Report. Not run(),
        whose digest would go too, whatever the time the tests run at."""
        return notify.Report(queued=notify.collect(at or self.now))

    def deliver(self, at=None):
        return notify.deliver(at or self.now)

    def after_window(self):
        return self.now + notify.GROUP_WINDOW

    def job(self, customer=None, days=10, hour=8, crew=()):
        """A job booked without a notification (booking.book alone), with crew assigned."""
        job = booking.book(customer or self.customer, self.vehicle, local(open_day(days), hour),
                           booking.JobInputs(self.full_detail, self.crossover, self.two_rows, 1), address=self.address)
        for member in crew:
            job.assignments.create(staff_member=member)
        return job

    def reply(self, text="Can you come at 9 instead? Call me at 423-555-0177", customer=None, kind=Message.Kind.REPLY):
        customer = customer or self.customer
        return Message.objects.create(customer=customer, kind=kind, direction=Message.Direction.INBOUND,
                                      phone=customer.mobile, body=text, status=Message.Status.RECEIVED)

    def stop(self, customer=None):
        return self.reply("STOP", customer=customer, kind=Message.Kind.OPT_OUT)

    def logged(self, user=None, **filters):
        return list(Log.objects.filter(user=user, **filters).order_by("pk").values_list("title", "outcome", "reason"))


class ActionItemTests(PushTestCase):
    """New action items on Alerts, found by the worker, to everyone."""

    def test_an_item_notifies_and_opens_its_screen(self):
        self.device(self.owner_user)
        self.stop()
        self.collect()
        self.deliver(self.after_window())
        [payload] = self.payloads()
        self.assertEqual((payload["title"], payload["body"]), ("Customer replied STOP", "Pat"))
        self.assertEqual(payload["url"], reverse("alert-text", args=[Message.objects.get(kind=Message.Kind.OPT_OUT).pk]))
        self.assertEqual(self.logged(self.owner_user), [("Customer replied STOP", "sent", "")])

    def test_a_test_record_notifies_marked_test(self):
        """The bug of 2026-12-02: a test booking's "Call to confirm" queued nothing."""
        self.device(self.owner_user)
        job = self.job()
        Appointment.objects.filter(pk=job.pk).update(
            is_test=True, confirmation=Appointment.Confirmation.UNCONFIRMED, unconfirmed_reason=Appointment.UnconfirmedReason.CALL)
        self.assertEqual(self.collect().queued, 1)
        self.deliver(self.after_window())
        [payload] = self.payloads()
        self.assertEqual(payload["title"], "Call to confirm (test)")

    def test_ten_items_in_a_minute_make_one_notification(self):
        self.device(self.owner_user)
        for number in range(10):
            customer = Customer.objects.create(first_name=f"Name{number}", last_name="Example", mobile=f"42355502{number:02d}")
            self.stop(customer=customer)
            self.collect(self.now + datetime.timedelta(seconds=5 * number))
            self.deliver(self.now + datetime.timedelta(seconds=5 * number))
        self.assertEqual(self.service.pushes, [])
        self.deliver(self.after_window())
        [payload] = self.payloads()
        self.assertEqual(payload["title"], "10 action items")
        lines = payload["body"].split("\n")
        self.assertEqual(lines[0], "Customer replied STOP: Name0")
        self.assertEqual(len(lines), notify.LINES + 1)
        self.assertEqual(lines[-1], "and 6 more")
        # Every one an action item: the notification opens Alerts.
        self.assertEqual(payload["url"], reverse("alerts"))

    def test_appointments_and_items_together(self):
        self.device(self.owner_user)
        notify.appointment_booked(self.job(crew=[self.owner]), now=self.now)
        self.stop()
        self.collect()
        self.deliver(self.after_window())
        [payload] = self.payloads()
        self.assertEqual(payload["title"], "1 new appointment, 1 action item")

    def test_an_item_handled_before_it_goes_is_dropped(self):
        self.device(self.owner_user)
        reply = self.stop()
        self.collect()
        Message.objects.filter(pk=reply.pk).update(handled_at=self.now)
        self.collect(self.now + datetime.timedelta(seconds=30))
        self.deliver(self.after_window())
        self.assertEqual(self.service.pushes, [])
        self.assertFalse(Pending.objects.exists())
        self.assertEqual(self.logged(self.owner_user), [("Customer replied STOP", "not_sent", "Handled before it went")])

    def test_an_item_that_comes_back_is_announced_again(self):
        self.device(self.owner_user)
        reply = self.stop()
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
        self.stop()
        self.assertEqual(self.collect().queued, 0)
        self.assertEqual(Announced.objects.count(), 1)
        self.collect(self.now + datetime.timedelta(seconds=30))
        self.deliver(self.after_window() + datetime.timedelta(minutes=5))
        self.assertEqual(self.service.pushes, [])

    def test_without_working_keys_nothing_is_queued_and_nothing_old_is_announced_later(self):
        self.device(self.owner_user)
        self.stop()
        self.assertEqual(notify.run(self.now, sending=False).queued, 0)
        self.assertFalse(Pending.objects.exists())
        self.collect(self.after_window())
        self.deliver(self.after_window() + notify.GROUP_WINDOW)
        self.assertEqual(self.service.pushes, [])

    def test_an_ordinary_text_is_not_an_action_item_push(self):
        self.device(self.owner_user)
        Preference.objects.create(user=self.owner_user, texts=True)
        self.reply()
        self.assertEqual(self.collect().queued, 0)

    def test_a_push_too_old_to_send_is_dropped_and_logged(self):
        self.device(self.owner_user)
        notify.queue_test(self.owner_user, self.now)
        self.deliver(self.now + datetime.timedelta(seconds=notify.TTL[Pending.Category.TEST] + 1))
        self.assertEqual(self.service.pushes, [])
        [(_, outcome, reason)] = self.logged(self.owner_user)
        self.assertEqual((outcome, reason), ("not_sent", "Too old by the time the calendar worker could send it"))


class WhoIsNotifiedTests(PushTestCase):
    def test_each_person_with_a_device_on_each_of_their_devices(self):
        self.device(self.owner_user, "owner-phone")
        self.device(self.owner_user, "owner-laptop")
        self.device(self.helper_user, "helper-phone")
        self.stop()
        self.collect()
        self.deliver(self.after_window())
        self.assertEqual(sorted(endpoint for endpoint, _, _ in self.received()),
                         [FCM + "helper-phone", FCM + "owner-laptop", FCM + "owner-phone"])

    def test_a_kind_turned_off_isnt_sent_and_says_why(self):
        self.device(self.owner_user)
        Preference.objects.create(user=self.owner_user, action_items=False)
        self.stop()
        notify.appointment_booked(self.job(crew=[self.owner]), now=self.now)
        self.collect()
        self.deliver(self.after_window())
        [payload] = self.payloads()
        self.assertEqual(payload["title"], "New appointment")
        self.assertIn(("Customer replied STOP", "not_sent", "New action items is off"), self.logged(self.owner_user))

    def test_no_device_no_push(self):
        self.stop()
        self.assertEqual(self.collect().queued, 0)
        self.assertEqual(self.logged(self.owner_user), [("Customer replied STOP", "not_sent", "No device turned on")])

    def test_a_signed_out_for_good_person_gets_none(self):
        self.device(self.helper_user)
        get_user_model().objects.filter(pk=self.helper_user.pk).update(is_active=False)
        self.stop()
        self.assertEqual(self.collect().queued, 0)
        self.assertEqual(self.logged(self.helper_user), [])

    def test_a_job_with_nobody_assigned_goes_to_the_default_staff(self):
        from scheduling.models import SchedulingSettings

        self.device(self.helper_user)
        SchedulingSettings.get()
        SchedulingSettings.objects.filter(pk=1).update(default_staff=self.helper)
        notify.appointment_booked(self.job(), now=self.now)
        self.deliver(self.after_window())
        self.assertEqual(self.payloads()[0]["title"], "New appointment")

    def test_with_no_account_on_the_job_the_managers_are_told_whose_it_is(self):
        """2026-12-09: the owner's staff record had no account, and every
        alert for the day's job was logged as not sent."""
        self.device(self.owner_user, "owner")
        self.device(self.helper_user, "helper")
        notify.appointment_booked(self.job(crew=[self.second_helper]), now=self.now)
        self.deliver(self.after_window())
        [(endpoint, payload, _)] = self.received()
        self.assertEqual(endpoint, FCM + "owner", "managers only")
        self.assertTrue(payload["body"].startswith("Assigned to Helper Two: Pat, Full Detail, "), payload["body"])
        entry = Log.objects.get()
        self.assertEqual((entry.user, entry.outcome, entry.to_managers),
                         (self.owner_user, "sent", "Helper Two has no control app account"))
        self.assertContains(self.client.get(reverse("notifications")),
                            "sent to managers, 1 device: Helper Two has no control app account")

    def test_a_superuser_whose_own_staff_record_lost_its_account_is_told(self):
        self.owner.user = None
        self.owner.save()
        get_user_model().objects.filter(pk=self.owner_user.pk).update(is_superuser=True)
        self.device(self.owner_user)
        notify.appointment_booked(self.job(crew=[self.owner]), now=self.now)
        self.deliver(self.after_window())
        self.assertTrue(self.payloads()[0]["body"].startswith("Assigned to Owner Person: "))

    def test_todays_job_alerts_go_to_the_managers_too(self):
        self.device(self.owner_user)
        job = self.job(crew=[self.second_helper])
        notify.job_alerts(job.scheduled_start)
        entry = Log.objects.get(category=Pending.Category.ARRIVED)
        self.assertEqual((entry.user, entry.outcome, entry.to_managers),
                         (self.owner_user, "queued", "Helper Two has no control app account"))
        self.assertTrue(entry.body.startswith("Assigned to Helper Two: Pat's Full Detail at "), entry.body)

    def test_a_manager_with_that_kind_off_isnt_told(self):
        self.device(self.owner_user)
        Preference.objects.create(user=self.owner_user, bookings=False)
        notify.appointment_booked(self.job(crew=[self.second_helper]), now=self.now)
        self.assertEqual(self.logged(self.owner_user), [("New appointment", "not_sent", "New appointments is off")])

    def test_with_nobody_assigned_and_no_default_account_the_managers_are_told(self):
        from scheduling.models import SchedulingSettings

        self.device(self.owner_user)
        notify.appointment_booked(self.job(), now=self.now)
        SchedulingSettings.get()
        SchedulingSettings.objects.filter(pk=1).update(default_staff=self.second_helper)
        notify.appointment_booked(self.job(days=12), now=self.now)
        self.assertEqual(list(Log.objects.order_by("pk").values_list("outcome", "to_managers")), [
            ("queued", "Nobody is assigned to the job and there is no default staff member"),
            ("queued", "Nobody is assigned to the job, and Helper Two has no control app account (the default staff member)"),
        ])

    def test_with_no_manager_either_the_reason_is_logged(self):
        get_user_model().objects.filter(pk=self.owner_user.pk).update(is_active=False)
        notify.appointment_booked(self.job(crew=[self.second_helper]), now=self.now)
        entry = Log.objects.get()
        self.assertEqual((entry.user, entry.outcome, entry.reason, entry.to_managers),
                         (None, "not_sent", "There is no manager to tell", "Helper Two has no control app account"))

    def test_someone_assigned_without_an_account(self):
        self.device(self.owner_user)
        job = self.job(crew=[self.second_helper])
        notify.assigned(job, [self.second_helper], now=self.now)
        entry = Log.objects.get()
        self.assertEqual((entry.title, entry.user, entry.outcome), ("Staff assigned", self.owner_user, "queued"))
        # Someone else on the job has an account: logged, not sent.
        job.assignments.create(staff_member=self.helper)
        notify.assigned(job, [self.second_helper], now=self.now)
        self.assertEqual(self.logged(None), [("Staff assigned", "not_sent", "Helper Two has no control app account")])


class ControlAppTests(PushTestCase):
    """New appointments, changes and cancellations made in the control app,
    to the job's assigned staff, never to whoever made them."""

    def setUp(self):
        super().setUp()
        self.device(self.owner_user, "owner")
        self.device(self.helper_user, "helper")
        self.helper.authorizations.create(service=self.full_detail)
        self.day = open_day(14)

    def helper_payloads(self, at=None):
        self.deliver(at or timezone.now() + notify.GROUP_WINDOW)
        found = [payload for endpoint, payload, _ in self.received() if endpoint == FCM + "helper"]
        self.service.pushes.clear()
        return found

    def when(self, moment):
        local_time = timezone.localtime(moment)
        return f"{local_time:%a %b} {local_time.day}, {local_time:%-I:%M %p}"

    def test_a_booking_tells_the_assigned_staff_but_not_whoever_booked_it(self):
        from scheduling.models import SchedulingSettings

        SchedulingSettings.get()
        SchedulingSettings.objects.filter(pk=1).update(default_staff=self.helper)
        response = self.client.post(reverse("appointment-new", args=[self.customer.pk]), self.booking_data(self.day))
        self.assertEqual(response.status_code, 302, response.content)
        job = Appointment.objects.get()
        [payload] = self.helper_payloads()
        self.assertEqual((payload["title"], payload["body"]), ("New appointment", f"Pat, Full Detail, {self.when(job.scheduled_start).rsplit(',', 1)[0]}"))
        SchedulingSettings.objects.filter(pk=1).update(default_staff=self.owner)
        # The day after the first job's: open_day(15) is that same Monday
        # when the tests run on a Sunday.
        next_day = open_day((self.day - timezone.localdate()).days + 1)
        response = self.client.post(reverse("appointment-new", args=[self.customer.pk]), self.booking_data(next_day))
        self.assertEqual(response.status_code, 302, response.content)
        self.assertEqual(self.helper_payloads(), [])
        self.assertEqual(self.logged(self.owner_user)[-1], ("New appointment", "not_sent", "You booked it yourself"))

    def test_assigning_someone_tells_them(self):
        job = self.job(days=14, crew=[self.owner])
        self.client.post(reverse("appointment-staff", args=[job.pk]), {"staff": [self.owner.pk, self.helper.pk]})
        [payload] = self.helper_payloads()
        self.assertEqual(payload["title"], "Assigned to you")
        # Saving the same crew again tells nobody.
        self.client.post(reverse("appointment-staff", args=[job.pk]), {"staff": [self.owner.pk, self.helper.pk]})
        self.assertEqual(self.helper_payloads(), [])

    def test_a_move_shows_the_old_time_then_the_new(self):
        job = self.job(days=14, crew=[self.owner, self.helper])
        old = job.scheduled_start
        later = open_day(15)
        self.client.post(reverse("appointment-edit", args=[job.pk]), self.booking_data(later, time="08:30", crew_size="1"))
        job.refresh_from_db()
        self.assertNotEqual(job.scheduled_start, old)
        [payload] = self.helper_payloads()
        self.assertEqual(payload["title"], "Appointment changed")
        self.assertEqual(payload["body"].split("\n")[1], f"{self.when(old)} \u2192 {self.when(job.scheduled_start)}")
        self.assertEqual(self.logged(self.owner_user)[-1], ("Appointment changed", "not_sent", "You made the change yourself"))

    def test_a_service_change_shows_the_old_service_then_the_new(self):
        exterior = Service.objects.get(name="Exterior Only")
        self.helper.authorizations.create(service=exterior)
        job = self.job(days=14, crew=[self.helper])
        start = timezone.localtime(job.scheduled_start)
        self.client.post(reverse("appointment-edit", args=[job.pk]), self.booking_data(
            start.date(), service=exterior.pk, condition_level="", crew_size="1", reason="Customer asked"))
        [payload] = self.helper_payloads()
        self.assertEqual(payload["body"].split("\n")[1:], ["Full Detail \u2192 Exterior Only"])

    def test_a_cancellation_is_a_change(self):
        job = self.job(days=14, crew=[self.helper])
        self.client.post(reverse("appointment-cancel", args=[job.pk]), {"cancel": "customer"})
        [payload] = self.helper_payloads()
        self.assertEqual(payload["title"], "Appointment canceled")
        self.assertEqual(payload["body"].split("\n")[1], "Booked \u2192 Canceled")

    def test_a_change_to_anything_else_tells_nobody(self):
        job = self.job(days=14, crew=[self.helper])
        start = timezone.localtime(job.scheduled_start)
        self.client.post(reverse("appointment-edit", args=[job.pk]), self.booking_data(start.date(), crew_size="1", notes="Dog in the yard"))
        job.refresh_from_db()
        self.assertEqual(job.notes, "Dog in the yard")
        self.assertEqual(self.helper_payloads(), [])

    def test_the_appointment_changes_setting(self):
        Preference.objects.create(user=self.helper_user, changes=False)
        job = self.job(days=14, crew=[self.helper])
        self.client.post(reverse("appointment-cancel", args=[job.pk]), {"cancel": "business"})
        self.assertEqual(self.helper_payloads(), [])
        self.assertEqual(self.logged(self.helper_user)[-1], ("Appointment canceled", "not_sent", "Appointment changes is off"))


class LockScreenTests(PushTestCase):
    def test_only_first_name_service_and_date(self):
        self.device(self.owner_user)
        customer = Customer.objects.create(first_name="Alexandra", last_name="Lastname", mobile="4235550188", email="made-up@example.com")
        Address.objects.create(customer=customer, line1="12345 Long Example Mountain Road", city="Calhoun", state="TN", zip_code="37309")
        job = self.job(customer, crew=[self.owner])
        notify.appointment_booked(job, now=self.now)
        Preference.objects.create(user=self.owner_user, texts=True)
        notify.text_received(self.reply("Please use the side gate code 4417, my number is 423-555-0177", customer=customer), now=self.now)
        self.deliver(self.after_window())
        [(_, payload, headers)] = self.received()
        self.assertEqual(payload["title"], "1 new appointment, 1 new text")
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
        Preference.objects.create(user=self.owner_user, texts=True)
        message = Message.objects.create(kind=Message.Kind.REPLY, direction=Message.Direction.INBOUND, phone="4235550166",
                                         body="Who is this?", status=Message.Status.RECEIVED)
        notify.text_received(message, now=self.now)
        self.deliver(self.after_window())
        [payload] = self.payloads()
        self.assertEqual((payload["title"], payload["body"]), ("New text message", "A number not on record"))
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

    def test_no_open_alerts_no_alerts_line(self):
        self.job(self.day, 9)
        notify.digest(self.seven)
        self.deliver(self.seven)
        [payload] = self.payloads()
        self.assertEqual(payload["body"], "Pat, Full Detail")
        self.assertNotIn("Alerts", payload["body"])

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
        # Both of Jordan's jobs are to call and confirm: open action items.
        self.assertEqual(payload["body"], f"Pat, Full Detail\nUnconfirmed: Jordan, Full Detail, {start:%a %b} {start.day}\nAlerts: 2 open")
        self.assertEqual(payload["url"], reverse("schedule"))
        self.assertEqual(payload["tag"], "digest")
        # Once a day.
        self.assertEqual(notify.digest(self.seven + datetime.timedelta(hours=1)), 0)

    def test_each_person_at_their_own_time(self):
        self.device(self.helper_user, "helper")
        Preference.objects.create(user=self.helper_user, digest_time=datetime.time(5, 30))
        self.job(self.day, 9)
        self.assertEqual(notify.digest(local(self.day, 5, 29)), 0)
        self.assertEqual(notify.digest(local(self.day, 5, 30)), 1, "the helper's, at 5:30")
        self.assertEqual(notify.digest(local(self.day, 6, 59)), 0)
        self.assertEqual(notify.digest(self.seven), 1, "the owner's, at 7:00")

    def test_a_day_without_jobs_still_has_one(self):
        self.assertEqual(notify.digest(self.seven), 1)
        self.deliver(self.seven)
        [payload] = self.payloads()
        self.assertEqual((payload["title"], payload["body"]), ("No jobs today", ""))

    def test_test_jobs_are_in_it_marked_test(self):
        job = self.job(self.day, 9)
        Appointment.objects.filter(pk=job.pk).update(is_test=True)
        notify.digest(self.seven)
        self.deliver(self.seven)
        self.assertEqual(self.payloads()[0]["body"], "Pat, Full Detail (test)")

    def test_a_missed_digest_still_goes_until_noon_but_not_after(self):
        self.job(self.day, 13)
        self.assertEqual(notify.digest(local(self.day, 12, 1)), 0)
        self.assertEqual(notify.digest(local(self.day, 11, 59)), 1)

    def test_turned_off(self):
        self.job(self.day, 9)
        Preference.objects.create(user=self.owner_user, digest=False)
        self.assertEqual(notify.digest(self.seven), 0)
        self.assertEqual(self.logged(self.owner_user), [("Today: 1 job", "not_sent", "Morning digest is off")])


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
        self.assertContains(page, "Turn on for this device")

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
        self.client.post(reverse("notifications"), {"bookings": "on", "digest": "on", "digest_time": "05:30:00", "texts": "on"})
        preference = Preference.objects.get(user=self.owner_user)
        self.assertEqual(
            (preference.bookings, preference.changes, preference.action_items, preference.digest, preference.job_alerts, preference.texts),
            (True, False, False, True, False, True))
        self.assertEqual(preference.digest_time, datetime.time(5, 30))
        self.assertFalse(Preference.objects.filter(user=self.helper_user).exists())

    def test_the_settings_in_order_with_their_defaults(self):
        page = self.client.get(reverse("notifications")).content.decode()
        headings = ["New appointments", "Appointment changes", "New action items", "Morning digest at", "Today&#x27;s job alerts", "SMS text notifications"]
        self.assertEqual(sorted(headings, key=page.index), headings)
        self.assertNotIn("(optional)", page)
        for name in ("bookings", "changes", "action_items", "digest", "job_alerts"):
            self.assertRegex(page, f'name="{name}"[^>]*checked', name)
        self.assertNotRegex(page, 'name="texts"[^>]*checked')
        self.assertIn('<option value="07:00:00" selected>7:00</option>', page)
        self.assertIn('<option value="01:00:00">1:00</option>', page)
        self.assertIn('<option value="10:00:00">10:00</option>', page)
        self.assertNotIn("10:30", page)
        self.assertNotIn(" AM<", page)
        self.assertIn("Includes service changes, date/time changes and cancellations.", page)

    def test_the_digest_time_is_grayed_out_while_the_digest_is_off_and_kept(self):
        Preference.objects.create(user=self.owner_user, digest=False, digest_time=datetime.time(6, 0))
        page = self.client.get(reverse("notifications")).content.decode()
        self.assertRegex(page, r'<select name="digest_time"[^>]*disabled')
        self.client.post(reverse("notifications"), {"bookings": "on"})
        self.assertEqual(Preference.objects.get(user=self.owner_user).digest_time, datetime.time(6, 0))

    def test_the_last_pushes_and_the_ones_not_sent_are_listed(self):
        self.device(self.owner_user)
        notify.queue_test(self.owner_user, self.now)
        self.deliver()
        Preference.objects.create(user=self.owner_user, action_items=False)
        self.stop()
        self.collect()
        notify.appointment_booked(self.job(), now=self.now)
        page = self.client.get(reverse("notifications"))
        self.assertContains(page, "Your last notifications")
        self.assertContains(page, "Test notification")
        self.assertContains(page, "sent to 1 device")
        self.assertContains(page, "Customer replied STOP")
        self.assertContains(page, "New action items is off")
        self.assertContains(page, "Nobody is assigned to the job and there is no default staff member")
        # Only this person's.
        self.client.force_login(self.helper_user)
        page = self.client.get(reverse("notifications"))
        self.assertNotContains(page, "Test notification")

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
        self.assertContains(self.client.get(reverse("settings")), reverse("notifications"))


class ActionTests(PushTestCase):
    """Buttons on a notification, a general feature for Step 4."""

    def test_actions_go_with_the_push(self):
        self.device(self.owner_user)
        notify.send(Pending.Category.TEST, title="Call to confirm", body="Pat", url="/appointments/1/", now=self.now,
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
        # Only the test push: the morning digest may be due when the tests run.
        Preference.objects.create(user=self.owner_user, digest=False)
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
