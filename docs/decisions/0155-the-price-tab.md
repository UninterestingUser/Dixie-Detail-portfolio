---
id: 155
title: "The Price tab and the quick price check"
summary: "The Price tab holds a quick price check that matches the website's quote, the vehicle catalog's search and queue line, gift cards and the pricebook; the catalog's sub-navigation gives way to rows on Price."
date: 2026-12-03
area: control-app
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-22
supersedes: []
superseded_by: []
related: [docs/decisions/0152-five-tabs-and-a-ui-guide.md, docs/decisions/0153-check-availability.md, docs/decisions/0076-catalog-screens-in-the-control-app.md, docs/guides/control-app-ui.md, docs/reference/control-app.md, app/control/price_views.py, app/control/test_price.py]
---

# 0155: The Price tab and the quick price check

**Status:** superseded in part by [0176](0176-control-app-v2.md): the Price tab is gone, and its rows are under More; and by [0180](0180-one-screen-for-price-and-open-times.md): the quick price check is part of Price & book; the rest stands · **Date:** 2026-12-03 · **Area:** control-app

## Context

Task 1 of the UI pass gave the control app a Price tab that only linked the Pricebook, the Vehicle catalog and Gift cards ([decision 0152](0152-five-tabs-and-a-ui-guide.md)). The most common price question comes on a call: "how much for a Full Detail on my RAV4?" Answering it meant opening the pricebook's tables and working out the class, the size, the condition level and the add-ons by hand, or looking the vehicle up in the catalog and using its test price, which asks for the class. The catalog also had its own row of six links along its top, a second level of tabs (control app UI pass, task 3).

## Decision

- **Quick price check, at the top of Price.** It makes the same choices as the website and Check availability, with the same code (`availability_views.Search`):
  - year, make and model, with the size question only when the catalog can't settle it, or a class for a vehicle not listed;
  - then the service, the condition level where the service takes one, and the add-ons.

  It prices with the pricing engine (`price_job`) from the pricebook version in effect today, as the website's quote does, so the two always match. It shows:
  - each line and the price before tax;
  - the time on site for one person and for two;
  - with a street and ZIP code, the sales tax and the price with tax. The address is found with the free Census geocoder, so a call never spends a Google lookup.

  It saves nothing: no quote record is kept. **Check availability** under the result opens that screen with the same choices filled in.
- **Vehicle catalog on Price.** A year, make and model search opens the model's facts and class. A line "N models waiting to be classified" opens the classification queue. Rows open Rules, Classes, Differences and Approvals. The catalog's row of links along its top is gone. Each catalog screen has a back arrow to Price, so none is more than two levels below the tab.
- **Gift cards on Price:**
  - one line with the outstanding total, opening the list;
  - **Sell a gift card**;
  - **Look up a code**, opening the card's balance and history.
- **Pricebook** is the full-width button at the bottom of Price.
- **The UI guide** applies to the catalog, pricebook and gift card screens:
  - back arrows, with no Cancel buttons;
  - one main button, at the bottom (Add a rule, Start a draft, Sell a gift card);
  - per-item actions outlined;
  - no "(optional)";
  - help text instead of a placeholder;
  - the shared date formatters;
  - a plain line for empty lists.

  How versions, drafts, publishing and classification work is unchanged.

## Alternatives considered

- **Use the website's quote endpoint for the price check.** It keeps a quote record for 30 minutes, and its address step spends a Google Place Details call. The pricing engine call is the same, so the prices match without either.
- **Keep the catalog's top links.** They were a second row of tabs under a tab, which the UI guide rules out.

## Consequences

- A test checks the quick price check against the public API's quote for the same choices, the tax included. If either ever prices differently, the test fails.
- The catalog's old screen names (Look up, Review queue) appear on Price as a search box and "models waiting to be classified".
