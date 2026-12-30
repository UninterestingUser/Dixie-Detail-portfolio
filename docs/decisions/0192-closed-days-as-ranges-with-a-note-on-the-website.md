---
id: 192
title: "Closed days as ranges and yearly repeats, with a note on the website"
summary: "The Closed days list takes ranges, yearly repeats and a note for customers. A booked job on a closed day is an alert with Move, the website shows the note by date, and the public listings are updated by hand."
date: 2026-12-29
area: scheduling
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-12-29
supersedes: []
superseded_by: []
tags: [scheduling, closed-days, alerts, website, calendar]
related: [docs/reference/closed-days.md, docs/reference/scheduling-and-calendars.md, docs/decisions/0056-scheduling-rules-are-settings.md, docs/decisions/0098-calendar-sync-queue-and-worker.md, docs/decisions/0156-the-alerts-tab.md, docs/decisions/0167-blocked-time-on-the-schedule.md, docs/decisions/0172-website-and-control-app-scheduling-windows.md, docs/decisions/0183-settings-in-folds.md, app/scheduling/models.py]
---

# 0192: Closed days as ranges and yearly repeats, with a note on the website

**Status:** accepted, amended by [0197](0197-two-line-sale-prices-a-closed-day-sentence-and-schedule-under-more.md) · **Date:** 2026-12-29 · **Area:** scheduling

## Context

The Closed days list took one date at a time. A week off was seven entries, and Christmas had to be added every year. Customers saw only a day with no times, the jobs already booked waited on a screen few open, and nothing said that Google, Bing, Apple, Facebook and Yelp still showed the usual hours.

## Decision

The list is extended; there is no second one. How it works is in [closed-days.md](../reference/closed-days.md).

- **One entry is a date or a range,** and a closed one can repeat every year. The days are worked out when they are read, never stored one by one.
- **Different hours stay one date each.** A closed day wins over them.
- **The customer note is a field of its own,** so the private reason never reaches a customer.
- **A booked job on a closed day is an alert,** in a group of its own above Confirm, with Move. An appointment has one alert, and moving the job comes before confirming it.
- **The website holds the notes and their dates from its last build,** and the browser shows each from 14 days before through the last day. It shows the dates beside the note.
- **A yearly closure is written out two years ahead** on the Jobs calendar and in the build, since neither can hold "every year".
- **Public listings are updated by hand,** from the Update Manually section.
- **Personal time off stays on the Time Off calendar,** apart from this list.

## Alternatives considered

- **A row for each day of a range or a repeat.** Every reader would stay as it was, but a change or removal would touch many rows, and a yearly closure would run out.
- **A nightly website rebuild to show and hide the note.** A build a day for a few notes a year, and a failed one would leave a note up.
- **One long Jobs calendar event for a range.** Each closed date already has its own event and its own place in the sync queue, which also settles two entries covering one day.
- **Closed dates in the site's structured data.** The site publishes no opening hours there for them to be exceptions to.
- **Sending closed days to the listings.** Most offer no way to a business this size.

## Consequences

- Anything new that asks whether a day is closed uses `closed_days` or `exceptions_between`, not an entry's date.
- A website that isn't rebuilt for two years would stop showing a yearly note.
- The listings show the usual hours until someone changes them.
