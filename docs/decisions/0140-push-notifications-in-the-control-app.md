---
id: 140
title: "Push notifications in the control app"
summary: "Web Push with VAPID, sent by the calendar worker: new website bookings, each new needs-you item and a 7 AM summary, a setting each per person, grouped per minute, showing first name, service and date only."
date: 2026-11-26
area: control-app
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-11-26
supersedes: []
superseded_by: []
related: [app/notifications/webpush.py, app/notifications/notify.py, app/notifications/models.py, app/control/notification_views.py, app/control/templates/control/sw.js, app/control/action_items.py, app/calendars/management/commands/calendar_worker.py, tools/vapid-keys.sh, docs/reference/control-app.md, docs/guides/installing-the-control-app.md, docs/decisions/0046-control-app-django-htmx.md, docs/decisions/0107-default-staff-and-needs-you-for-decisions.md, docs/decisions/0133-texting-through-quo.md, docs/decisions/0135-quo-status-from-the-services-that-hold-the-secrets.md]
---

# 0140: Push notifications in the control app

**Status:** accepted · **Date:** 2026-11-26 · **Area:** control-app

## Context

Phase 4, Step 3. The "needs you" list ([decision 0107](0107-default-staff-and-needs-you-for-decisions.md)) holds what needs a decision, but nobody sees it until they open the app. A new website booking needs no decision, so it isn't listed at all, and the Jobs calendar event on the phone has been its only notice. A customer's reply, or a STOP that may mean "cancel" ([decision 0139](0139-reply-stop-to-stop-texts-and-stop-on-needs-you.md)), should reach the owner within a minute or two. Step 4 will need buttons on notifications.

The control app is installable already ([decision 0046](0046-control-app-django-htmx.md)) and reachable only over Tailscale. Push services such as Chrome's reach a phone without Tailscale; opening the screen afterward still needs it.

## Decision

- **Web Push with VAPID**, the browser standard (RFC 8030, RFC 8291's aes128gcm encryption, RFC 8292's VAPID), in the control app's own service worker. Every push is encrypted for its device; the push service sees only an opaque body.
- **The calendar worker sends**, as it sends the texts. It alone holds the Bitwarden secret `VAPID_PRIVATE_KEY`. The public key is the setting `VAPID_PUBLIC_KEY`, which the control app gives to each browser that turns notifications on. The control app holds no private key; like the Quo status ([decision 0135](0135-quo-status-from-the-services-that-hold-the-secrets.md)), the worker records whether its keys work, and the Notifications screen shows it.
- **Built on the `cryptography` library already in the image,** with no Web Push package: the encryption and the signed token are about a hundred lines, checked against RFC 8291's published example. The worker posts only to known push services (Chrome's, Firefox's, Edge's and Apple's), whatever a browser sends.
- **The key pair** is made once with `tools/vapid-keys.sh` on the workstation. The script puts the private key on the clipboard to paste into Bitwarden, prints only the public key, writes nothing to disk and clears the clipboard afterward.
- **Per device, per person.** Each signed-in staff member turns notifications on for each device on **Account, Notifications**, removes devices and sends a test. A device another person turns on becomes theirs. A device the push service reports gone (404 or 410) is removed.
- **What notifies,** a setting each per person, all on by default:
  - a new website booking, confirmed or not;
  - each new "needs you" item: a reply, a STOP, a job to call and confirm (which covers a confirmation text that couldn't be delivered), a quote request, an offline request, a booking request, a booking whose details differ, a calendar clash, a failing calendar sync, a stuck text, texting gone stale and a sales tax rate to approve;
  - a morning summary at 7 AM Eastern of today's jobs and the unconfirmed jobs in the next 48 hours. A missed one, while the worker was down, still goes until noon. A day with nothing to say sends nothing.
- **Each item is announced once,** while it lasts. An item that goes away and comes back is announced again. The first pass ever, and any pass without working keys, only records what is already there, so turning notifications on never floods a device with old items. Test records are never announced.
- **Bursts are grouped.** A person's bookings and items wait one minute from the first. Then they go as one notification ("10 need you", the first four and "and 6 more"), which opens the home screen. A single one opens its own screen. An item handled within that minute is dropped. The summary and a test go at once.
- **The lock screen shows little.** A push carries the customer's first name, the service and the date, and the kind of item. It never carries a phone number, an address, a last name or a text's words. An unknown number shows only "Customer replied".
- **Buttons (actions)** are a general feature for Step 4: a push may carry up to two, each opening its own control app screen, where whatever it does is done.
- **Not retried.** A push the push service refuses is recorded on the device and dropped. The "needs you" list stays the record of what needs doing.

## Alternatives considered

- **A Web Push package (pywebpush).** It would add `requests`, `http-ece` and `py-vapid` to the image for code `cryptography` already covers. Checking against the RFC's example gives the same confidence.
- **Sending from the control app.** The control app would then hold the private key. The worker already runs every few seconds, holds the sending secrets and has the queue.
- **Firebase Cloud Messaging's own API.** It would be Chrome-only and need a Google project key. Web Push works with every browser's push service.
- **One setting per needs-you kind.** A dozen switches for one owner and a few helpers. Three are enough; the grouping keeps a busy minute to one notification.
- **Showing the reply's text.** It is quicker to read, but lock screens are seen by others, and the text may hold anything.
- **A notification for a summary with no jobs.** It is noise; the schedule says so when opened.

## Consequences

- The owner makes the key pair, adds `VAPID_PRIVATE_KEY` to Bitwarden and `VAPID_PUBLIC_KEY` to `.env`, deploys, and turns notifications on from the installed app on each device ([installing-the-control-app.md](../guides/installing-the-control-app.md#step-5-turn-on-notifications)).
- A new key pair stops every device's notifications until each turns them on again; the screen offers it.
- A Time Off clash and a new sales tax rate now notify as "needs you" items. The time-to-leave alert ([decision 0023](0023-time-to-leave-alert.md)) can use the same queue and payload when it is built.
- A phone that is off longer than a day misses the items queued meanwhile; "needs you" still lists them.
