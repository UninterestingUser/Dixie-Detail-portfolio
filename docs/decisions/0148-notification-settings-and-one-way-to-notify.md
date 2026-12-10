---
id: 148
title: "Notification settings per person, and every notification through one function"
summary: "Six per-person settings, appointment changes and texts added; every notification goes through notify.send from wherever it is triggered, test records notify marked test, and each push or decision not to send is logged."
date: 2026-12-02
area: control-app
status: superseded
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-09
supersedes: []
superseded_by: [docs/decisions/0162-the-carriers-keywords.md, docs/decisions/0166-the-staff-account-link.md]
related: [app/notifications/notify.py, app/notifications/models.py, app/control/notification_views.py, app/control/action_items.py, app/messaging/webhooks.py, docs/reference/control-app.md, docs/guides/installing-the-control-app.md, docs/decisions/0140-push-notifications-in-the-control-app.md, docs/decisions/0141-the-day-of-a-job.md, docs/decisions/0145-matching-tap-to-pay-payments.md, docs/decisions/0139-reply-stop-to-stop-texts-and-stop-on-needs-you.md]
---

# 0148: Notification settings per person, and every notification through one function

**Status:** superseded in part by [0162](0162-the-carriers-keywords.md): a HELP gets the system's reply only with its switch on, off by default; and by [0166](0166-the-staff-account-link.md): a job whose staff have no control app account notifies the managers; the rest stands · **Date:** 2026-12-02 · **Area:** control-app

## Context

On 2026-12-02 a staging booking with a test number and no text consent made its "Call to confirm" item, but no push was queued. New bookings, the 7 AM summary and time to leave had never queued one; only "Customer replied" items did. The cause was in how [decision 0140](0140-push-notifications-in-the-control-app.md) was built. The calendar worker found what to announce by looking at the database every 30 seconds. It left out every test record (staging uses test numbers), it sent no summary on a day without jobs, and it sent job alerts only to staff assigned to the job with a control app account. Each kind of notification was decided in its own place, so nothing showed why a push didn't go.

The owner also asked for different settings: appointment changes and customers' texts as their own kinds, the morning digest at each person's own time, and the list of recent notifications on the same screen.

## Decision

**One way in.** Every notification goes through `notify.send`, whichever service or path triggers it:

| Trigger | Where |
| --- | --- |
| A booking, on the website, in the control app or from a request | The public service, the control app |
| A job's time, services or cancellation | The control app |
| Someone added to a job's crew | The control app |
| A customer's ordinary text | The public service (Quo's webhook) |
| A Tap to Pay payment to match | The public service (Stripe's webhook) |
| A new "needs you" item | The calendar worker, every 30 seconds, since items come from many places |
| The morning digest and the job alerts | The calendar worker |

`send` decides for each person whether the push goes. If it does, it queues the push, and the calendar worker sends it. Either way it logs the decision, with the reason when the push doesn't go.

**The settings, per person, in this order.** Each is a checkbox left of its heading, with its description under it:

| Setting | Description | Default |
| --- | --- | --- |
| New appointments | New appointments booked and assigned to me. | On |
| Appointment changes | Alerts for changes to jobs assigned to me. Includes service changes, date/time changes and cancellations. | On |
| New action items | New action items that need your attention: jobs needing confirmation, customer requests, calendar issues, stuck texts. | On |
| Morning digest at [time] | Today's jobs and the unconfirmed jobs in the next 48 hours. | On, 7:00 |
| Today's job alerts | Alerts for jobs assigned to you: time to leave, arrived, departed. | On |
| SMS text notifications | Notify me in the app of new text messages from customers, independent of this phone's native text notifications. | Off |

- **Appointment changes** show the old value, then the new: "Tue Dec 8, 8:00 AM → Wed Dec 9, 8:30 AM", "Full Detail → Interior Only", "Booked → Canceled". A change only to the vehicle, address or notes isn't announced.
- **The digest's time** is a dropdown from 1:00 to 10:00 in the morning, in half hours, shown without AM/PM. It is grayed out while the box is unchecked. The digest comes on a day without jobs too, as "No jobs today", and is still sent until noon if the worker was down at that time.
- **SMS text notifications, off:** an ordinary customer text sends no push and doesn't appear on that person's "needs you" list. It is still saved on the customer's record.
- **STOP and HELP** always make their action items, whatever the SMS setting, and push under **New action items**. A HELP now goes on "needs you" as "Customer replied HELP", as well as getting the help text.

**Who.** A job's notifications go to its assigned staff with a control app account. With nobody assigned, they go to the default staff member, as time to leave does. Action items, the digest and texts go to everyone signed in, as their settings say. **Nobody is notified of a job they booked or changed themselves.**

**Test records notify like real ones,** with "(test)" after the title, in the digest too.

**The log.** Account, Notifications lists the person's last 20 pushes and whether each reached a device. It also lists the last 20 decisions not to send, with the reason: "You booked it yourself", "Appointment changes is off", "No device turned on", "Handled before it went", "Nobody is assigned to the job and there is no default staff member". Entries are kept 30 days.

The lock-screen rule of decision 0140 stays: a customer's first name, the service and the date. A change and a job alert also show the times.

## Alternatives considered

- **Fixing the filters in the worker's look at the database.** That fixes the test records, but the worker can't tell who made a change, so people would be notified of their own changes. Changes, assignments and texts would still have no single place to be decided and logged.
- **Triggering "needs you" items where each one is made.** The items come from a dozen places, some with no moment of their own: a text still queued after 30 minutes, a calendar push that keeps failing. The worker's look stays for them, and it goes through `send` like everything else.
- **Leaving test records out.** Staging uses test numbers, so nothing could be tested there, and the bug went unnoticed for that reason.

## Consequences

- Decision 0140's settings (website bookings, "needs you" items, the summary at 7) and 0141's **Alerts for your own jobs** become the six settings above. Existing choices carry over; Appointment changes starts on, SMS text notifications off.
- With SMS text notifications off, the default, nobody sees "Customer replied" on "needs you". Someone who answers customers' texts should turn it on.
- A push that waits longer than its lifetime, while the worker is down, is dropped and logged rather than sent late.
- A new kind of notification adds a category and calls `send`. It is then logged and follows the settings like the rest.
