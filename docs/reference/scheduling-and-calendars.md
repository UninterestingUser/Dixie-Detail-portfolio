---
title: Scheduling, calendars and time-to-leave alerts
summary: The scheduling settings and the one availability check that decide which days and start times are open, time on site, the calendar sync and conflict rules, the morning drives, time-to-leave alerts and arrival taps.
audience: [owner, staff, developer]
visibility: internal
status: current
updated: 2026-12-29
tags: [scheduling, availability, calendar, alerts, settings]
related: [docs/reference/closed-days.md, docs/decisions/0172-website-and-control-app-scheduling-windows.md, docs/decisions/0167-blocked-time-on-the-schedule.md, app/control/blocked_time.py, docs/decisions/0161-monthly-maintenance-hours-and-two-person-crew-factor.md, docs/decisions/0158-business-hours-booking-policies-and-two-jobs-a-day.md, docs/decisions/0141-the-day-of-a-job.md, app/appointments/day_of.py, docs/decisions/0140-push-notifications-in-the-control-app.md, docs/decisions/0112-confirming-bookings-from-new-customers.md, docs/decisions/0098-calendar-sync-queue-and-worker.md, docs/operations/connecting-the-google-calendars.md, docs/decisions/0095-canceling-and-removing-jobs.md, docs/decisions/0096-booking-off-hours-inline-and-calendar-views.md, docs/decisions/0093-quarter-hour-rounding-confirmed.md, docs/decisions/0094-how-the-availability-check-places-and-shares.md, docs/decisions/0091-google-calls-counted-capped-and-cached.md, docs/decisions/0072-motorcycles-class.md, docs/decisions/0065-condition-lengthens-service-time.md, data/booking-rules.yaml, docs/reference/booking-flow.md, docs/reference/pricing.md, docs/decisions/0056-scheduling-rules-are-settings.md, docs/decisions/0057-calendar-sync-and-conflict-rules.md, docs/decisions/0062-arrival-and-departure-by-one-tap.md, docs/decisions/0006-two-google-calendars.md, docs/decisions/0023-time-to-leave-alert.md]
---

# Scheduling, calendars and time-to-leave alerts

These rules are settled policy. The core app owns scheduling; Google Calendar is a mirror and a source of days off, never the source of truth. The launch values are in [data/booking-rules.yaml](../../data/booking-rules.yaml). The settings, the availability check, the manager override, canceling and the open-times view are built (Phase 3, Step 2), and so is the Google Calendar sync (Phase 3, Step 3, [decision 0098](../decisions/0098-calendar-sync-queue-and-worker.md)).

## Every scheduling rule is a setting

Every scheduling rule is a setting, so a new working pattern needs only new setting values, not new code ([decision 0056](../decisions/0056-scheduling-rules-are-settings.md)). Two rules are fixed in the code instead: the first job of a day starts on the half hour, and a day holds at most two jobs ([decision 0158](../decisions/0158-business-hours-booking-policies-and-two-jobs-a-day.md)). The live values sit in the database, seeded from [data/booking-rules.yaml](../../data/booking-rules.yaml) the first time they are read, and are changed on the control app's **More → Booking rules** screen, with change history. Only a manager changes them; everyone signed in can see them. The home base, where drive times start, is on **More → Locations**, linked from Booking rules.

The screen has one line a day under **Hours**, "8:00–6:00 · latest start 9:00", with a switch for open or closed, and one line for each group of settings with its current value. Tap a line to change what is in it. **Save** saves all of them together; **Closed days** has buttons of its own ([decision 0183](../decisions/0183-settings-in-folds.md)). The names on the screen are in bold below.

| Setting | Launch value |
| --- | --- |
| **Business hours**: each weekday Open or Closed | Monday to Saturday open, Sunday closed |
| **Open** and **Close**, per open weekday | 08:00 to 18:00 |
| **Latest start**, per open weekday | 09:00: the first job of the day starts every half hour from Open to it, so 08:00, 08:30 and 09:00 |
| **Closed days** (date exceptions) | A date or a range closed, every year if it repeats, or one date with its own Open, Close and Latest start, set in the control app ([closed-days.md](closed-days.md)). An all-day Time Off event closes a day too |
| **Limits: Lead time**, in hours or days | 2 days (no same-day or next-day booking). Days count whole calendar days; hours count from the moment of booking |
| **Limits: Website window** (the website scheduling window), in days or months | 90 days ahead: how far ahead a customer can book on dixiedetail.com. A month is the same date that many months ahead, or the month's last day when it is shorter ([decision 0172](../decisions/0172-website-and-control-app-scheduling-windows.md)) |
| **Limits: App window** (the control app scheduling window), in days or months | 90 days ahead: how far ahead anyone can book in the control app. Never shorter than the website's; past it, only a manager can book, with a reason |
| Setup time before each job (**Setup and breakdown: Setup**) | 30 minutes, divided by the number of people on the job |
| Breakdown time after each job (**Setup and breakdown: Breakdown**) | 30 minutes, divided by the number of people on the job |
| Buffer before a second job the same day (**Between jobs: Shortest gap**) | The longer of the drive time between the two addresses and 60 minutes |
| Round a later job's start up to (**Between jobs: Round start to**) | The next 15 minutes (confirmed by the owner on 2026-11-04, [decision 0093](../decisions/0093-quarter-hour-rounding-confirmed.md)) |
| Buffer around a timed Time Off event (**Time Off: Buffer**) | 0 minutes |
| Time Off check (**Time Off: Check every**) | Every 5 minutes, and again when a booking is submitted |
| Warning when the last Time Off copy is old (**Time Off: Warn after**) | Older than 60 minutes |
| Time-to-leave buffer (**Leaving: Extra time**) | 10 minutes before the drive: the Drive to job block and the time-to-leave alert start at the drive time plus this before arrival |
| Measure today's drives again at (**Leaving: Recheck drives at**) | 6:00 AM Eastern, once a day ([decision 0141](../decisions/0141-the-day-of-a-job.md)) |
| Note a drive that changes by more than (**Leaving: Note changes over**) | 10 minutes: the morning refresh notes it on the job |
| Unconfirmed bookings per new customer's number (**New customers: Per number**) | 1: past it, a website booking becomes a request ([decision 0112](../decisions/0112-confirming-bookings-from-new-customers.md)) |
| Unconfirmed bookings from new customers at once (**New customers: In all**) | 5: past it, a website booking becomes a request |
| List unconfirmed jobs starting within (**New customers: Alert within**) | 48 hours: the Schedule screen's "to settle" line, and **Alerts** under **Confirm** (decision 0156) |

**Unconfirmed bookings.** A website booking from a number with no completed job holds its time like any booking, so the availability check counts it, but it is unconfirmed until the customer confirms or a manager marks it confirmed ([booking-flow.md](booking-flow.md#confirming-a-new-customers-booking)). The caps count open unconfirmed bookings: booked, not yet confirmed, starting from now on. A known customer's booking and every booking made in the control app are confirmed and never capped.

## How a scheduling settings change behaves

- **A settings change applies to bookings made after it.** Booked appointments never move. After each save, and after a closed day is added, changed or removed, every booked job from today on is checked under the rules before and after the change. A job that now breaks a rule it did not break before is listed for the owner to keep or reschedule, the same way a pricebook publish lists affected jobs. The notice and the furthest date are not checked, because a booked job has already passed them ([decision 0094](../decisions/0094-how-the-availability-check-places-and-shares.md)).
- **Keep or reschedule.** "Keep as booked" records the choice and changes nothing. "Reschedule" opens Move ([decision 0177](../decisions/0177-move-and-reprice.md)), which lists the open times with the job itself left out; a listed job that is moved or canceled is marked rescheduled or canceled. Jobs still waiting for a choice are counted on the settings screen, and those on a closed day are on **Alerts** with a **Move** button ([closed-days.md](closed-days.md#booked-jobs-on-a-closed-day)).
- **Each appointment keeps its times as booked:** its start (arrival) time, setup minutes, service minutes, breakdown minutes and crew size, so a later settings change never alters it.

## The manager override

A manager can book off hours, outside any rule, in the control app by giving a reason. The website never can: its booking path takes only an open time.

- **What is checked.** Booking a job or a repeating series, and changing a job's date, time, address or what it is priced from, run the availability check. Changing only the notes, the vehicle or the crew is not checked.
- **When it is checked.** On the booking and Edit forms, on Move's Override and on Reprice, as soon as the date or time changes, and again when anything else that affects the check changes, such as the services, vehicle or crew ([decision 0096](../decisions/0096-booking-off-hours-inline-and-calendar-views.md)). A booked job that keeps its date, time and address is checked only when it gets longer, for closing time and the job buffer ([decision 0188](../decisions/0188-a-changed-job-keeps-its-agreed-prices.md)). The server checks again when the form is sent.
- **The alert** appears right under the date and time while the choice breaks a rule. It names each rule broken in plain words, such as "Sunday is a closed day" or "10:15 AM is not a start time on Tuesdays", by date for a series; then says "Outside the rules. Reason needed."; then shows a reason box, required while the alert shows. A choice that fits removes the alert and the box, and nothing is logged.
- **Going ahead.** A manager types the reason and taps the one **Book** (or **Save**) button. If the form is sent without a reason while a rule is broken, such as when the time was taken in the meantime, it comes back with the alert and the box. Anyone else is told only a manager can book off hours and to pick another time.
- **The log.** Each override records whether the job was booked, moved or had its services changed, the start it was booked for, the rules broken, the reason, who and when. The job's page lists every one under **Booked off hours**.

## Canceled and removed jobs

A manager cancels a booked job from the **Cancel job** popup on its page ([decision 0095](../decisions/0095-canceling-and-removing-jobs.md)).

- **Customer canceled** or **Dixie Detail canceled** marks the job canceled, with who canceled, who pressed the button and when. Its time is free at once: the availability check, Price & book, every schedule view and every list of booked jobs leave it out. A canceled job stays canceled.
- **Created by mistake,** after a second confirmation, deletes the job and everything it left: lines, staff assignments, flags, rule overrides, change history, and its quotes when nothing else refers to them. A website request the job was booked from goes back to open, a quote request with its quote, description and photos ([decision 0102](../decisions/0102-removing-or-canceling-a-job-booked-from-a-request.md)). A job with a payment recorded can't be removed this way. Canceling a job booked from a quote request closes the request.
- **A series visit** is canceled or removed alone, or with the series' later booked visits.

## Time on site

**Time on site = setup + service time + breakdown.** It is how long the crew is at the customer's address.

- **Setup and breakdown** are divided by the number of people: 30 + 30 minutes for one person, 15 + 15 for two.
- **Service time** is the one-person service hours from the price matrix, multiplied by 0.75 for two people ([decision 0161](../decisions/0161-monthly-maintenance-hours-and-two-person-crew-factor.md); 0.60 until then), rounded to the nearest 15 minutes. Time on site is also rounded to the nearest 15 minutes. How service time is priced is in [pricing.md](pricing.md).
- **The start time the customer picks is the arrival time,** when setup starts. The Jobs calendar event covers the whole time on site. The time-to-leave alert still counts back from the arrival time.
- **The estimate card shows time on site,** not service time, and shows "full day" when the one-person time on site is 8 hours or more.

Examples: one person with 5 hours of service is 6 hours on site, so an 8:00 arrival runs to 14:00. The RAV4 worked example in [pricing.md](pricing.md), at the second condition level with Seat Extraction, is 6 hours of service and 7 hours on site. Monthly Maintenance with two people runs 2.25 to 4.25 hours on site. A two-person Full Detail on a two-row Medium is 3 hours of service and 3.5 hours on site at the first condition level, and 3.25 and 3.75 hours at the second, because condition lengthens the service time.

## The availability check

One availability check covers every case (`scheduling.availability`). A start time is open only when all of these hold:

1. The day is an open weekday, isn't a [closed day](closed-days.md) or under an all-day Time Off event, and falls inside the booking policies: past the lead time and within the scheduling window, the website's or the control app's ([below](#two-scheduling-windows)). With a lead time in hours, the start itself must be that many hours from now.
2. The first job of a day starts every half hour from the Open time to the Latest start. A second job starts on the rounding step; the Latest start doesn't apply to it.
3. The time on site doesn't overlap a timed Time Off event, plus its buffer (0 minutes at launch).
4. The day holds at most two jobs, of any services, when both fit.
5. The two jobs are separated by the buffer: the second starts no earlier than the first job's scheduled end (after breakdown) plus the longer of the drive time between the two addresses and the minimum buffer (60 minutes), rounded up by the rounding setting.
6. When the day holds two jobs, the second ends by the Close time. A single job may run past closing time.

If no second job fits, the day is unavailable for it ([decision 0158](../decisions/0158-business-hours-booking-policies-and-two-jobs-a-day.md)). Price & book, the website and the booking override all use this one check.

### Two scheduling windows

The check uses one of two scheduling windows, by who is booking ([decision 0172](../decisions/0172-website-and-control-app-scheduling-windows.md)). The lead time is one setting for both.

- **The website scheduling window** is for customers on dixiedetail.com: the open times the public API lists, the re-check when a booking is submitted, and the website's date picker for a request sent while the server can't be reached. The site build reads it from the public API, and saving a new one asks Cloudflare to rebuild the site.
- **The control app scheduling window** is for anyone booking in the control app: a new job, a moved job, every visit of a repeating series, a job booked from a quote request or an offline request, and the days Price & book shows. A day between the two windows books in the control app with no override.
- **Past the control app window**, a manager can still book with a reason, logged like any other override; anyone else picks another day. The alert names the window and its last date, such as "Past the control app scheduling window: bookings go up to 13 months ahead, to Mon Jan 10." Check availability calls such a day "Too far ahead".
- **The settings form** refuses a control app window shorter than the website's. In the same unit that means a smaller number. Between days and months, a month count reaches a different number of days from each date (3 months is 89 to 92 days), so the control app's shortest reach must still be at least the website's longest: 3 months goes with a website window of up to 89 days. Each window must also reach past the lead time.
- **Changing either window never touches booked jobs**, which have already passed it, and lists none for review. The settings' change history records both.

The availability check assumes one crew working one job at a time. Two crews on separate jobs at once would be a later design change.

### What the availability check returns

For each date, the availability check returns the open start times and, for each closed time, the reasons it is closed, each under the name of its rule. A closed day gives the day's reasons instead, such as "Sunday is a closed day" or "Too soon: bookings need 2 days' notice". It reads everything for a range of dates in a few database queries, so it answers 90 days at once.

- **Start times.** An empty day offers every half hour from its Open time to its Latest start. A date exception with different hours uses its own Open and Latest start.
- **A placed start.** A day that already has one job offers the placed start after it instead: that job's end plus the buffer, rounded up. A placed start that would leave the second job ending after Close is not offered. The owner may book the second job at any time after the placed start that falls on the rounding step and still ends by Close ([decision 0094](../decisions/0094-how-the-availability-check-places-and-shares.md)).
- **Drive between jobs** comes from the drive times below, leaving at the first job's end. Without a location for both addresses, the buffer is the minimum buffer alone, and the reason says so.
- **Time Off.** The check reads the local copy of the Time Off calendar, and of any event added to the Jobs calendar by hand, which the calendar sync keeps up to date (see [Calendar sync and conflict rules](#calendar-sync-and-conflict-rules)). Until the calendars are connected the copy is empty and blocks nothing.
- **Canceled jobs** don't count. Requested, booked and completed jobs do.

### Eastern time in every rule

Every scheduling rule is in Eastern time ([decision 0048](../decisions/0048-times-utc-shown-eastern.md)).

- **A lead time in days turns over at midnight Eastern.** At 11:59 PM Eastern on a Monday, two days' notice still makes Wednesday the first bookable date, though it is already Tuesday in UTC. A lead time in hours counts real hours from the moment of booking.
- **Start times are Eastern clock times.** 8:00 AM is 8:00 AM on both sides of the change to and from daylight saving time.
- **Lengths of time are real minutes.** A two-hour job starting at 12:30 AM on the day daylight saving time ends finishes at 1:30 AM standard time, and the next job's placed start, after the 60-minute buffer, is 2:30 AM.
- **A start time the clocks skip,** such as 2:30 AM on the day daylight saving time starts, is closed with that reason.

## Price & book in the control app

**Price & book** shows every day from today to the end of the control app scheduling window for a job, from the same availability check ([decision 0180](../decisions/0180-one-screen-for-price-and-open-times.md)), two weeks at a time as the list scrolls. The time on site comes from the pricing engine. The address, picked from Google's suggestions or found with the Census geocoder, counts the drive to or from a job already booked that day. An open day lists its open start times, placed starts included; a day with none names the reason in a word: Closed, Time off, Too soon, Too far ahead, Booked (two jobs already) or Doesn't fit (a second job doesn't fit after the first). A start time opens the booking filled in; a manager's **Override** opens it for any day, through the outside-the-rules flow. The screen only shows the check's answers. A job with no set price has no open times.

## Open times on the website

The website asks the same availability check through the public API, for a quote's time on site and the customer's address ([public-api.md](public-api.md#open-times-get-open-times)). It shows only the open start times, never why a time is closed, and estimates any drive not already cached instead of asking Google, so browsing never uses the day's Routes calls. A booking checks its time again, with real drive times, under a lock on the day, so two customers can never book the same time ([decision 0100](../decisions/0100-public-api-quotes-and-bookings.md)).

## Two jobs a day

A day holds at most two jobs, of any services, when both fit ([decision 0158](../decisions/0158-business-hours-booking-policies-and-two-jobs-a-day.md)). The first job starts between Open and the Latest start. The second starts after the first job's scheduled end plus the buffer and must end by Close. Example: an 8:00 Monthly Maintenance job of 3 hours on site ends at 11:00. With a 42-minute drive the buffer is the 60-minute minimum, so the second job starts at 12:00; with a 72-minute drive it starts at 12:15, rounded up from 12:12. A Full Detail that runs most of the day leaves no room for a second job, so the day shows as Doesn't fit.

The 60-minute minimum buffer is the owner's rule. Rounding a later job's start up to the next quarter hour was confirmed by the owner on 2026-11-04 ([decision 0093](../decisions/0093-quarter-hour-rounding-confirmed.md)).

## Maintenance plans are booked by the owner

Monthly and Quarterly Maintenance never appear on the website. The owner books them in the control app, as a single visit or a repeating series ([../guides/booking-a-job.md](../guides/booking-a-job.md)).

- **A Monthly series** repeats on the same day of each month and **a Quarterly series** every three months, at the same arrival time. In a month too short for that day, the visit falls on the month's last day.
- **Each visit is its own job,** priced from the pricebook in effect on its own date, with its own quote, so a series can span a price change. A series has 2 to 24 visits.
- **Each visit is checked against the scheduling rules,** with the control app scheduling window. A visit outside them, such as one past that window, is listed by date in the alert, and a manager books the series with one reason, logged with each visit outside the rules. The control app also warns when a job overlaps another that day.

## The two Google Workspace calendars

| Calendar | Who writes to it | What it holds |
| --- | --- | --- |
| Dixie Detail Jobs | The system only | One event per appointment, covering the whole time on site. The title carries the service and vehicle, the location is the job address for one-tap directions, and the notes hold the customer's phone, services, total and payment method. A "Drive to job" block precedes it |
| Dixie Detail Time Off | The owner | Days off, holidays, appointments and anything else that should block time. An all-day event closes that day; a timed event blocks only its own time |

Both calendars exist under the owner's Workspace account, set to Eastern time (created 2026-10-11).

## Calendar sync and conflict rules

The database is the only record of appointments ([decision 0057](../decisions/0057-calendar-sync-and-conflict-rules.md)). The app writes the Jobs calendar and reads the Time Off calendar; neither calendar ever changes an appointment. The sync is built (Phase 3, Step 3); how it works is in [decision 0098](../decisions/0098-calendar-sync-queue-and-worker.md), and how to connect it in [../operations/connecting-the-google-calendars.md](../operations/connecting-the-google-calendars.md).

### How the sync runs

- **A queue in the database.** Booking, moving, changing, canceling or removing a job, and closing or reopening a date, add a task (one for each day of a range) in the same database transaction, so a booking never waits for Google and no change is lost.
- **The calendar worker,** a container of its own in the stack, pushes each task within seconds. While Google is down it tries again after 30 seconds, then waits twice as long each time, up to 15 minutes. It survives restarts, because the queue is in the database.
- **Every Time Off check** (5 minutes at launch) the worker copies the Time Off calendar, flags clashes and checks the Jobs calendar for edits made in Google.
- **Every night at 3:35 AM** `dixie-calendar-check.timer` runs the full check, `python manage.py sync_calendars`, which compares every appointment and closed date from today on with the Jobs calendar and repairs any difference. It reports to Healthchecks ([../operations/monitoring.md](../operations/monitoring.md)).
- **The first run.** `python manage.py sync_calendars --dry-run` prints every event the Jobs calendar should hold, changing nothing; `python manage.py sync_calendars` then creates them.
- **Past jobs are left alone.** The check covers today on; a job's event stays on the calendar after the day.

### Access to the calendars

- The core app connects through a Google service account that both calendars are shared with: edit rights on Jobs, read rights on Time Off. Nothing else in the Workspace is visible to it.
- Customers are never added as event guests; they get texts instead, and guests would make Google email them.
- When a helper joins, Jobs is shared with them as view-only.

### Jobs calendar: the app writes, the owner reads

1. Each booked or completed appointment has one event and one "Drive to job" block, linked to it by an ID stored on the appointment (its calendar key) and in the events' private extended properties. The event IDs are made from the key.
   - **The job event** covers the whole time on site. Its title is the service and the vehicle, such as "Full Detail · 2019 Toyota RAV4, blue"; its location is the job address; its notes hold the customer's name and phone, the services, the total and the payment method. A job imported without its times shows as an hour.
   - **An unconfirmed job's event** uses Google's yellow event color, Banana (color 5), and its notes add "Not confirmed yet: call to confirm." or "… waiting for a text reply." Once the job is confirmed the event has no color of its own, so it shows in the calendar's color again ([decision 0112](../decisions/0112-confirming-bookings-from-new-customers.md)).
   - **The Drive to job block** runs from the leave time to the arrival time, with a notification at the leave time. The leave time is the job's drive time plus the time-to-leave buffer (10 minutes at launch) before arrival: the drive from the home base at booking, and on the day the drive the morning refresh measured, which moves the block ([Time-to-leave alerts](#time-to-leave-alerts)). A job with no drive time recorded, such as one with no address location, has no block.
   - A canceled or removed job's events are deleted, so the Jobs calendar never shows canceled jobs.
   - A test record, such as the smoke test's booking, never goes on the Jobs calendar ([public-api.md](public-api.md#test-records)).
2. Booking, moving or canceling an appointment updates its events within a minute. If Google is down, the change waits in a queue and retries; a booking never waits for Google.
3. Appointments change in the control app, not in Google. A Jobs event edited in Google, its color included, is restored to the app's version at the next check, within 5 minutes, and the control app notes the reset on Schedule, under "to settle", and on the job. A Jobs event deleted in Google is recreated and noted the same way.
4. An event added to Jobs by hand counts as busy time and is flagged on Schedule, under "to settle", so the owner can move it to Time Off or delete it. The app never deletes it; the flag goes away when the event does.
5. Days closed in the control app show on Jobs as all-day "Closed" events.
6. A full check every night compares future appointments with the Jobs events and repairs any difference: missing events are created, edited ones put back, and app events for jobs no longer booked deleted.

### Time Off calendar: the owner writes, the app reads

1. An all-day event closes every day it covers.
2. A timed event blocks only its own time, plus the buffer setting (0 minutes at launch). A job that fits before or after it can still be booked.
3. Every event counts, repeating events included. The Free/Busy setting is ignored, because Google marks all-day events "Free" by default.
4. Deleting an event reopens its time at the next check.
5. The app checks Time Off every 5 minutes and again when a booking is submitted.
6. Time off added over a booked appointment never cancels or moves it. The control app flags the clash on Schedule, under "to settle", with **Keep**, **Reschedule** and **Cancel**; only a manager keeps or cancels. A kept clash stays kept. A clash that goes away, because the job or the time off moved, clears itself. A new clash also notifies everyone who has push notifications on (decision 0140).

### Blocked time on the schedule

Every view of the control app's Schedule screen (Schedule, Day, 3 Days, Week and Month) shows blocked time in gray ([decision 0167](../decisions/0167-blocked-time-on-the-schedule.md)). It is read from the same stored copy as the availability check, so opening a page never calls Google. Showing it changes no rule.

- **A timed event** is a block at its Eastern times, labeled with its title. One that runs past midnight has its part on each day.
- **An all-day event** is a "Time off" bar on every day it covers, and those days are marked closed.
- **A repeating event** shows every occurrence, as far ahead as the copy reaches: the longer scheduling window plus 31 days, never less than 400 days ([decision 0172](../decisions/0172-website-and-control-app-scheduling-windows.md)), so a job booked at the far end of either window still sees Time Off.
- **A date closed in the control app** is a "Closed" bar with its reason. A weekday that is always closed, such as Sunday, is only shaded.
- **An event added to the Jobs calendar by hand** shows like Time Off, because it blocks booking too.
- **Titles are for managers.** Anyone else sees "Time off", here and everywhere else in the control app: a job's page, Alerts and the off-hours alert included. The Google calendars have their own sharing.
- **Tapping a block** opens a read-only screen with the title, times, source ("Dixie Detail Time Off calendar") and **Open Google Calendar**. The app never edits the Time Off calendar.
- **A booked job under Time Off** shows beside it, marked "Time Off clash", or "Time Off clash, kept" once a manager keeps it.
- **Past Time Off stays** as it was last copied. Each check asks Google only for events from yesterday on.

### When Google is unreachable

- Booking keeps working, because the database is the source of truth. Jobs changes queue and catch up later; availability uses the last copy of Time Off.
- If that copy is more than 60 minutes old, the control app shows a warning at the top of the Schedule screen, in every view, and on the booking form, with Google's last error. Until the calendars are connected, the same place says so.

## Time-to-leave alerts

Built in Phase 4, Step 4 ([decision 0141](../decisions/0141-the-day-of-a-job.md), from [decision 0023](../decisions/0023-time-to-leave-alert.md)). Each job sends a push when it is time to leave: the drive time plus the time-to-leave buffer (10 minutes) before the arrival time. A 25-minute drive to an 8:00 job gives "Leave by 7:25 for Sam's Full Detail at 8:00 (25 min)".

- **Drive time** is measured at booking from the home base, and again on the morning of the job.
- **The morning refresh.** At 6 AM Eastern (the setting **Recheck drives at**), once a day, the calendar worker measures the drive of each of today's booked jobs not started yet, asking Google with that morning's traffic even when the drive is cached.
  - **From where.** A later job the same day starts from the previous job's address, for the same person, or any earlier job when nobody is assigned. The first job starts from the first assigned person's start point: their own, set by a manager on their staff page, or the home base.
  - **Within Google's daily caps.** When Google can't be asked, a drive Google measured is kept rather than replaced by an estimate.
  - **A drive that changes by more than 10 minutes** (a setting) notes itself on the job, such as "Drive 38 min from the previous job on Dec 3 at 6:00 AM, was 25 min."
  - The job's **Drive to job** block on the Jobs calendar moves with it.
- **Delivery.** A push notification from the control app ([decision 0140](../decisions/0140-push-notifications-in-the-control-app.md)) to each staff member assigned to the job, or the default staff member when nobody is ([decision 0148](../decisions/0148-notification-settings-and-one-way-to-notify.md)), who has notifications on and **Today's job alerts** left on. One missed while the worker was down isn't sent after the arrival time.
- **Contents.** The leave time, the customer's first name and the service, the arrival time and the drive; never the address. Its buttons are **On my way**, which texts the customer at once, and **Directions**, which opens Google Maps directions to the address.
- **Backup.** The "Drive to job" block on the Jobs calendar from the leave time to the arrival time, with a calendar notification.
- **Settings.** The buffer, the refresh time and the change worth noting are on the Booking rules screen; the home base on Locations; each person's start point on their staff page.

## On my way

**On my way**, from the time-to-leave notification or the job screen, texts the customer "Dixie Detail: Kris is on the way and should arrive around 8:05." ([text-messages.md](text-messages.md)).

- The time is now plus the job's current drive, rounded up to 5 minutes.
- The name is the first name of whoever tapped. With the setting **Staff name** off (**More, Texts**, in **Timing**), it reads "Dixie Detail: We're on the way and should arrive around 8:05."
- Once per job. A second tap says when it went; the job screen offers **Send it again**.
- The texts mode and consent apply; quiet hours don't, since someone tapped it. It is the only text sent on the day of a job.

## Drive times

Built in Phase 3, Step 1 ([decision 0091](../decisions/0091-google-calls-counted-capped-and-cached.md)). The alert, the "Drive to job" block and the gap between jobs use them as those are built.

- **From Google's Routes API,** with traffic predicted for the time of day. A drive from the home base counts back from the arrival time: traffic is predicted for the departure.
- **Cached** by the two addresses and the hour of the day, Eastern, for 30 days, so a search over many start times asks Google once per pair and hour.
- **When Google can't be reached,** or the day's cap on Routes calls is reached, the drive time is estimated from the straight-line distance times 1.3, at 40 mph, and marked "Estimated" wherever it is shown. An estimate is not cached.
- **The home base** is a database setting on the control app's **More → Locations** screen, checked with the Census geocoder. It is the owner's home, so it is never written to the repository or the docs. The road factor, speed, cache time and Google's daily caps are on the same screen.
- **At booking,** each job records its drive from the home base, in minutes, and whether it was estimated. Changing the job's address or start works it out again.

Drive times come from Google Maps Platform, inside its free monthly allowance; each call is counted, and the month's counts are on **More → Locations**.

## Arrival and departure times by one tap

Built in Phase 4, Step 4 ([decision 0141](../decisions/0141-the-day-of-a-job.md), from [decision 0062](../decisions/0062-arrival-and-departure-by-one-tap.md)). Each appointment records when the crew arrived and departed. The control app shows departed as **Completed**; the stored names stay `departed` ([decision 0178](../decisions/0178-today-and-completed.md)).

- **Arrived.** A push at the arrival time asks "Arrived?", with an **Arrived** button; Today and the job screen have the same button. It isn't asked once recorded.
- **Completed** works the same way, with a push at the expected end (for up to 3 hours after it). It marks the job completed at that time, which starts the review request's timing, and opens the job's payment screen.
- **Location.** A tap on Today or the job screen takes one location reading, if the browser allows it, and stores only how far the phone was from the job's address, in meters; never the coordinates. A tap on the notification records the time only. No background location: the control app is a web app, which can't use it.
- **What is stored.** Each time, and how it was recorded: from the notification, on the job screen, edited, or automatic (for the companion app, later). A second tap changes nothing. **Completed** is the only way to finish a job; **Mark booked** undoes it and clears its Completed time, logged like an edit ([decision 0179](../decisions/0179-the-job-and-payment-screens.md)).
- **Edits.** A manager changes either time under **Times** on the job screen; each change is logged with the time before and after, who and when.
- **Only for us.** Arrived and Completed never text the customer; On my way is the only text on the day.
- **Staff.** With staff, times are recorded only at job addresses during their assigned jobs, with their agreement.
- **Why it is recorded.** **More, Time on site** compares each job's actual time on site, Arrived to Completed, with the estimate it was booked with, and averages the difference per service and vehicle class, so the pricebook's hours can be checked.

Automatic arrival and departure is a later add-on, not scheduled: a small native Android companion app using Android geofencing. It is described in [decision 0062](../decisions/0062-arrival-and-departure-by-one-tap.md) and listed in the [roadmap](../overview/roadmap.md).
