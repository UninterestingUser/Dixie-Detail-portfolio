---
id: 184
title: "One service at a time in the pricebook, and a vehicle's class before its folds"
summary: "Chips pick the pricebook's service while one form keeps every price. Hours read 6:30 and are typed as 6:30 or 6.5, prices are whole dollars. Vehicles counts each row, and a model opens on its class and why."
date: 2026-12-23
area: control-app
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-23
supersedes: []
superseded_by: []
related: [docs/decisions/0176-control-app-v2.md, docs/decisions/0069-booking-staffing-and-publishing-in-the-control-app.md, docs/decisions/0076-catalog-screens-in-the-control-app.md, docs/decisions/0077-linking-vehicles-to-the-catalog.md, docs/decisions/0079-approval-list.md, docs/decisions/0084-booked-jobs-with-no-vehicle-or-class.md, docs/decisions/0161-monthly-maintenance-hours-and-two-person-crew-factor.md, docs/guides/editing-the-pricebook.md, docs/operations/using-the-catalog-screens.md, app/control/pricebook_views.py, app/control/catalog_views.py]
---

# 0184: One service at a time in the pricebook, and a vehicle's class before its folds

**Status:** accepted · **Date:** 2026-12-23 · **Area:** control-app

## Context

The pricebook was one long page of tables, with hours as "4.5" and prices as "$330.00". The vehicle screens put long explanations before what they explained, and a model's class was one card among many.

## Decision

- **Chips pick the service**, at every width. Add-ons and Rules are chips too. Without JavaScript every table shows.
- **Every table stays in the draft's one form**, so a save sends every price, shown or not.
- **Hours read as hours and minutes**, "6:30". A draft's box takes "6:30" or "6.5" and saves the same value. A box left as shown keeps its stored hours: 4.875 shows as "4:53" and stays 4.875. Typing "4:53" over another value saves 4.883.
- **Prices are whole dollars**, with cents only when a price has them. Jobs and payments keep cents.
- **A draft that can't be read comes back as typed.** Nothing is saved, each box is named and its chip is red. Before, only messages came back and the typing was lost.
- **Booked-job choices are chips** that say the amounts: "Keep $250.00", "New $300.00", "Custom". The steps, defaults and log are the same.
- **Vehicles** has a row each for To classify, Rules, Classes, Differences and Approvals, with its count, and the last data refresh.
- **A model's screen** opens on its class and why. Facts, years, overrides, test price and history are folds. A refused override opens its fold with what was typed.

**What it amends:**

| Decision | What changes | What stands |
| --- | --- | --- |
| [0069](0069-booking-staffing-and-publishing-in-the-control-app.md) | One service shows at a time, in place of every table at once | Drafts, publishing and the choice for each booked job |
| [0161](0161-monthly-maintenance-hours-and-two-person-crew-factor.md) | The time choices' names | The new time is the default |
| [0076](0076-catalog-screens-in-the-control-app.md), [0077](0077-linking-vehicles-to-the-catalog.md), [0079](0079-approval-list.md) | Names, folds and counts | Who may change what, previews, and what each button does |

## Alternatives considered

- **A form for each service.** Prices changed under one chip would be lost when another is saved.
- **Rounding stored hours to the minute**, so the box and the stored value match. That would change booked times and the website's hours.

## Consequences

- A box whose hours aren't a whole minute shows a rounded time; only the data file shows the exact one.
