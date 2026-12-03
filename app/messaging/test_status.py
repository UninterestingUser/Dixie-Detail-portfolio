"""Whether texting through Quo works, as the calendar worker and the public
service record it, and as the control app, which holds neither Quo secret,
shows it (decision 0135). Every key, number and time is made up."""

import datetime
import io
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
from unittest import mock

import yaml
from django.conf import settings
from django.core.management import call_command
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from control.fixtures import JobsTestCase, local
from publicapi.testing import PublicClient

from . import status
from .models import Message, QuoStatus
from .testing import FakeQuo, post_webhook, received

SECRET = settings.QUO_WEBHOOK_SECRET
# The app folder (app/), where manage.py is.
APP = pathlib.Path(__file__).resolve().parent.parent
KEY = settings.QUO_API_KEY
# 9:15 AM Eastern on a made-up day.
NINE_FIFTEEN = local(datetime.date(2026, 12, 2), 9, 15)


def at(moment):
    return mock.patch("django.utils.timezone.now", return_value=moment)


class StatusTestCase(JobsTestCase):
    def setUp(self):
        super().setUp()
        self.fake = FakeQuo()
        patch = self.fake.patch()
        patch.start()
        self.addCleanup(patch.stop)

    def screen(self, moment):
        with at(moment):
            return self.client.get(reverse("texts-settings"))

    def alerts_page(self, moment):
        with at(moment):
            return self.client.get(reverse("alerts"))


class SendingTests(StatusTestCase):
    def test_before_the_worker_reports_the_screen_says_so(self):
        self.assertContains(self.screen(NINE_FIFTEEN), "Not checked yet: the calendar worker hasn&#x27;t reported")
        self.assertNotContains(self.alerts_page(NINE_FIFTEEN), "Texts can&#x27;t be sent")

    def test_a_working_key_shows_ready_with_the_time(self):
        self.assertEqual(status.check_sending(NINE_FIFTEEN), "")
        self.assertContains(self.screen(NINE_FIFTEEN + datetime.timedelta(minutes=29)), "Ready (checked 9:15 AM)")
        self.assertNotContains(self.alerts_page(NINE_FIFTEEN + datetime.timedelta(minutes=29)), "Texts can&#x27;t be sent")

    def test_the_check_is_a_read_that_sends_nothing_and_reaches_quo_each_time(self):
        status.check_sending(NINE_FIFTEEN)
        status.check_sending(NINE_FIFTEEN + status.CHECK_EVERY)
        self.assertEqual([call[:2] for call in self.fake.calls], [("GET", "/phone-numbers")] * 2)
        self.assertEqual(self.fake.sends, [])

    def test_a_check_older_than_30_minutes_is_stale_and_goes_on_alerts(self):
        status.check_sending(NINE_FIFTEEN)
        later = NINE_FIFTEEN + datetime.timedelta(minutes=31)
        self.assertContains(self.screen(later), "No check since 9:15 AM: the calendar worker may have stopped")
        self.assertContains(self.screen(later), "Last seen working 9:15 AM.")
        self.assertContains(self.alerts_page(later), "Texts can&#x27;t be sent")

    def test_a_key_quo_refuses_shows_the_error_and_when_it_last_worked(self):
        status.check_sending(NINE_FIFTEEN)
        with mock.patch("messaging.quo.transport", return_value=(401, {"title": "Unauthorized"})):
            error = status.check_sending(NINE_FIFTEEN + datetime.timedelta(minutes=15))
        self.assertEqual(error, "Quo answered 401: Unauthorized")
        page = self.screen(NINE_FIFTEEN + datetime.timedelta(minutes=16))
        self.assertContains(page, "Quo answered 401: Unauthorized Texts stay queued. Checked 9:30 AM. Last seen working 9:15 AM.")
        self.assertContains(self.alerts_page(NINE_FIFTEEN + datetime.timedelta(minutes=16)), "Texts can&#x27;t be sent")

    def test_quo_out_of_reach_shows_no_answer(self):
        with mock.patch("messaging.quo.transport", side_effect=status.quo.QuoError(None, "TimeoutError")):
            status.check_sending(NINE_FIFTEEN)
        self.assertContains(self.screen(NINE_FIFTEEN), "No answer from Quo: TimeoutError")
        self.assertContains(self.screen(NINE_FIFTEEN), "Never seen working.")

    def test_a_from_number_not_in_the_workspace_fails_the_check(self):
        with mock.patch("messaging.quo.transport", return_value=(200, {"data": []})):
            self.assertEqual(status.check_sending(NINE_FIFTEEN), "The from number isn't in this Quo workspace.")

    @override_settings(QUO_API_KEY="")
    def test_no_key_is_shown_but_isnt_on_alerts_while_the_worker_runs(self):
        status.check_sending(NINE_FIFTEEN)
        self.assertEqual(self.fake.calls, [])
        self.assertContains(self.screen(NINE_FIFTEEN), "No Quo key: the QUO_API_KEY secret is missing or empty.")
        self.assertNotContains(self.alerts_page(NINE_FIFTEEN), "Texts can&#x27;t be sent")
        # A worker that stops is listed all the same.
        self.assertContains(self.alerts_page(NINE_FIFTEEN + datetime.timedelta(minutes=31)), "Texts can&#x27;t be sent")

    def test_the_status_never_holds_the_key_even_if_quo_repeats_it(self):
        with mock.patch("messaging.quo.transport", return_value=(401, {"title": f"Bad key {KEY}"})):
            error = status.check_sending(NINE_FIFTEEN)
        self.assertNotIn(KEY, error)
        self.assertNotIn(KEY[:8], json.dumps(list(QuoStatus.objects.values().get(pk=1).values()), default=str))

    def test_the_worker_checks_as_it_starts(self):
        with at(NINE_FIFTEEN):
            call_command("calendar_worker", "--once", stdout=io.StringIO())
        row = QuoStatus.objects.get(pk=1)
        self.assertTrue(row.has_key)
        self.assertTrue(row.sending_ok)
        self.assertEqual(row.sending_checked_at, NINE_FIFTEEN)


class WebhookTests(StatusTestCase):
    def setUp(self):
        super().setUp()
        self.quo = PublicClient(origin=None, visitor="203.0.113.50")

    def deliver(self, moment, secret=SECRET):
        with at(moment), mock.patch("time.time", return_value=moment.timestamp()):
            return post_webhook(self.quo, received("Can you come at 9?"), secret)

    def test_none_received_yet(self):
        self.assertContains(self.screen(NINE_FIFTEEN), "None received yet.")

    def test_a_verified_delivery_shows_when(self):
        self.assertEqual(self.deliver(NINE_FIFTEEN).status_code, 200)
        self.assertContains(self.screen(NINE_FIFTEEN), "Last verified 9:15 AM")

    def test_a_failed_signature_shows_until_a_verified_one_comes(self):
        self.deliver(NINE_FIFTEEN)
        wrong = "whsec_" + "QW5vdGhlck1hZGVVcFNlY3JldA=="
        self.assertEqual(self.deliver(NINE_FIFTEEN + datetime.timedelta(minutes=5), secret=wrong).status_code, 401)
        page = self.screen(NINE_FIFTEEN + datetime.timedelta(minutes=6))
        self.assertContains(page, "The last one failed its signature check (signature doesn&#x27;t match, 9:20 AM). Last verified 9:15 AM.")
        self.deliver(NINE_FIFTEEN + datetime.timedelta(minutes=10))
        self.assertContains(self.screen(NINE_FIFTEEN + datetime.timedelta(minutes=11)), "Last verified 9:25 AM")

    def test_the_status_holds_no_body_number_or_secret(self):
        self.deliver(NINE_FIFTEEN)
        self.deliver(NINE_FIFTEEN, secret="whsec_" + "QW5vdGhlck1hZGVVcFNlY3JldA==")
        held = json.dumps(list(QuoStatus.objects.values().get(pk=1).values()), default=str)
        for leak in ("Can you come", "4235550142", SECRET, SECRET.removeprefix("whsec_")[:8]):
            self.assertNotIn(leak, held)

    def sent_text(self, moment):
        return Message.objects.create(
            direction=Message.Direction.OUTBOUND, kind=Message.Kind.BOOKING_CONFIRMATION, customer=self.customer,
            phone=self.customer.mobile, body="Dixie Detail: a made-up text.", status=Message.Status.SENT, sent_at=moment,
        )

    def test_a_text_sent_30_minutes_ago_with_no_verified_delivery_since_goes_on_alerts(self):
        self.sent_text(NINE_FIFTEEN)
        self.assertNotContains(self.alerts_page(NINE_FIFTEEN + datetime.timedelta(minutes=29)), "No delivery updates from Quo")
        self.assertContains(self.alerts_page(NINE_FIFTEEN + datetime.timedelta(minutes=31)), "No delivery updates from Quo")
        self.deliver(NINE_FIFTEEN + datetime.timedelta(minutes=32))
        self.assertNotContains(self.alerts_page(NINE_FIFTEEN + datetime.timedelta(minutes=33)), "No delivery updates from Quo")

    def test_a_delivery_before_the_text_was_sent_doesnt_count(self):
        self.deliver(NINE_FIFTEEN - datetime.timedelta(minutes=1))
        self.sent_text(NINE_FIFTEEN)
        self.assertContains(self.alerts_page(NINE_FIFTEEN + datetime.timedelta(minutes=31)), "No delivery updates from Quo")


@override_settings(QUO_API_KEY="", QUO_WEBHOOK_SECRET="")
class ControlAppHoldsNoSecretTests(StatusTestCase):
    def test_the_texts_screen_reads_the_services_status_without_either_secret(self):
        QuoStatus.objects.create(pk=1, has_key=True, sending_checked_at=NINE_FIFTEEN, sending_ok=True,
                                 sending_ok_at=NINE_FIFTEEN, webhook_verified_at=NINE_FIFTEEN - datetime.timedelta(minutes=3))
        page = self.screen(NINE_FIFTEEN + datetime.timedelta(minutes=1))
        self.assertContains(page, "Ready (checked 9:15 AM)")
        self.assertContains(page, "Last verified 9:12 AM")


def secrets_in(service, names):
    """[whether each named setting is set] as the production settings load
    them in this compose.yaml service, with every secret file of the stack
    present and filled with a made-up value."""
    compose = yaml.safe_load((pathlib.Path(settings.DATA_DIR).parent / "compose.yaml").read_text())
    config = compose["services"][service]
    with tempfile.TemporaryDirectory() as folder:
        for name in compose["secrets"]:
            (pathlib.Path(folder) / name.removeprefix("app_")).write_text(f"made-up-{name}")
        mounted = {entry["target"] for entry in config.get("secrets", [])}
        env = {"PATH": os.environ["PATH"], "DJANGO_SETTINGS_MODULE": "dixie.settings", "PYTHONPATH": str(APP)}
        for name, value in config.get("environment", {}).items():
            value = re.sub(r"\$\{[A-Z_]+:\?[^}]*\}", "made-up", str(value))
            value = re.sub(r"\$\{[A-Z_]+(:-[^}]*)?\}", "", value)
            if value.startswith("/run/secrets/"):
                target = value.removeprefix("/run/secrets/")
                # Docker mounts only the service's own secrets.
                value = str(pathlib.Path(folder) / target) if target in mounted else "/nonexistent/" + target
            env[name] = value
        code = "from django.conf import settings; print(" + ", ".join(f"bool(settings.{name})" for name in names) + ")"
        out = subprocess.run([sys.executable, "-c", code], env=env, cwd=APP, capture_output=True, text=True, check=True).stdout.split()
    return [word == "True" for word in out]


class SecretsTests(SimpleTestCase):
    def test_the_control_app_code_never_reads_a_quo_secret(self):
        control = APP / "control"
        for path in control.rglob("*"):
            if path.suffix in {".py", ".html"} and path.is_file():
                text = path.read_text()
                for name in ("QUO_API_KEY", "QUO_WEBHOOK_SECRET", "can_send"):
                    self.assertNotIn(name, text, f"{path.relative_to(control)} uses {name}")

    def settings_of(self, service):
        """(has the Quo key, has the webhook secret) in this service."""
        return tuple(secrets_in(service, ["QUO_API_KEY", "QUO_WEBHOOK_SECRET"]))

    def test_the_control_app_service_has_neither_quo_secret(self):
        self.assertEqual(self.settings_of("app"), (False, False))

    def test_only_the_calendar_worker_has_the_key_and_only_the_public_service_the_webhook_secret(self):
        self.assertEqual(self.settings_of("calendar-worker"), (True, False))
        self.assertEqual(self.settings_of("public"), (False, True))
