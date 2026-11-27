---
id: 142
title: "Quiet hours by trigger: a text the customer just caused goes at once"
summary: "Each outgoing text records what caused it. The confirmation request and booking confirmation go at once in quiet hours only when the customer's own website booking or YES caused them."
date: 2026-11-27
area: texting
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-11-27
supersedes: []
superseded_by: []
related: [app/messaging/outbox.py, app/messaging/templates.py, app/messaging/models.py, app/messaging/booking_texts.py, app/appointments/confirmation.py, app/publicapi/bookings.py, app/messaging/webhooks.py, app/control/templates/control/_text_row.html, data/message-templates.yaml, docs/reference/text-messages.md, docs/decisions/0112-confirming-bookings-from-new-customers.md, docs/decisions/0133-texting-through-quo.md, docs/decisions/0141-the-day-of-a-job.md]
---

# 0142: Quiet hours by trigger: a text the customer just caused goes at once

**Status:** accepted · **Date:** 2026-11-27 · **Area:** texting

## Context

Under [decision 0133](0133-texting-through-quo.md), quiet hours (8 PM to 8 AM Eastern) were set by template: each text either waited or went at once, and a text someone tapped for went at once whatever its template. So a customer who booked on the website at 9 PM got their confirmation request or booking confirmation at 8 AM. They were waiting for it right then, and a new customer's booking stays unconfirmed until they reply YES ([decision 0112](0112-confirming-bookings-from-new-customers.md)). The same texts caused by a manager in the control app, late at night, should still wait. The customer didn't ask for anything at that hour.

## Decision

- **Each outgoing text records its trigger,** what caused it, in place of the old "triggered" flag:
  - **The customer, right then:** their website booking (the confirmation request, or a known customer's booking confirmation), their YES reply (the booking confirmation), and their HELP (the reply to HELP).
  - **Someone in the control app:** a booking, change or cancellation made there, a quote, offline or second-vehicle request booked by a manager, On my way, and **Resend**.
  - **The scheduler:** the reminder and the review request.
- **A template's quiet-hours rule,** fixed in `data/message-templates.yaml`, is one of:
  - `wait`, which waits until quiet hours end, whatever caused the text;
  - `send`, which goes at once (the reply to HELP, On my way, the payment link and the receipt);
  - `customer`, which goes at once when the customer caused it and waits otherwise. The confirmation request and the booking confirmation use it.
- **"Right then" means within an hour of being queued.** A text the customer caused that didn't go within an hour (the worker was down) waits for quiet hours to end like any other.
- **Resend counts as staff.** It goes at once only for a `send` template, so resending a booking confirmation at 11 PM sends it at 8 AM. Before, Resend always went at once.
- **The job's texts** show each one's trigger, such as "Caused by: the customer, right then". **Text wording** shows each template's rule.
- Texts queued before this change are given the trigger they had, worked out from their kind, schedule key and how their job was confirmed.

## Alternatives considered

- **Letting the booking texts go at once whatever caused them.** It is simpler, but a manager entering a phone booking late at night would text the customer then.
- **Keeping the flag and setting it for website bookings.** One flag can't tell a customer-caused text from a tapped one, and Resend would have stayed an exception.
- **No limit on "right then".** A text held overnight by a stopped worker would then go at 3 AM.

## Consequences

- A new customer who books at night can reply YES at once, and a known customer gets the booking confirmation while still on the site.
- Every caller of the outbox has to say what caused its text. The outbox refuses a text without a trigger.
- The quiet-hours rule of the other templates is unchanged.
