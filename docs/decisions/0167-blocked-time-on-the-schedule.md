---
id: 167
title: "Time Off and closed dates show on every schedule view, from the stored copy"
summary: "Every schedule view shows Time Off events and dates closed in the control app in gray, read from the stored copy, with event titles for managers only and a read-only detail screen that links to Google Calendar."
date: 2026-12-09
area: control-app
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-12-09
supersedes: []
superseded_by: []
related: [app/control/blocked_time.py, app/control/schedule_views.py, app/calendars/sync.py, docs/reference/scheduling-and-calendars.md, docs/guides/control-app-ui.md, docs/decisions/0057-calendar-sync-and-conflict-rules.md, docs/decisions/0096-booking-off-hours-inline-and-calendar-views.md, docs/decisions/0098-calendar-sync-queue-and-worker.md]
---

# 0167: Time Off and closed dates show on every schedule view, from the stored copy

**Status:** accepted · **Date:** 2026-12-09 · **Area:** control-app

## Context

Events on the Dixie Detail Time Off calendar blocked booking, but the schedule didn't show them, so a blocked day could look open. Day, 3 Days, Week and Month shaded a day closed by an all-day event or in the control app. The Schedule list showed neither, and no view showed a timed event.

## Decision

- **Every view shows blocked time, in gray.** A timed event is a block at its Eastern times. An all-day event is a "Time off" bar on every day it covers, and those days are marked closed. A date closed in the control app is a "Closed" bar with its reason. Every occurrence of a repeating event shows.
- **It comes from the stored copy** the availability check reads. Opening a page never calls Google. The copy now keeps each event's link to Google Calendar, beside the title and event ID it already had.
- **An event added to the Jobs calendar by hand shows too,** because it blocks booking the same way. Its detail screen names that calendar as the source.
- **Past Time Off stays in the copy.** Each check asks Google for events from yesterday on and used to drop the rest, so a day off would have vanished from the current week two days later. An event that is over now stays as it was last copied.
- **Only managers see an event's title.** Anyone else sees "Time off" everywhere in the control app: the schedule, the detail screen, a job's page, Alerts, the off-hours alert, and the rules listed for an override or for a job that a settings or pricebook change affects. The logs keep the title; it is left out when the page is shown. The reason for a date closed in the control app is shown to everyone, as it already is on Scheduling settings.
- **The detail screen is read-only:** title, times, source and **Open in Google Calendar**. The app never edits the Time Off calendar.
- **A job under Time Off shows beside it,** marked "Time Off clash" while its clash flag is open, and "Time Off clash, kept" after a manager keeps it, for as long as the two overlap.
- **The out-of-date warning comes first** on the Schedule screen, above the other notices.

This changes only what is shown. The availability rules and the 5-minute check are the same.

## Consequences

- Links are empty until the first check after the deploy. Until then the detail screen has no Google Calendar button.
- Time Off that was over before the deploy is not copied back.
- Deleting or changing an event in Google more than a day after it is over doesn't change the schedule.
- Opening an event in Google Calendar needs a Google account that the calendar is shared with.
- The Schedule list now includes days that have only blocked time.
