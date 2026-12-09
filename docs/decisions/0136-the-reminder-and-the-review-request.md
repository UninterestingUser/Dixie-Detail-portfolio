---
id: 136
title: "A scheduler queues the evening-before reminder, with preparation notes, and one review request after a completed job"
summary: "The calendar worker queues reminders at 5 PM the evening before and review requests 2 hours after completion, once each by a unique key, through the outbox; timing, switches and notes are control-app settings."
date: 2026-11-26
area: texting
status: superseded
audience: [owner, developer]
visibility: internal
updated: 2026-12-08
supersedes: []
superseded_by: [docs/decisions/0163-request-google-review-per-customer.md]
related: [app/messaging/scheduled.py, app/messaging/templates.py, app/messaging/models.py, app/control/text_views.py, data/message-templates.yaml, docs/reference/text-messages.md, docs/reference/control-app.md, docs/decisions/0133-texting-through-quo.md, docs/decisions/0134-text-parts-counted-by-encoding.md, docs/decisions/0112-confirming-bookings-from-new-customers.md]
---

# 0136: A scheduler queues the evening-before reminder, with preparation notes, and one review request after a completed job

**Status:** superseded in part by [0163](0163-request-google-review-per-customer.md): the job's switch is now "Request Google review", checked by default, and a customer's own "Request Google review" switch is a new condition; the rest stands · **Date:** 2026-11-26 · **Area:** texting

## Context

Phase 4, Step 2 adds the two texts that go on a schedule rather than when someone acts: the reminder the evening before a job, and the review request after one. Both use Step 1's outbox and its checks ([decision 0133](0133-texting-through-quo.md)). A reminder sent twice, for the wrong time, or "tomorrow" on the day itself, and a review request to a monthly maintenance customer every month, are the harms to avoid.

## Decision

- **The scheduler** (`messaging.scheduled`) runs in the calendar worker every 5 minutes and only queues; the outbox still checks the mode, STOP, consent, duplicates and quiet hours before each send, and the job's page shows why one wasn't sent. Each scheduled text carries a schedule key, unique with its job and kind in the database, so running the scheduler twice, or two at once, never queues a text twice.
- **The reminder:**
  - When: from the reminder time (5 PM Eastern) on the evening before, for every booked job the next day.
  - Content: the service, the day and date, the arrival time, the street only, and the preparation notes. The scheduling rules have an arrival time, not a window (decision 0133), so the reminder gives the time.
  - Booked or moved late: a job booked, or moved to its time, after that day's reminder time gets none, since its booking confirmation or change notice has just told the customer. When the job got its time is read from its change history.
  - The key is the job's start. A job moved to another day gets its reminder the evening before the new day, and a reminder queued for the old time isn't sent.
  - Never "tomorrow" on the day itself: none is queued in quiet hours, and one held past midnight isn't sent, because it would say "tomorrow" on the day of the job.
  - Unconfirmed jobs: an unconfirmed job's reminder has "Reply YES to confirm." before the STOP line, and a YES confirms it as in Step 1 ([decision 0112](0112-confirming-bookings-from-new-customers.md)). The STOP line stays, as the reminder's registration sample has it.
- **Preparation notes** (`PreparationNote`, with change history, edited by managers on **Account, Texts, Text wording**).
  - There are five notes: Full Detail (which Monthly and Quarterly Maintenance use too), Interior Only, Exterior Only, Paint Correction (1-Step and 2-Step), and a general note for every other main service, including any added later.
  - The data file lists which services each note covers.
  - Add-ons change nothing. A job with two main services gets both notes, in line order.
  - Saving checks a note like wording: punctuation is made plain, braces are refused, and the whole reminder, for an unconfirmed job, with long sample details and this note, must stay within two parts. The screen previews that whole reminder.
  - The reminder's own wording is checked with the longest note.
  - The starting notes are short placeholders, marked in the control app until replaced.
- **The review request:**
  - When: queued when a job is marked completed, due 2 hours later. When that falls in quiet hours it waits until 10 AM.
  - Link: it gives `GOOGLE_REVIEW_URL`, an `.env` setting that defaults to the business profile's review link.
  - Once per job, and only for a job completed, and started, in the last 2 days, so marking an old job completed, or importing completed jobs, asks no one.
  - At send time it goes only if the job is still completed, its **Don't ask for a review** switch is off, review requests are on, and the customer had none sent in the last 90 days.
  - The switch is on the job's screen. It is off by default and only a manager changes it. Turning it on stops a request already queued.
- **The settings** (`TextSchedule`, with change history, changed by managers on **Account, Texts**):
  - each text's on/off switch;
  - the reminder time;
  - the review request's delay, its quiet-hours time, and the days between requests.
  Both times must be outside quiet hours. Turning a text off also stops one already queued.
- **Wording:** the reminder's and review request's starting wording changes to give the street, the notes and the owner's review text. A migration updates the saved wording only where it is still the old starting wording.

## Alternatives considered

- **Queue every reminder at booking, due the evening before.** Simple, but a moved or canceled job leaves a reminder to find and stop, and a job booked late would still get one. Queueing at the reminder time reads the job as it is then.
- **The settings in `.env`,** like the mode. These are business choices the owner may tune, not a one-time switch, so they belong beside the wording, with history.
- **Count queued review requests toward the 90 days.** One queued for a job then marked booked again would block another that should go. The worker sends in order, so counting sent ones is enough.
- **Leave out the STOP line on an unconfirmed reminder,** replacing it with the YES line. The STOP line is part of the registered sample and of compliance, so the YES line goes before it.
- **Notes keyed to every service.** More notes than the owner asked for. The data file maps services to the five notes, and any new main service falls to the general note.

## Consequences

- A preparation note has room for about 55 characters before the starting reminder, for an unconfirmed job with long details, runs to three parts. A job with two main services can still run longer, and is sent whole (decision 0134).
- The review request's text says "today", so a job completed in the evening has its request the next morning saying "today". The owner chose the wording.
- Reminders and review requests in test mode are recorded as not sent, like every text.
- The scheduler adds one query per job tomorrow and per job completed in the last 2 days, every 5 minutes.
