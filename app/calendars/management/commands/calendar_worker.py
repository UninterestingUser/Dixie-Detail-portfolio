"""The calendar worker (decision 0098): runs for as long as the stack does,
in its own container. It also sends the texts (decision 0133).

Every few seconds it pushes the queued Jobs calendar changes. Every Time Off
check (5 minutes at launch) it copies the Time Off calendar, flags clashes
and checks the Jobs calendar for edits made in Google. The queue is in
PostgreSQL, so a restart loses nothing: a task a stopped worker held is
taken again once its claim runs out.

Every pass it also sends the queued texts that are due (messaging.outbox),
whether or not the calendars are connected. The texts' queue is in
PostgreSQL too. At its start and every 15 minutes it checks that the Quo key
works and records the result for the control app's Texts screen, which holds
no Quo key itself (messaging.status, decision 0135). Every 5 minutes it
queues the scheduled texts that are due, the reminders, advance reminders
and review requests (messaging.scheduled, decisions 0136 and 0169).

It sends the control app's push notifications too (notifications.notify,
decisions 0140 and 0148), with the VAPID private key only it holds: at its
start and every 15 minutes it checks the keys and records the result for
the Notifications screen; every 30 seconds it looks for new action
items, queues each person's morning digest at their own time, and to the
staff on today's jobs the time-to-leave, Arrived and Departed alerts; every
pass it sends what is due, whichever service queued it. From 6 AM it measures today's drives again
with traffic, once (appointments.day_of, decision 0141), which moves each
job's Drive to job block.

With QUO_CONTACTS_SYNC on, every 30 seconds it pushes the customer contacts
waiting for Quo, a few each pass, paced to leave room for the texts, and
each night at 3 AM it looks at every customer again (contacts.sync,
decision 0174). It logs only counts and customer IDs.
"""

import logging
import signal
import time

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.utils import timezone

from calendars import google, sync
from calendars.models import SyncState
from appointments import day_of
from contacts import sync as contact_sync
from messaging import outbox, scheduled, status
from notifications import notify
from scheduling.models import SchedulingSettings

log = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Push Jobs calendar changes and copy the Time Off calendar, until stopped."

    def add_arguments(self, parser):
        parser.add_argument("--every", type=float, default=5, help="Seconds between looks at the queue.")
        parser.add_argument("--once", action="store_true", help="Do one pass and stop (for tests).")

    def handle(self, *args, every, once, **options):
        self.stopping = False
        signal.signal(signal.SIGTERM, self.stop)
        signal.signal(signal.SIGINT, self.stop)
        last_round = last_quo_check = last_schedule = last_key_check = last_collect = last_contacts = None
        push_ready = False
        self.stdout.write("Calendar worker started" + ("" if google.connected() else "; the calendars are not connected, so it waits"))
        self.stdout.write(f"Texts: mode {settings.TEXTS_MODE}" + ("" if outbox.can_send() else "; no Quo key or business number, so queued texts wait"))
        self.stdout.write(f"Quo contacts: sync {settings.QUO_CONTACTS_SYNC}" + ("" if contact_sync.can_send() or not contact_sync.enabled() else "; no Quo key, so nothing is sent"))
        while not self.stopping:
            now = timezone.now()
            try:
                SyncState.objects.filter(pk=SyncState.get().pk).update(worker_seen_at=now)
                if google.connected():
                    with sync.calendar_lock():
                        report = sync.process_queue(now)
                    for error in report.errors:
                        self.stderr.write(f"Push failed, will retry: {error}")
                    minutes = SchedulingSettings.get().time_off_check_minutes
                    if last_round is None or (now - last_round).total_seconds() >= minutes * 60:
                        last_round = now
                        report = sync.check_round(now)
                        self.stdout.write(f"Calendar round: {report.line()}" + (f"; errors: {'; '.join(report.errors)}" if report.errors else ""))
            except Exception:  # noqa: BLE001 - keep running; the next pass tries again
                log.exception("Calendar worker pass failed")
            try:
                if last_quo_check is None or timezone.now() - last_quo_check >= status.CHECK_EVERY:
                    last_quo_check = timezone.now()
                    error = status.check_sending(last_quo_check)
                    if error:
                        self.stdout.write(f"Texts: Quo check failed: {error}")
            except Exception:  # noqa: BLE001 - keep running; the next check tries again
                log.exception("Quo check failed")
            try:
                if last_schedule is None or timezone.now() - last_schedule >= scheduled.RUN_EVERY:
                    last_schedule = timezone.now()
                    queued = scheduled.run(last_schedule)
                    if queued.reminders or queued.advance_reminders or queued.review_requests:
                        self.stdout.write(f"Texts: {queued.line()}")
            except Exception:  # noqa: BLE001 - keep running; the next run tries again
                log.exception("Scheduling texts failed")
            try:
                texts = outbox.send_due(timezone.now())
                if texts.sent or texts.blocked or texts.failed:
                    self.stdout.write(f"Texts: {texts.line()}")
            except Exception:  # noqa: BLE001 - keep running; the next pass tries again
                log.exception("Text sending pass failed")
            try:
                if last_key_check is None or timezone.now() - last_key_check >= notify.CHECK_EVERY:
                    last_key_check = timezone.now()
                    problem = notify.check_keys(last_key_check)
                    if problem or not push_ready:
                        self.stdout.write(f"Notifications: {problem or 'ready'}")
                    push_ready = not problem
                if last_collect is None or timezone.now() - last_collect >= notify.COLLECT_EVERY:
                    last_collect = timezone.now()
                    queued = notify.run(last_collect, sending=push_ready)
                    if queued.queued:
                        self.stdout.write(f"Notifications: {queued.queued} queued")
                if push_ready:
                    pushes = notify.deliver(timezone.now())
                    if pushes.sent or pushes.gone or pushes.failed:
                        self.stdout.write(f"Notifications: {pushes.line()}")
            except Exception:  # noqa: BLE001 - keep running; the next pass tries again
                log.exception("Notifications pass failed")
            try:
                if last_contacts is None or timezone.now() - last_contacts >= contact_sync.PASS_EVERY:
                    last_contacts = timezone.now()
                    report = contact_sync.run_pass(last_contacts)
                    if report is not None and report.anything:
                        self.stdout.write(f"Quo contacts: {report.line()}")
            except Exception:  # noqa: BLE001 - keep running; the next pass tries again
                log.exception("Quo contacts pass failed")
            try:
                measured = day_of.refresh_drives(timezone.now())
                if measured is not None:
                    self.stdout.write(f"Drives: {measured} of today's job(s) measured again")
            except Exception:  # noqa: BLE001 - keep running; tomorrow tries again
                log.exception("Morning drive refresh failed")
            if once:
                break
            self.sleep(every)
            # A connection the database dropped while it slept is opened again.
            close_old_connections()

    def stop(self, *args):
        self.stopping = True

    def sleep(self, seconds):
        end = time.monotonic() + seconds
        while not self.stopping and time.monotonic() < end:
            time.sleep(min(0.5, end - time.monotonic()))
