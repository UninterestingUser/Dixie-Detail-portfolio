---
id: 164
title: "The job's \"Request Google review\" box counts the 90 days from the job's date and says what happened after completion"
summary: "The job screen counts the 90 days back from when this job's review request would go, not today, and once a job is completed its box says the request is queued, sent, or wasn't sent and why."
date: 2026-12-08
area: texting
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-12-08
supersedes: [docs/decisions/0163-request-google-review-per-customer.md]
superseded_by: []
related: [app/messaging/scheduled.py, app/control/templates/control/appointment.html, docs/reference/text-messages.md, docs/reference/control-app.md]
---

# 0164: The job's "Request Google review" box counts the 90 days from the job's date and says what happened after completion

**Status:** accepted · **Date:** 2026-12-08 · **Area:** texting

## Context

[Decision 0163](0163-request-google-review-per-customer.md) grays out a job's **Request Google review** box when the customer was asked within 90 days. The screen counted those 90 days back from today. For a job weeks out it could say "won't be sent" when the real send, checked on its real date, would go through. And a completed job still said "will be sent 2 hours after the job is marked completed", whatever had happened.

## Decision

- **The 90 days count back from when this job's request would go.** That is 2 hours (the setting) after the job's end before it is completed, and after its completion once it is, the same moment the send-time check uses. The scheduler and the send-time check are unchanged.
- **After completion the box says what happened:**
  - queued, with the time it goes ("Uncheck to stop it");
  - sent, with the time;
  - wasn't sent or failed, with the reason;
  - none, when the job was completed more than 2 days after its start or more than 2 days ago, since the scheduler then never queues one.
- **Also grayed out,** with the reason: review requests switched off on **Admin, Texts**, or a customer with no mobile number.
- The text "A Google review request text will be sent to the customer 2 hours after the job is marked completed." stays for a job not yet completed.

## Alternatives considered

- **Keep counting from today.** The screen would disagree with what is actually sent for any job booked weeks ahead.

## Consequences

- The screen can't know about a request another job will send between now and this job's date, so for a future job it is the best guess; the send-time check still decides.
- [Decision 0163](0163-request-google-review-per-customer.md) is superseded in part: the box's date and its wording after completion.
