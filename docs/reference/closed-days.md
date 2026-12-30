---
title: Closed days
summary: "The one list of days the business is closed: a date, a range or a yearly repeat, what each closed day does to bookings, the alerts for booked jobs, the note on the website, and the listings to update by hand."
audience: [owner, staff, developer]
visibility: internal
status: current
updated: 2026-12-29
tags: [scheduling, closed-days, alerts, website, calendar]
related: [docs/decisions/0192-closed-days-as-ranges-with-a-note-on-the-website.md, docs/reference/scheduling-and-calendars.md, docs/reference/control-app.md, docs/reference/public-api.md, docs/reference/website-and-seo.md, app/scheduling/models.py, app/scheduling/changes.py, app/control/scheduling_views.py, site/src/components/ClosedNotes.astro]
---

# Closed days

Closed days is the list of dates the whole business is closed, or open with different hours. It is on the control app's **More → Booking rules** screen, in the **Closed days** fold. Everyone signed in sees it; only a manager changes it.

A person's own time off isn't on this list. It goes on the Dixie Detail Time Off calendar ([scheduling-and-calendars.md](scheduling-and-calendars.md#the-two-google-workspace-calendars)). While the owner is the only staff, an all-day Time Off event closes the day for the business too.

## What a closed day entry holds

| Field | What it does |
| --- | --- |
| **Date** | The day closed, or the first day of a range. It can't be changed later: remove the entry and add another |
| **Last day** | The last day of a range, inclusive, up to a year. Empty for one date |
| **Closed all day** or **Different hours** | A day with different hours has its own Open, Close and Latest start. It is always one date, with no repeat and no customer note |
| **Repeat every year** | Closes the same dates every year from the first one on. For fixed dates such as December 25; a holiday that moves, such as Thanksgiving, gets an entry each year. February 29 falls on February 28 in other years |
| **Private reason** | Shown in the control app and on the Jobs calendar, never to a customer |
| **Customer note** | Shown on the website with the dates, such as "Closed for Christmas" |

The list shows entries under way or still to come, the next one first. When two entries cover the same day, it is closed, and a closed day wins over different hours. Every change is kept in the change history, with who made it.

## What a closed day does

Every day of a range and of a yearly repeat counts the same.

- **Bookings.** The availability check refuses the day, in the control app and on the website. A manager can still book it with **Override** and a reason, which is logged. The website never can.
- **The schedule** shows a gray "Closed" bar on the day, with the private reason.
- **The Jobs calendar** has an all-day "Closed" event on each day. A yearly closure has them two years ahead, and the calendar checks add the next ones as time passes.

In code, `closed_days` and `exceptions_between` in `app/scheduling/models.py` work out the days. Nothing reads an entry's date alone.

## Booked jobs on a closed day

A booked job never moves or cancels by itself. Saving a closed day lists the booked jobs it leaves outside the rules, to keep or reschedule ([scheduling-and-calendars.md](scheduling-and-calendars.md#how-a-scheduling-settings-change-behaves)). Each one is also on **Alerts**, under **Closed days**, as "Booked, now closed" with a **Move** button.

- Tapping the alert opens the list, with **Keep as booked**.
- The alert clears once the job is moved, kept or canceled, or the day is open again.
- Rewording an entry, or closing the same day with another one, doesn't ask again about a job already kept.
- A job booked on a closed day with Override isn't an alert: a manager chose it.

## The closed day note on the website

A closure with a customer note shows it on the homepage and the booking page, with its dates, from 14 days before its first day through its last day, in Eastern time.

- **The dates are in the build.** `GET booking-options` gives each closure that has a note, a yearly one for the next two years ([public-api.md](public-api.md#closed-days-with-a-customer-note)). The page holds every note, hidden, and a short script shows it by the date. No daily rebuild is needed.
- **Saving or removing** a closed day that has a note, or had one, asks Cloudflare to rebuild the site. Without a note nothing is rebuilt.
- **Structured data has no closed dates,** because the site publishes no opening hours there. If it ever does, the closed dates go in as schema.org `specialOpeningHoursSpecification`.

## Listings to update by hand

The control app sends closed days to no public listing. **Update Manually**, at the bottom of the Closed days fold, names each one and how to set its closed days: Google Business Profile, Bing Places, Apple Maps, Facebook and Yelp. It is plain text, with nothing to tick and nothing saved. Its wording is the owner's and is outside the app's word limits.
