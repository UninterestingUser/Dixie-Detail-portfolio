---
id: 153
title: "Check availability replaces Open times"
summary: "The Schedule screen's bottom button opens Check availability: the job chosen as on the website, then each day with open times that open a filled-in booking, a reason on gray days, and a manager's Override."
date: 2026-12-03
area: control-app
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-22
supersedes: []
superseded_by: []
related: [docs/decisions/0152-five-tabs-and-a-ui-guide.md, docs/decisions/0056-scheduling-rules-are-settings.md, docs/decisions/0096-booking-off-hours-inline-and-calendar-views.md, docs/guides/booking-a-job.md, docs/reference/scheduling-and-calendars.md, docs/reference/control-app.md, app/control/availability_views.py, app/control/test_availability.py]
---

# 0153: Check availability replaces Open times

**Status:** superseded in part by [0176](0176-control-app-v2.md): it is the Book tab; and by [0180](0180-one-screen-for-price-and-open-times.md): the screen is Price & book, with the price, and its days load as you scroll; the rest stands · **Date:** 2026-12-03 · **Area:** control-app

## Context

Booking a job in the control app started from the customer: find them, open **Book a job**, then try dates until one fit. The **Open times** screen showed what the availability check allowed, but it was built to test the settings. It asked for a vehicle class instead of the vehicle, listed every closed time with its full reason, and couldn't book anything. A phone call usually starts the other way round: "When can you do a Full Detail on my RAV4?" The owner asked for a screen that answers that and books from the answer (control app UI pass, task 2).

## Decision

- **The Schedule screen's bottom button** is **Check availability**. It replaces "Book a job", which only sent you to Customers. `/open-times/` redirects to it.
- **The job is chosen as on the website,** with the same vehicle catalog (`publicapi.catalog`) and pricing engine:
  - year, make and model, with the size question only when the catalog can't settle it, or a vehicle class for one not listed;
  - then the services priced for that vehicle, the condition level where the service takes one, and the add-ons that go with the service;
  - the crew;
  - the street and ZIP code only when a second job could share a day. They're found with the Census geocoder, which is free, to count the drive.
  
  Each choice narrows the next. The time on site comes from the pricing engine (`booking.job_to_place`), never worked out separately.
- **One row for every day** from today to the furthest bookable date, labeled date first ("Dec 19 – Saturday"):
  - open start times as green buttons;
  - a gray row with one word for a day with none: Closed, Time off, Too soon, Booked or Doesn't fit (Too far ahead can't appear inside the window).
- **A start time books,** after one step that picks the customer or adds a new one. The booking screen opens with the vehicle, services, condition, crew, date and time filled in. If the customer has that year, make and model on record, it is picked. Otherwise the booking offers to add it and comes back filled in.
- **Override,** a blue button the same size as the time buttons on every day, shows for managers only. It opens the same booking for that date with the time to pick. The booking screen's existing flow applies: the broken rules listed, a reason required, and a RuleOverride logged with the job. A helper can't book outside the rules, as before.
- **No rule changes.** The screen shows the existing availability check's answers (`availability.open_times`) and nothing else.

## Alternatives considered

- **Keep Open times as well, for testing the settings.** The new screen answers the same question with the real vehicle and services, and a manager who overrides still sees the full reasons on the booking screen.
- **Pick the customer first, as before.** That keeps the old order of a call ("who is it for?") but hides the open days until a customer is found. The customer step comes last instead, and the customer page's own **Book a job** still works.
- **The Google address lookup for the address.** Each lookup costs a Place Details call. The address only matters for the drive between two jobs on one day, so the free Census geocoder, or no address at all, is enough.

## Consequences

- `OpenTimesForm`, the open-times view and its template are removed. Their tests moved to `control/test_availability.py`.
- The booking screen accepts the checked job in its address, and the new-customer and new-vehicle forms pass it on, so the booking opens filled in after either.
- The booking screen follows the UI guide's head: a back arrow, no Cancel button.
- A search lists up to 91 days, each needing the check's start times. That's fast at the business's size, and no day asks Google for a drive unless an address was given.
