---
id: 169
title: "An advance reminder days before a job booked well ahead"
summary: "The scheduler texts an advance reminder 5 days before a job that got its date at least 14 days ahead, at the reminder time; the day-before reminder is unchanged, and the days, lead time and switch are settings."
date: 2026-12-11
area: texting
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-12-11
supersedes: []
superseded_by: []
related: [app/messaging/scheduled.py, app/messaging/models.py, app/messaging/templates.py, app/messaging/outbox.py, app/control/text_views.py, data/message-templates.yaml, docs/reference/text-messages.md, docs/reference/control-app.md, docs/guides/booking-a-job.md, docs/decisions/0136-the-reminder-and-the-review-request.md, docs/decisions/0139-reply-stop-to-stop-texts-and-stop-on-needs-you.md, docs/decisions/0142-quiet-hours-by-trigger.md]
---

# 0169: An advance reminder days before a job booked well ahead

**Status:** accepted · **Date:** 2026-12-11 · **Area:** texting

## Context

A customer who books weeks ahead hears nothing between the booking confirmation and the reminder the evening before ([decision 0136](0136-the-reminder-and-the-review-request.md)). By then it is too late to reschedule without losing the day. A text a few days earlier gives them time to change it. A job booked only days ahead doesn't need one: the booking confirmation is still fresh.

## Decision

- **A new scheduled text,** the advance reminder (kind `advance_reminder`). The scheduler queues it at the reminder time (`TextSchedule.reminder_time`, 5 PM Eastern) on the day `advance_days_before` days before the job (Eastern), for each booked job whose lead time is at least `advance_min_lead_days`. None is queued in quiet hours.
- **Lead time** runs from when the job got its current date to that date, in Eastern days. Booking the job sets its date, and so does moving it to another day. A new time on the same day doesn't. It is read from the job's change history, like the day-before reminder's check, but by date rather than by start (`scheduled.date_set_at`). Maintenance series visits count like any other job, each from when it was booked.
- **Once per start:** its schedule key is `advance:` and the job's start, so running the scheduler twice queues it once. A job moved to another day gets its own check for the new day.
- **At send time** it is skipped, with the reason on the job's **Texts**, when:
  - the advance reminder is switched off;
  - the job is no longer booked, or its time has passed;
  - the job has moved since it was queued;
  - the job is tomorrow or sooner, which the day-before reminder covers;
  - it no longer qualifies, such as a job moved away and back, whose date was set again too recently.
- **The settings,** on `TextSchedule`, edited by managers on **Admin, Texts** with change history:
  - `advance_on`, on by default;
  - `advance_days_before`, 5 by default, refused under 2;
  - `advance_min_lead_days`, 14 by default.
  The minimum lead time must be more than the days before. Otherwise a job booked or moved within the window could still qualify after its advance reminder's day had passed.
- **The wording** is in `data/message-templates.yaml`, copied into the database by a data migration. Like the reminder, it ends with the STOP line, an unconfirmed job's text gets "Reply YES to confirm." (`confirm_line`), it needs appointment-text consent, and it waits out quiet hours. It may use the reminder's placeholders, `{prep}` included. It is edited, previewed and length-checked like the other templates. A preparation note is checked against it too, when its wording uses `{prep}`. Starting text:
  > Dixie Detail: Just a heads-up, your {service} is coming up on {date}, arriving at {time}, at {street}. Need to change it? Call or text {phone}. Reply STOP to stop texts.
- **The day-before reminder is unchanged** and still goes.

## Consequences

- A job booked 30 days ahead gets three scheduled texts before it: the booking confirmation, the advance reminder 5 days before, and the reminder the evening before.
- The job page has no status line for the day-before reminder; it lists each queued, sent or blocked text with its reason under **Texts**. The advance reminder shows there the same way, so no new status line was added.
- Changing the days or the lead time applies from the scheduler's next run. An advance reminder already queued still goes, unless the job no longer meets the new minimum lead time.
