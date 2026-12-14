---
id: 158
title: "Business hours, booking policies and two jobs a day"
summary: "Each day has Open, Close and a Latest start, with the first job every half hour between; lead time in hours or days, window in days or months; any day holds two jobs that fit."
date: 2026-12-03
area: scheduling
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-13
supersedes: [docs/decisions/0022-second-monthly-job-timing.md, docs/decisions/0056-scheduling-rules-are-settings.md, docs/decisions/0072-motorcycles-class.md]
superseded_by: [docs/decisions/0172-website-and-control-app-scheduling-windows.md]
related: [docs/reference/scheduling-and-calendars.md, docs/reference/control-app.md, docs/guides/booking-a-job.md, docs/architecture/data-model.md, data/booking-rules.yaml, docs/decisions/0093-quarter-hour-rounding-confirmed.md, docs/decisions/0094-how-the-availability-check-places-and-shares.md, docs/decisions/0157-shared-form-controls.md, app/scheduling/availability.py, app/scheduling/models.py, app/scheduling/migrations/0009_business_hours.py, app/control/scheduling_forms.py]
---

# 0158: Business hours, booking policies and two jobs a day

**Status:** accepted; its one Scheduling window is split by [0172](0172-website-and-control-app-scheduling-windows.md) into a website window and a control app window, each still in days or months · **Date:** 2026-12-03 · **Area:** scheduling

## Context

Decision 0056 made every scheduling rule a setting. In practice the Scheduling settings screen was harder to use than the rules it held:

- Each open weekday had a typed list of start times, such as "08:00, 08:30, 09:00", next to its opening and closing times.
- The minimum notice and the furthest bookable date were whole days only, so same-day booking a few hours ahead, or a window of three calendar months, could not be set.
- A day took one job, except Monthly Maintenance and Motorcycle Detail, which could share a day up to two each (decisions 0022 and 0072), set on a "Jobs per day" section with a row per service.

The owner wants any two jobs on a day when they fit, and asked for the control app polish, part B, on 2026-12-03.

## Decision

- **Business hours** replaces "Open days and start times". Each day is one line with the day name and a switch that reads Open or Closed; a closed day is grayed out. Under it are the **Open** and **Close** times and the **Latest start**, each picked from every half hour. The first job of a day can start every half hour from Open to the Latest start: Open 8:00 and Latest start 10:00 allow 8:00, 8:30, 9:00, 9:30 and 10:00. A date with different hours has its own Open, Close and Latest start. The half-hour step is fixed in the code.
- **Booking policies** replaces "When bookings can be made":
  - **Lead time** is a number and Hours or Days. Days count whole calendar days in Eastern time, as before; hours count from the moment of booking.
  - **Scheduling window** is a number and Days or Months. A month is the same date that many months ahead, or the month's last day when it is shorter.
- **Two jobs a day.** The "Jobs per day" section and its rules go. In the one availability check, a day holds at most two jobs, of any services, when both fit:
  - The second job starts no earlier than the first job's scheduled end plus the buffer, rounded up by the rounding setting (a quarter hour, decision 0093). The buffer is the longer of the drive time between the two addresses and the minimum buffer, now 60 minutes.
  - The second job ends by Close. A single job may still run past Close.
  - The Latest start applies only to the first job of the day.
  - If no second job fits, the day is unavailable for it.

  Check availability, the website and the booking override all use this check. The limit of two is fixed in the code.
- **The migration keeps today's behavior.** Each day's Latest start is the latest of its start times, so Open 8:00 with 8:00, 8:30 and 9:00 becomes Latest start 9:00. A different-hours date without its own list gets the latest weekday start within its hours. The notice and the window keep their values, in days. The minimum buffer is set to 60 minutes.
- **A settings change that affects booked jobs** is reviewed as before (decision 0056): the jobs it leaves outside the rules are listed to keep or reschedule each.

This supersedes the parts of decision 0056 about start-time lists, notice and the furthest date in whole days, jobs per day and services sharing a day; the rest of 0056 stands. It supersedes what was left of decision 0022, the second Monthly Maintenance job's timing, now the rule for any second job. It supersedes rule 5 of decision 0072, Motorcycle Detail's two a day.

## Alternatives considered

- **Keep the list of start times.** Most lists were every half hour from opening anyway, and a typed list was the hardest field on the screen to get right.
- **Keep jobs per day as a setting, from 1 to more.** The owner wants two; more than two would need a third crew time slot the business doesn't have, and one crew works one job at a time.
- **Keep the per-service sharing list.** Any two jobs that fit can now share, so the list would say nothing.

## Consequences

- The scheduling settings lose `jobs_per_day` and the Shared service records. `minimum_notice_days` and `furthest_bookable_days` become `lead_time` and `scheduling_window`, each with a unit. Each weekday and date exception's `start_times` becomes `latest_start` (migration `scheduling/0009_business_hours`).
- A start list that wasn't every half hour from Open can't be kept exactly; the migration keeps its latest time.
- Setting the minimum buffer to 60 minutes in the migration doesn't list booked jobs for review; a booked second job with a shorter buffer stays as booked.
- Check availability always shows the address, since any day with a job can take a second.
- The website's offline "request a time" form builds its dates and times from the same launch values in `data/booking-rules.yaml`, and no longer says one vehicle a day.
