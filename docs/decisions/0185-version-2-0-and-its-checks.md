---
id: 185
title: "Version 2.0 is finished, and the test run keeps its limits"
summary: "The control app says Version 2.0 on More. The test run now fails on wording over the limits, and on a screen more than three taps from Today. The design folder is gone; the UI guide holds its rules."
date: 2026-12-23
area: control-app
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-23
supersedes: []
superseded_by: []
tags: [control-app, ui, wording, tests]
related: [docs/decisions/0176-control-app-v2.md, docs/guides/control-app-ui.md, docs/reference/control-app.md, tools/check_control_ui.py, app/control/test_three_taps.py]
---

# 0185: Version 2.0 is finished, and the test run keeps its limits

## Context

[Decision 0176](0176-control-app-v2.md) set the layout, the word limits and "about three taps", and rebuilt the screens in ten steps. Until the last one, the word limits were a report no one had to read, and nothing measured the taps. The approved design was kept in a folder of the repository while the work went on.

## Decision

- **More shows "Version 2.0",** under You. It is a line of text, changed by hand with the next version.
- **The word limits are part of the test run.** `tools/run-tests.sh` runs `tools/check_control_ui.py --words`, which fails on a heading or button over 3 words, help over 12, or an "i" over 30. Form labels, help set in the code, alert titles and saved messages are held to the same limits by eye, because their words are built in Python.
- **Every screen is three taps from Today at most.** `app/control/test_three_taps.py` signs in, puts something on every list, follows every link from Today and names any screen that is further or that no link reaches.
- **Two screens take four taps, on purpose,** and are listed in the test: one settings change's booked jobs, behind the list of every job that waits on Booking rules; and the question before a review is deleted, on that review.
- **The design folder is deleted.** The [UI guide](../guides/control-app-ui.md) holds the rules that last.

## Alternatives considered

- **Count the words in the Python strings too.** Many are built from names, amounts and dates, and some are read by customers, so a count would flag the wrong ones. They were gone through by hand instead.
- **Bring the last two screens within three taps.** Each would need a new link on a busier screen for something done a few times a year.
- **Show the commit instead of a version.** It means nothing to the people who use the app.

## Consequences

- A pull request with wordy screens, or a screen no link reaches, fails its checks.
- A screen reached only by a form, a fragment or a notification has to be listed in the test with how it is reached.
- The earlier decisions that link to 0176 still hold; only the drawings are gone, and Git history keeps them.
