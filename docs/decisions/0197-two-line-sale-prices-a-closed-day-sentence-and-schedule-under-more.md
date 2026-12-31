---
id: 197
title: "Two-line sale prices, a sentence for closed days, and Schedule under More"
summary: "A sale price has a line of its own with the sale name, the website writes the closed-day sentence from a reason the owner types, and Booking rules is now called Schedule."
date: 2026-12-30
area: website
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-12-30
supersedes: []
superseded_by: []
tags: [website, promotions, closed-days, control-app, wording]
related: [site/src/scripts/booking/main.js, site/src/lib/closures.js, site/src/components/ClosedNotes.astro, app/publicapi/catalog.py, app/scheduling/migrations/0013_reasons_for_customers.py, app/control/static/control/app.js, docs/reference/closed-days.md, docs/reference/booking-flow.md, docs/reference/public-api.md, docs/decisions/0059-quoted-price-is-price-of-record.md]
---

# 0197: Two-line sale prices, a sentence for closed days, and Schedule under More

**Status:** accepted; amended by [0204](0204-sale-and-its-name-at-the-right.md) · **Date:** 2026-12-30 · **Area:** website

## Context

The owner listed what read badly in use. On the booking page, a sale squeezed two prices onto one line and didn't say which sale it was. A closed day's note was typed as a whole phrase, "Closed for Christmas", with the dates after it. And "Booking rules" under More was not where anyone looked for the schedule's settings.

## Decision

- **A sale price takes two lines** on a service or an add-on: its name with the regular price crossed out, then the sale's name with the sale price under the regular one. A long sale name wraps; a price never does. The API sends both prices and the sale's name, and the browser works nothing out (decision 0059).
- **The website writes the closed-day sentence,** and the owner types only the reason: "We will be closed on Friday, January 1 for New Year's Day.", or for a range "We will be closed Thursday, December 24 through Saturday, December 26 for Christmas." The field is **Reason for customers**, with the finished sentence under it as it is typed.
- **Saved notes lose a "Closed for" at the start,** by a migration. The site and the form drop it too, since the website is published before the server is deployed.
- **The page at `/settings/scheduling/` is called Schedule.** Find a setting still finds it by "booking rules". Other screens call it "More, Schedule", because a tab is called Schedule too.

**What it amends:**

| Decision | What changes | What stands |
| --- | --- | --- |
| [0183](0183-settings-in-folds.md) | The name of the Booking rules screen | Its lines, folds and one Save |
| [0189](0189-promotions-apply-by-the-day-a-price-is-set.md) | How a sale price looks on the booking page, and the sale's name in the API | When a sale applies, and that sale prices are asked of the server |
| [0192](0192-closed-days-as-ranges-with-a-note-on-the-website.md) | The note is a reason inside the website's sentence | Where the note shows and for how long; no reason, no note |

## Alternatives considered

- **Send the finished sentence from the API.** The dates of a yearly closure and the page's wording are the website's; the API would then hold page text.
- **Rewrite every saved note.** Only "Closed for" can be dropped safely. Another phrase is the owner's to reword.

## Consequences

- The sentence is written in two places, the website and the control app's preview. `tools/test-app-js.mjs` checks they agree.
- A saved note that is a phrase of another kind, such as "Office closed", reads wrong until it is reworded.
