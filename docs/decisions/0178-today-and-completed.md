---
id: 178
title: "Today, what the app opens on, and Completed for Departed"
summary: "The app opens on Today, which shows the job at hand with one button for its next step; a device can open on Schedule instead. Departed shows as Completed everywhere, and only the word changes."
date: 2026-12-22
area: control-app
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-22
supersedes: []
superseded_by: []
related: [docs/decisions/0179-the-job-and-payment-screens.md, docs/decisions/0176-control-app-v2.md, docs/decisions/0141-the-day-of-a-job.md, docs/decisions/0062-arrival-and-departure-by-one-tap.md, docs/decisions/0096-booking-off-hours-inline-and-calendar-views.md, docs/decisions/0112-confirming-bookings-from-new-customers.md, docs/guides/running-a-job-day.md, docs/reference/control-app.md, app/control/today_views.py, app/control/schedule_views.py, app/appointments/day_of.py]
---

# 0178: Today, what the app opens on, and Completed for Departed

**Status:** accepted · **Date:** 2026-12-22 · **Area:** control-app

## Context

On the day of a job the phone is used for one thing at a time: leave, arrive, finish, take payment. The app opened on the schedule, and each step was two taps away on the job, among everything else there. "Departed" also named the wrong thing: the tap finishes the job. The owner usually doesn't send On my way, so a list of steps that starts with it shows a missed step on almost every job.

## Decision

- **Today** at `/today/` is the first tab, and `/` opens it. The owner is trying it out, so **More**, under **You**, has **Opens on**: Today or Schedule, kept on the device in a cookie like the schedule's view.
- **The job at hand** is the first of today's booked jobs, by start time; then one completed today that still has a balance; then the next job booked. Everyone sees every job, as on Schedule. One function, `jobs_for`, picks the jobs, so it can filter by person once there is more staff.
- **One time and one button follow the job:**

| The job | Time | Button |
| --- | --- | --- |
| Not arrived | Leave by; Starts, with no drive time | Arrived |
| On my way sent | Arrive, with "Texted 7:24 AM" | Arrived |
| Arrived | Done by, with the time on site | Completed |
| Completed, with a balance | Balance | Take payment |

- **Unconfirmed** comes first, on yellow: **Call**, and **Mark confirmed** for managers.
- **The steps are Arrived, Completed, Paid.** On my way is an optional text, a small button beside Directions, Call and Text. Nothing goes out without a tap, and a second one asks first.
- **Completed replaces Departed wherever it shows.** Only the word changes: the field, the address, the stored values, the history's own entries and the signed links stay `departed`, so a button on a notification sent before the change still works, and there is no migration. The stored words show through one map, `day_of.WORDS`.
- **The buttons are the job screen's own,** with the same location reading. They come back to Today through a `next` value that accepts only this app's addresses. Completed still opens the payment.
- **On Schedule,** the unconfirmed jobs and the calendar notes share one line, "2 to settle", that opens them in place. The vehicle review queue and the last vehicle data refresh are on **Vehicles**. An old Time Off copy and used-up address lookups are one line each, on Today and on Schedule.

**What it amends:**

| Decision | What changes | What stands |
| --- | --- | --- |
| [0062](0062-arrival-and-departure-by-one-tap.md), [0141](0141-the-day-of-a-job.md) | Departed shows as Completed | One tap each, what is stored, and when it is asked |
| [0081](0081-monthly-vehicle-data-refresh.md) | The refresh and the queue show on Vehicles, not the home screen | The refresh and its checks |
| [0096](0096-booking-off-hours-inline-and-calendar-views.md) | The app opens on Today | The five views, and that each device keeps its last one |
| [0112](0112-confirming-bookings-from-new-customers.md) | The banner folds into "to settle" | Which jobs it lists, and its buttons |

## Alternatives considered

- **On my way as the first step.** The owner rarely sends it, and it would look like something missed.
- **Rename the stored value too.** It needs a migration and would break the buttons on notifications already on a phone, for a word no one sees.
- **Keep Opens on with the account.** The phone and the office computer are used for different things.

## Consequences

- A job left booked on an earlier day isn't on Today. It shows on Schedule.
- With two jobs in a day, the second takes the first one's place when that is completed. A balance left on the first comes back once the second is done.
- A job marked booked again after Completed offers **Completed** again (changed by [decision 0179](0179-the-job-and-payment-screens.md)).
- The Django admin still says "Departed", from the field's name.
