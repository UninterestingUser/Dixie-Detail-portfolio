---
id: 172
title: "Separate scheduling windows for the website and the control app"
summary: "The scheduling window becomes two, in days or months: the website's for customers and the control app's, never shorter, with a manager's override past it. Time Off is copied past the longer."
date: 2026-12-13
area: scheduling
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-13
supersedes: [docs/decisions/0056-scheduling-rules-are-settings.md, docs/decisions/0158-business-hours-booking-policies-and-two-jobs-a-day.md]
superseded_by: []
related: [docs/reference/scheduling-and-calendars.md, docs/reference/control-app.md, docs/reference/public-api.md, docs/reference/booking-flow.md, docs/reference/website-and-seo.md, docs/guides/booking-a-job.md, data/booking-rules.yaml, data/public-api-shapes.yaml, app/scheduling/models.py, app/scheduling/availability.py, app/scheduling/migrations/0011_two_scheduling_windows.py, app/appointments/booking.py, app/control/scheduling_forms.py, app/control/scheduling_views.py, app/calendars/sync.py, app/publicapi/catalog.py, site/src/pages/book.astro, docs/decisions/0094-how-the-availability-check-places-and-shares.md, docs/decisions/0153-check-availability.md]
---

# 0172: Separate scheduling windows for the website and the control app

**Status:** accepted · **Date:** 2026-12-13 · **Area:** scheduling

## Context

Decision 0056 made the furthest bookable date a setting, and decision 0158 gave it a unit, days or months, as the **Scheduling window**. That one window limited every booking: customers on dixiedetail.com, and the owner and staff in the control app. The owner wants customers held to a short window while the business books further ahead itself, such as a year of Monthly Maintenance visits. With one window, every visit past it needed a manager's override and a reason, though nothing was wrong with it.

Two smaller gaps came with it. The Time Off copy reached a fixed 400 days ahead, so a longer window could book jobs past the Time Off it could see. And the website's request a time form took its date picker's range from `data/booking-rules.yaml` when the site was built, so it kept the launch value after the setting changed.

## Decision

- **Two settings replace the Scheduling window,** each a number and Days or Months, as before:
  - The **Website scheduling window** is for customers on dixiedetail.com: the open times the public API lists, the re-check when a booking is submitted, and the website's date pickers (the request a time form, and any date picker a quote request adds).
  - The **Control app scheduling window** is for anyone booking in the control app: a new job, a moved job, every visit of a repeating series, a job booked from a quote request or an offline request, and the days Check availability shows.
- **The lead time stays one setting** for both.
- **Past the control app window**, a manager can still book with a reason, logged like any other override (decision 0094); anyone else can't. The alert names the window and its last date: "Past the control app scheduling window: bookings go up to 13 months ahead, to Mon Jan 10." The website's reason reads the same way with "website", though the website never shows reasons.
- **The control app's window is never the shorter.** The settings form refuses a control app window shorter than the website's. In the same unit that is a smaller number. Between days and months it compares the control app window's shortest reach from any date with the website window's longest, since 3 months is 89 to 92 days depending on the date. Each window must still reach past the lead time.
- **The migration copies** the current window into both, so nothing changes on deploy. `data/booking-rules.yaml` seeds both, at 90 days.
- **Changing either window doesn't touch booked jobs,** which have already passed it, and lists none for review (decision 0056). The settings' change history records both.
- **The Time Off copy** reaches the longer window plus 31 days, and never less than 400 days, so a job booked at the far end still sees Time Off.
- **The website build** reads the website window from the public API (`GET booking-options`), as it reads prices, and saving a new website window calls the Cloudflare Pages deploy hook, as a pricebook publish does.

This supersedes, in part, decision 0056's one furthest bookable date and decision 0158's one Scheduling window. Their other rules stand.

## Alternatives considered

- **Keep one window and override past it.** Every far-out maintenance visit then needed a reason, and the override log filled with entries that weren't exceptions.
- **No limit in the control app.** A typo in a year, 2028 for 2027, would book without a warning. A window with a manager's override catches that and still allows the rare far-out job.
- **Let the control app's window be the shorter.** The website would then offer days the business itself couldn't book without an override. The form refuses it instead.
- **Compare days and months as of today only.** A pair accepted today could turn around later in the year (3 months against 90 days, from Jan 31). Comparing every date keeps the rule true all year.
- **Leave the website's date picker at the launch value.** The owner would have to edit `data/booking-rules.yaml` and merge to change what the page offers, and the two could disagree.

## Consequences

- `SchedulingSettings.scheduling_window` and its unit become `website_window` and `website_window_unit`, and `control_app_window` and its unit are added (migration `scheduling/0011_two_scheduling_windows`). `data/booking-rules.yaml` has `website_scheduling_window` and `control_app_scheduling_window` in place of `scheduling_window`.
- The availability check takes who is booking, `WEBSITE` or `CONTROL_APP`. A check that doesn't say uses the website's, the shorter, so a missed caller fails closed.
- `GET booking-options` adds `scheduling_window`, `{amount, unit}`, for the website only. The site falls back to the launch value in `data/booking-rules.yaml` when a server deployed before this change leaves it out.
- The Time Off copy asks Google for more than 400 days when the longer window reaches past 369 days.
- The website's business hours and lead time are still baked in from `data/booking-rules.yaml` at build time. Making them follow the settings would be a separate change.
