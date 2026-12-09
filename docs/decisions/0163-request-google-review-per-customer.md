---
id: 163
title: "A customer-level \"Request Google review\" switch, and the job's box becomes \"Request Google review\""
summary: "A manager turns off Request Google review on a customer who already left a review, and none of their jobs gets a review request; the job's box is Request Google review, checked by default, locked when it can't send."
date: 2026-12-08
area: texting
status: superseded
audience: [owner, developer]
visibility: internal
updated: 2026-12-08
supersedes: [docs/decisions/0136-the-reminder-and-the-review-request.md]
superseded_by: [docs/decisions/0164-the-review-box-follows-the-jobs-timeline.md]
related: [app/messaging/scheduled.py, app/control/text_views.py, app/control/appointment_views.py, app/customers/models.py, app/customers/migrations/0007_request_google_review.py, app/control/templates/control/customer.html, app/control/templates/control/appointment.html, docs/reference/text-messages.md, docs/reference/control-app.md, docs/guides/managing-website-reviews.md, docs/guides/booking-a-job.md]
---

# 0163: A customer-level "Request Google review" switch, and the job's box becomes "Request Google review"

**Status:** superseded in part by [0164](0164-the-review-box-follows-the-jobs-timeline.md): the job's box counts the 90 days from the job's date and says what happened once the job is completed; the rest stands · **Date:** 2026-12-08 · **Area:** texting

## Context

[Decision 0136](0136-the-reminder-and-the-review-request.md) sends one review request after a completed job, at most one to a customer in 90 days, with a per-job **Don't ask for a review** switch. A customer who has already left a Google review would still be asked again every 90 days, and the only way to stop it was to remember the switch on each of their jobs.

## Decision

- **A customer switch.** The customer page has **Request Google review**, a toggle under **Texts**, on by default (every existing customer starts on), that only a manager changes. Off, none of the customer's jobs gets an automated review request. The change is in the customer's history.
- **Checked twice.** The scheduler doesn't queue a review request for a customer with the switch off, and the send-time check (beside the other "still wanted" checks) stops one whose customer's switch is off, with the reason "The customer's "Request Google review" is off."
- **Turning it off stops what's queued.** Any review request already queued for the customer isn't sent.
- **The job's box.** **Don't ask for a review** becomes **Request Google review**, checked by default, managers only. Checked, the request follows the normal sending rules; unchecked, none is sent, and unchecking stops one already queued. The stored field (`no_review_request`) is unchanged, only shown the other way round.
- **Locked when it can't send.** The job's box is grayed out and unchecked when the customer's switch is off, or when the customer was sent a review request for another job within the 90 days. Its description says "A Google review request text will be sent to the customer 2 hours after the job is marked completed." when checked (the delay is the setting), and why none will be sent when unchecked.
- **The 90-day rule stays** as it is.

## Alternatives considered

- **Record that a review was left and stop automatically.** Google doesn't tell the business who reviewed, so a person has to decide.
- **Keep only the job's switch.** It has to be remembered on every future job.

## Consequences

- [Decision 0136](0136-the-reminder-and-the-review-request.md) is superseded in part: the job's switch is now **Request Google review**, checked by default, and the customer's switch is a new condition.
- Migration `customers/0007` adds the field, on for everyone.
