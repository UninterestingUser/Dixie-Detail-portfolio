"""What the job's screen shows that its fields don't say by themselves: the
notices that come first, and the log (decision 0179)."""

import datetime
from dataclasses import dataclass, field

from django.utils import timezone

from appointments import booking, day_of
from appointments.repricing import service_version
from calendars.models import CalendarFlag
from core import formats

from . import blocked_time
from .forms import condition_chips

HISTORY_SHOWN = 50


@dataclass
class LogEntry:
    """One line of the log: when, what, who, and the details under it."""

    at: datetime.datetime
    title: str
    who: object = None  # a user, or None for the system or someone gone
    kind: str = "change"  # change, override, calendar, time or email
    lines: list = field(default_factory=list)
    before: datetime.datetime = None
    after: datetime.datetime = None


def condition_words(job):
    """The job's condition as its chip says it, "1: Regular", or ""."""
    inputs = booking.inputs_from_appointment(job)
    if inputs is None or not inputs.condition_level:
        return ""
    chips, _ = condition_chips(service_version(job, booking.version_for(timezone.localdate(job.scheduled_start))))
    return dict(chips).get(inputs.condition_level, f"Level {inputs.condition_level}")


def flag_entry(flag, is_manager):
    """A calendar note. Only managers see a Time Off event's title (decision 0167)."""
    if flag.kind != CalendarFlag.Kind.CLASH:
        return LogEntry(flag.created_at, "Jobs calendar", kind="calendar", lines=[flag.detail])
    said = {
        CalendarFlag.Outcome.KEPT: "Kept.",
        CalendarFlag.Outcome.CLEARED: "No longer covers the job.",
    }.get(flag.outcome, "Covers this job.")
    if flag.outcome == CalendarFlag.Outcome.KEPT and flag.closed_by:
        said = f"Kept by {flag.closed_by}."
    return LogEntry(flag.created_at, f"Time Off: {flag.summary}" if is_manager else "Time off", kind="calendar", lines=[said])


def change_entry(record):
    """A change to the job: what changed, with any reason on a line under it
    (decision 0188)."""
    title, *under = (record.history_change_reason or "").split("\n")
    return LogEntry(record.history_date, day_of.change_words(title) or record.get_history_type_display(), record.history_user, lines=under)


def log(job, overrides, is_manager):
    """Overrides, calendar notes, changes to the times, receipts emailed and
    the job's own history in one list, newest first."""
    entries = [
        LogEntry(o.made_at, o.get_action_display() + (f" for {formats.short_when(o.start)}" if o.start else ""), o.made_by, "override",
                 [*(blocked_time.rule_text(rule, is_manager) for rule in o.rules_broken), f"Reason: {o.reason}"])
        for o in overrides
    ]
    entries += [flag_entry(flag, is_manager) for flag in job.calendar_flags.select_related("closed_by")]
    entries += [LogEntry(e.edited_at, day_of.WORDS.get(e.which, e.which), e.edited_by, "time", before=e.before, after=e.after)
                for e in job.visit_time_edits.select_related("edited_by")]
    entries += [LogEntry(email.sent_at, "Receipt emailed", email.sent_by, "email", [f"To {email.to}"])
                for email in job.receipt_emails.select_related("sent_by")]
    entries += [change_entry(r) for r in job.history.select_related("history_user").order_by("-history_date")[:HISTORY_SHOWN]]
    return sorted(entries, key=lambda entry: entry.at, reverse=True)
