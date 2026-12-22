---
id: 154
title: "Compact day buttons on Check availability"
summary: "Check availability's start-time and Override buttons are compact and one height, with times without AM or PM and a tap area at least 32 px tall: the one exception to the UI guide."
date: 2026-12-03
area: control-app
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-22
supersedes: []
superseded_by: []
related: [docs/decisions/0153-check-availability.md, docs/decisions/0152-five-tabs-and-a-ui-guide.md, docs/guides/control-app-ui.md, app/core/formats.py, app/control/static/control/app.css]
---

# 0154: Compact day buttons on Check availability

**Status:** superseded in part by [0176](0176-control-app-v2.md): start-time buttons are 40 pixels high; the rest stands · **Date:** 2026-12-03 · **Area:** control-app

## Context

Check availability lists every day in the booking window with its open start times as buttons ([decision 0153](0153-check-availability.md)). At the UI guide's 44-pixel targets and "8:00 AM" times, a day's three or four times plus Override took two lines on the phone, and the 91 days made a very long list. The owner asked for compact buttons.

## Decision

- **The buttons are compact:** about 4 pixels above and below the text and 8 pixels on each side. They are all one height, with a small gap between them. Override matches the time buttons in size and shape, blue instead of green, and the gray reason on a closed day matches too.
- **Each button's tap area stays at least 32 pixels tall:** an invisible area around the visible button. The gaps keep neighboring areas from overlapping, so a thumb doesn't hit the next time by mistake.
- **Times show without AM or PM** on these buttons ("8:00", "8:30"), from `formats.button_clock`. A screen reader still hears the full time ("8:00 AM").
- This is the only exception to the [UI guide](../guides/control-app-ui.md)'s "8:00 AM" times and 44-pixel targets. Everywhere else stays as the guide says.

## Alternatives considered

- **Keep 44-pixel buttons and drop AM/PM only.** That helps less: each row stays tall, and the list of days stays long.
- **Drop AM/PM everywhere.** That would make other screens ambiguous. Start times sit in a narrow morning range, and a full row of them reads clearly.

## Consequences

- A start time after noon also shows without PM, such as "1:00". The schedule's start times are mornings today. If afternoon start times become common, revisit this.
