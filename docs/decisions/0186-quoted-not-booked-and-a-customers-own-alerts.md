---
id: 186
title: "Quoted, not booked, and a customer's own alerts"
summary: "A quote request with a saved price stays on Alerts until it is booked or declined, and is booked from its open days. A customer's screen lists the open alerts about them. Smaller fixes to Move, Reprice and the QR code."
date: 2026-12-23
area: control-app
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-23
supersedes: []
superseded_by: []
tags: [control-app, alerts, requests, ui]
related: [docs/decisions/0107-default-staff-and-needs-you-for-decisions.md, docs/decisions/0156-the-alerts-tab.md, docs/decisions/0177-move-and-reprice.md, docs/decisions/0182-alerts-requests-and-money.md, docs/reference/control-app.md, docs/guides/handling-website-bookings.md, docs/guides/control-app-ui.md, app/control/action_items.py, app/control/request_views.py]
---

# 0186: Quoted, not booked, and a customer's own alerts

**Status:** accepted · **Date:** 2026-12-23 · **Area:** control-app

## Context

The owner used version 2.0 and listed what got in the way. Saving a quote request's price took it off Alerts, so a customer who hadn't answered yet was easy to forget. Its status said "Price sent", though the app sends nothing. Booking it meant typing a date and a time without seeing which were open. And nothing on a customer's screen said that something about them was waiting.

## Decision

- **A new action item, "Quoted, not booked",** in Requests: every open quote request with a saved price and no job. It shows the customer's first name, the vehicle, the price before tax and when the price was saved, and its **Book** opens the request at its days. Only booking or declining clears it. It is never pushed, because the owner just saved that price. A request without a price stays "Quote request", with **Price it**. This adds to the list in [decision 0107](0107-default-staff-and-needs-you-for-decisions.md) and to the kinds and buttons in [decision 0156](0156-the-alerts-tab.md).
- **A customer's screen lists the open items about them,** under the top card and whichever part shows. Each item names its customer, and the screen filters the person's own Alerts by it. So there is one set of rules, and nobody sees there what their Alerts wouldn't show.
- **A quote request is booked from its open days,** the list Move and Price & book share, for the saved quote's length and the request's address, with **Override**. It posts what it did before, so the checks, the crew, the logged reason and the text are the same. Offline and second-vehicle requests keep their date and time boxes, because the customer already asked for a time.
- **The saved price is a card,** with **Change price** and **Decline** under it. Above the price box, the pricebook's price at every condition that has one, not only the highest.
- **"Quoted" is shown for the status "Price sent".** The stored label stays, since changing it is a migration.
- **On Move, Text customer is in the bar** above the time, in view while the days load.
- **Reprice's reasons are Condition, Discount and Other.** "Customer asked" is gone; reasons already saved keep it. This changes [decision 0177](0177-move-and-reprice.md).

## Alternatives considered

- **Push "Quoted, not booked" after a few days.** The owner wants it listed, not a reminder; the bell's count already shows it.
- **Clear it after a set time.** A forgotten quote would then disappear the way it does now.
- **Separate queries for the customer's screen.** They would drift from Alerts, and would need their own rules for what staff see.

## Consequences

- The bell counts priced requests, so declining the ones that went nowhere keeps the count honest.
- A shared phone number is one item, on the screen of the customer Alerts names, though it concerns every record with that number.
- A Stripe payment not on a job names no customer, so it is on Alerts only.
