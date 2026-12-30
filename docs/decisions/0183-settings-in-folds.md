---
id: 183
title: "Settings in one line each, opening to edit, and Texts in four parts"
summary: "Booking rules has a line a day and a fold a group, each showing its value, saved together. Each setting has a few words under its name. Texts has Status, Wording, Timing and Log. A mistake opens its fold."
date: 2026-12-23
area: control-app
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-23
supersedes: []
superseded_by: []
related: [docs/decisions/0176-control-app-v2.md, docs/decisions/0056-scheduling-rules-are-settings.md, docs/decisions/0136-the-reminder-and-the-review-request.md, docs/decisions/0148-notification-settings-and-one-way-to-notify.md, docs/decisions/0158-business-hours-booking-policies-and-two-jobs-a-day.md, docs/decisions/0162-the-carriers-keywords.md, docs/decisions/0169-an-advance-reminder-for-jobs-booked-well-ahead.md, docs/decisions/0172-website-and-control-app-scheduling-windows.md, docs/reference/control-app.md, docs/reference/scheduling-and-calendars.md, app/control/scheduling_forms.py, app/control/scheduling_views.py, app/control/text_views.py]
---

# 0183: Settings in one line each, opening to edit, and Texts in four parts

**Status:** accepted, amended by [0197](0197-two-line-sale-prices-a-closed-day-sentence-and-schedule-under-more.md) · **Date:** 2026-12-23 · **Area:** control-app

## Context

Booking rules showed every field and its explanation at once: seven cards of hours, then eight boxes. Finding the lead time meant scrolling past everything else. Texts was one page of long paragraphs with its two forms in the middle.

## Decision

- **Booking rules** has one line a day, "8:00–6:00 · latest start 9:00", with its switch, and one fold for each group, showing its current value: "2-day lead · 90 days". Tap a line to edit it.
- **One form and one Save.** A closed fold still sends its fields, so a save keeps what isn't open.
- **Closed days** (date exceptions) is a fold among them. Each day is added, changed and removed by buttons of its own, which send a form of their own.
- **A mistake is never out of sight.** Its fold comes back open, a notice on top names it, and the rest of what was typed is kept. A closed day refused comes back the same way, where before only a message came back.
- **A fold with a change in it** reads "Not saved yet" until it is saved.
- **Every setting has a few words under its name.** They are on the form, not the model, so the Django admin keeps the longer help and there is no migration.
- **Texts** has four parts: Status, Wording, Timing and Log. A wide screen shows them all. The scheduled texts and the keyword replies keep their own Save.
- **"Early reminder"** is the name of the text sent days before a job booked well ahead, on every screen and in its reasons. The stored kind and the Django admin still say advance reminder, and so do reasons already saved.
- **Every other settings screen** is in the same style. A longer explanation is behind the "i".
- **Time on site** says "25 min longer" and gives times in hours and minutes.

**What it amends:**

| Decision | What changes | What stands |
| --- | --- | --- |
| [0169](0169-an-advance-reminder-for-jobs-booked-well-ahead.md) | The advance reminder is called Early reminder | When it goes, to whom, and its wording |
| [0148](0148-notification-settings-and-one-way-to-notify.md) | Switches in place of checkboxes; shorter descriptions; the two logs are folds | The kinds, their order and their defaults |
| [0158](0158-business-hours-booking-policies-and-two-jobs-a-day.md) | A line a day in place of a card a day; Booking policies is called Limits | Every rule, and how hours are checked |
| [0162](0162-the-carriers-keywords.md) | The switches are in Timing, under Keyword replies | What each switch does, and off to start |

## Alternatives considered

- **A Save in each fold.** A change to one group can make another wrong, such as the lead time and the windows, so they are checked together.

## Consequences

- The names in older decisions and history differ from the screen's. [scheduling-and-calendars.md](../reference/scheduling-and-calendars.md) lists each setting with the screen's name.
