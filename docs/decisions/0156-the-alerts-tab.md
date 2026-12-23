---
id: 156
title: "The Alerts tab: one name, six groups, one row an item"
summary: "\"Needs you\" becomes Alerts, each one an action item, in six groups with counts; each item is one row with one main button; the review queue becomes Customer matches; three checks are added."
date: 2026-12-03
area: control-app
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-23
supersedes: []
superseded_by: []
related: [docs/decisions/0107-default-staff-and-needs-you-for-decisions.md, docs/decisions/0152-five-tabs-and-a-ui-guide.md, docs/decisions/0148-notification-settings-and-one-way-to-notify.md, docs/decisions/0135-quo-status-from-the-services-that-hold-the-secrets.md, docs/decisions/0144-recording-payments-and-stripe-pay-links.md, docs/guides/control-app-ui.md, docs/reference/control-app.md, docs/reference/text-messages.md, docs/guides/handling-website-bookings.md, app/control/action_items.py, app/control/test_alerts.py]
---

# 0156: The Alerts tab: one name, six groups, one row an item

**Status:** superseded in part by [0176](0176-control-app-v2.md): Alerts is a bell on every screen, not a tab; and by [0186](0186-quoted-not-booked-and-a-customers-own-alerts.md): "Quoted, not booked" with **Book**, and each item on its customer's screen too; the rest stands · **Date:** 2026-12-03 · **Area:** control-app

## Context

Task 1 of the UI pass moved the "needs you" list from the Schedule screen to the Alerts tab ([decision 0152](0152-five-tabs-and-a-ui-guide.md)). The list kept its old name, while the notification setting already said "New action items". It was one long list, newest first. Each item had its own mix of links and buttons: call, text, Mark confirmed with a note, Open in Quo, Done. Quiet matching's differences were the "Review queue". That name was also used for the vehicle catalog's queue. The UI pass, task 4, asked for one name, groups by urgency, one row an item, and "All clear." when there is nothing.

## Decision

- **One name.** The list is **Alerts**, and each thing on it is an **action item**, matching the setting **New action items**. The rename covers the screens, the pushes ("3 action items"), the digest, the settings and the docs. In the code, the module is `control/action_items.py`, the setting is `Preference.action_items`, and the push category is `action`; a migration moves the waiting and logged pushes.
- **Six groups, most urgent first,** each with its count, collapsed while empty:
  1. **Confirm:** Call to confirm, and any job still waiting for its text reply that starts within the schedule banner's hours (48, a scheduling setting). This second kind is new.
  2. **Requests:** quote requests, offline requests and booking requests.
  3. **Messages:** customer replies, STOP and HELP.
  4. **Customer matches:** the review queue's differences. The four choices are unchanged. The screens are renamed, and `/review/` and `/review/<job>/` redirect.
  5. **Payments:** a Stripe payment unmatched after 24 hours, and a job unpaid after the setting's days (3).
  6. **System:** calendar clashes, failing calendar syncs, stuck texts, stale Quo readings, Stripe gone quiet and failing notifications (both new), and sales tax rates to approve.

  The task didn't place sales tax rates in a group. They go under **System**, since approving one is a setting, not a customer's money.
- **One row an item:** what it is, who (the customer's first name, or the number of an unknown texter), when (for a job to confirm, the job's time), and one main button:
  - **Call**, through Quo's dialer on Android ([decision 0149](0149-call-and-text-buttons-open-quo.md));
  - **Price it**, for a quote request;
  - **Done**, for a text;
  - **Match**, for a Stripe payment;
  - **Review**, for the rest.

  Tapping the row opens the full detail:
  - a job to confirm opens the job, where **Mark confirmed** is;
  - a text opens a new screen with the text in full, the customer, their next appointment, **Open in Quo**, the call and text buttons and **Done**.

  When one job has several items, they stay one row in the most urgent group, and the row says what else ("also time off over a booked job"). The full sentence is the row's hover text on a wide screen.
- **Clearing.** The list is worked out on every request, so an item resolved anywhere is gone the next time the screen or the badge is read. The badge is the person's total open count. Nothing open says "All clear."
- **The digest** ends with "Alerts: 3 open" while the person has open action items.
- **Three new checks:**
  - **Unconfirmed within the banner's hours.** A job waiting for a text reply goes under Confirm with **Call**, as on the banner. Being a new item, it gets a push like the others.
  - **Stripe gone quiet.** When a customer comes back from Stripe's Checkout page with a balance still showing, the pay link records the time. If no Stripe event has arrived 30 minutes later, "No payment updates from Stripe" goes under System until one does. This is the Stripe counterpart of "No delivery updates from Quo" ([decision 0135](0135-quo-status-from-the-services-that-hold-the-secrets.md)): the webhook is the only way a payment reaches its job. It is watched only after the launch (`PAYMENTS_LIVE`).
  - **Failing notifications.** "Notifications can't be sent" appears when the calendar worker's keys don't work. "Notifications failing" appears when a device refused its last push, and only its owner sees it. Neither is pushed: the first can't be, and the second is about that person's device.

## Alternatives considered

- **Keep each item's buttons on the list** (call, text, Mark confirmed with a note, Open in Quo, Done). That was several controls a row, against the UI guide's one main action. Each is one tap away on the detail screen.
- **Group by newest first only.** The order was by time, not urgency: a job to confirm tomorrow could sit below a week-old tax rate.
- **Watch Stripe by asking its API for recent events.** That needs the secret key in the worker and an outbound call every few minutes. The return from Checkout is a signal the app already gets.

## Consequences

- An item's key is unchanged by the rename (a customer match keeps `review:`), so a deploy announces nothing again.
- An offline request's "price differs" or "something to check" now shows on the request's screen and as the row's hover text, not in the row's line.
- Today's job alerts (time to leave, Arrived, Departed) keep their name. The glossary says they are not action items.
