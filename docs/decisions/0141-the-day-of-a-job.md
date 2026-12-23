---
id: 141
title: "The day of a job: morning drives, time to leave, On my way, Arrived and Departed"
summary: "Today's drives are measured again at 6 AM, a push says when to leave with On my way and Directions, On my way texts the customer once, and Arrived and Departed are one tap each, Departed completing the job."
date: 2026-11-26
area: scheduling
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-22
supersedes: []
superseded_by: []
related: [app/appointments/day_of.py, app/notifications/notify.py, app/control/day_of_views.py, app/control/templates/control/appointment.html, app/control/templates/control/sw.js, app/calendars/events.py, data/message-templates.yaml, docs/reference/scheduling-and-calendars.md, docs/reference/control-app.md, docs/reference/text-messages.md, docs/guides/booking-a-job.md, docs/decisions/0023-time-to-leave-alert.md, docs/decisions/0062-arrival-and-departure-by-one-tap.md, docs/decisions/0140-push-notifications-in-the-control-app.md]
---

# 0141: The day of a job: morning drives, time to leave, On my way, Arrived and Departed

**Status:** superseded in part by [0178](0178-today-and-completed.md): Departed shows as Completed, and the job at hand is on Today; the rest stands · **Date:** 2026-11-26 · **Area:** scheduling

## Context

Phase 4, Step 4 builds the time-to-leave alert ([decision 0023](0023-time-to-leave-alert.md)) and the one-tap arrival and departure ([decision 0062](0062-arrival-and-departure-by-one-tap.md)) on the push notifications of [decision 0140](0140-push-notifications-in-the-control-app.md). A job's drive is measured at booking, from the home base, sometimes weeks ahead. A later job that day really starts from the job before it, and the morning's traffic is only known that morning.

## Decision

- **Morning refresh.** At the setting **Measure today's drives again at** (6 AM Eastern), once a day, the calendar worker measures the drive of each of today's booked jobs not started yet. It asks Google even when the drive is cached, with traffic for the time it leaves, and keeps the answer in the cache.
  - The drive starts from the previous job that day for the same person (any earlier job, when nobody is assigned), or otherwise from the first assigned person's start point. That is their own, set by a manager on their staff page and checked with the Census geocoder, or the home base.
  - Google's daily cap still holds. When Google can't be asked, a drive Google measured is kept rather than replaced by an estimate.
  - A drive that changes by more than the setting (10 minutes) notes itself on the job: "Drive 38 min from the previous job on Dec 3 at 6:00 AM, was 25 min."
  - Saving the job moves its **Drive to job** block on the Jobs calendar, which already runs from the leave time to the arrival time.
- **Time to leave.** At the drive plus the time-to-leave buffer (10 minutes) before the arrival time, the staff assigned to the job get a push: "Leave by 7:25 for Sam's Full Detail at 8:00 (25 min)". Its buttons are **On my way** and **Directions**. Directions opens Google Maps directions to the address through a link on the control app, so the address never travels in the push. A leave time missed (the worker was down) isn't sent after the arrival time.
- **Buttons that act at once.** A notification's button can post to a signed link that the service worker sends while the person is signed in; the answer shows as a short notification. The signature, made only for pushes and good for 24 hours, stands in for the page's CSRF token, which a service worker can't send. Signed out, without Tailscale or on any error, the button opens the job instead.
- **On my way** is a tap from the notification or the job screen. It texts the customer "Dixie Detail: Kris is on the way and should arrive around 8:05.":
  - The time is now plus the job's current drive, rounded up to 5 minutes. The drive is the morning's when it was measured, and none when unknown.
  - The name is the first name of whoever tapped. With the setting **On my way gives the first name** off, or no name on record, the text is "Dixie Detail: We're on the way and should arrive around 8:05.", its own editable template (`on_my_way_no_name`).
  - It goes once per job: a second tap says when it went, and the job screen asks "Send it again?" before sending another.
  - The texts mode and consent checks apply. Quiet hours don't, since someone tapped it.
  - On my way is the only text on the day of a job.
- **Arrived and Departed.**
  - A push at the arrival time asks "Arrived?" with an **Arrived** button, and one at the expected end asks "Departed?" with **Departed**. The job screen has the same buttons. Arrived isn't asked once recorded; Departed is asked for up to 3 hours after the expected end.
  - A tap on the job screen takes one location reading, if the browser allows it, and stores only the distance from the job's address, in meters, never the coordinates. A tap on a notification records the time only.
  - Each record keeps how it was made: from the notification, on the job screen, edited, or (later) automatic.
  - A manager can change either time on the job screen; each change is logged with what it was, what it became, who and when.
  - A second tap changes nothing.
  - Departed marks a booked job completed at the departure time. That starts the review request's timing ([decision 0136](0136-the-reminder-and-the-review-request.md)) and opens the job's Price section.
  - Neither ever texts the customer.
- **Who gets the job alerts:** the staff assigned to the job who have notifications on, with the new per-person setting **Alerts for your own jobs** (on by default). A job's alerts share a tag, so "Arrived?" takes the place of "Time to leave" on the phone.
- **The time-on-site report,** on **Account, Time on site**, puts each job's actual time on site (Arrived to Departed) beside the estimate it was booked with. It also gives the averages per service and vehicle class, so the pricebook's hours can be checked.

## Alternatives considered

- **Opening the job for every button.** It is simpler, with no signed link, but a tap on "Arrived" would need the app to load over Tailscale before anything is recorded. Recording at once is what makes one tap enough.
- **Keeping the location reading.** It would prove where the phone was, but the distance answers the only question (was it at the job?) without keeping where staff were.
- **Measuring the morning drive from the phone's location.** It would need location in the background, which a web app can't use.
- **Departed opening a payment screen.** There is no screen for recording a payment yet; it comes with the payments step. Until then Departed opens the job's Price section, which lists the payments recorded.
- **"We're on the way" always.** The owner prefers the name; the setting covers a day when it shouldn't be given.

## Consequences

- Each job uses one more Routes call a day, inside Google's free monthly allowance and the daily cap.
- The text `on_my_way` is live, and `on_my_way_no_name` is new; both are editable on **Account, Texts, Text wording**.
- A job with no known drive (no address coordinates, or no home base) has no leave time, no time-to-leave push and no Drive to job block.
- The automatic arrival of the companion app, a later add-on, records with "automatic" without restructuring.
