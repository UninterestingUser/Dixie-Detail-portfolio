---
id: 180
title: "One screen for price and open times, and a new customer saved in one form"
summary: "Price & book shows a job's price and its open days together. A new customer, address and vehicle save together or not at all, and Google's address suggestions work before a customer is saved."
date: 2026-12-22
area: control-app
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-22
supersedes: []
superseded_by: []
related: [docs/decisions/0176-control-app-v2.md, docs/decisions/0177-move-and-reprice.md, docs/decisions/0153-check-availability.md, docs/decisions/0155-the-price-tab.md, docs/decisions/0157-shared-form-controls.md, docs/decisions/0168-current-and-previous-records-and-the-catalog-on-the-vehicle-screen.md, docs/decisions/0171-customer-pricing-rules.md, docs/reference/control-app.md, docs/reference/scheduling-and-calendars.md, docs/guides/booking-a-job.md, app/control/availability_views.py, app/control/open_days.py, app/control/new_customer.py, app/control/location_views.py, app/control/static/control/places.js]
---

# 0180: One screen for price and open times, and a new customer saved in one form

**Status:** accepted, amended by [0198](0198-one-vehicle-and-address-control-and-a-whole-new-customer.md) · **Date:** 2026-12-22 · **Area:** control-app

## Context

A call asks two things: "how much?" and "when can you come?" They were on two screens, the quick price check and Check availability, with the same choices made twice. A new customer then took three forms, one each for the customer, the address and the vehicle. Leaving halfway left a record with no address. Google's address suggestions needed a saved customer, so the first address of a call was typed in full.

## Decision

- **Price & book,** at `/availability/`, shows the price, the time on site for one and two people, the tax once there is an address, and the open days. The price still comes from `price_job` and the days from `availability.open_times`. `/price/` goes there with its choices.
- **The days load in batches** as you scroll, with the list Move uses, to the end of the control app's scheduling window. A changed choice starts it again. The address is looked up once and kept in the session, so a batch never looks it up again.
- **Custom price:** a class or a condition with no set price says so and goes to the booking, where the price and time are typed. It has no open times, because its length isn't known.
- **From a customer,** **Book job** opens Price & book with their newest current vehicle and address. A time then goes straight to the booking. The price counts their own pricing rules, as the booking does. **Blank booking** opens the booking form directly.
- **The customer step** has the city of each customer's newest current address after the name.
- **New customer** is one form for the customer, address and vehicle, in one transaction, with the checks of the three forms it is built from. A mobile number already on a record, a second contact's included, shows that customer to pick, before any address lookup.
- **Address suggestions before a customer exists** use the same browser key, server lookup, daily cap and session store as a saved customer's. The picked place stays verified through the save while its street, city, state and ZIP are unchanged. Otherwise it is checked as a typed address.
- **The booking and Edit** start with who, vehicle and service, each a fold with its choices. A fold with a problem opens. The total is beside the button.
- **Service, condition, add-ons and crew** are chips on both screens.

**What it amends:**

| Decision | What changes | What stands |
| --- | --- | --- |
| [0153](0153-check-availability.md) | The screen is Price & book, with the price; days load in batches; a picked address spends one Place Details lookup | One row a day, the reasons, Override, and no rule changes |
| [0155](0155-the-price-tab.md) | The quick price check is part of Price & book | It matches the website's quote; a typed address is found with the free Census geocoder; nothing is saved |
| [0157](0157-shared-form-controls.md) | Chips for the condition and crew; the customer step is titled Customer | The defaults, the vehicle lists and the phone format |
| [0168](0168-current-and-previous-records-and-the-catalog-on-the-vehicle-screen.md) | Suggestions also on Price & book and New customer | The key, the cap, and what makes an address verified |

## Alternatives considered

- **Save the customer first, then ask for the address and vehicle.** Leaving halfway keeps a half-filled record, the problem this ends.
- **Load every day at once.** The list can be more than 90 days, each needing the check. Most calls end in the first two weeks.
- **Show open times for a Custom price with a guessed length.** A wrong length books a day the job doesn't fit.

## Consequences

- A test compares the price, the times and the batched days with the engine's own answers across classes, conditions, add-ons and crews, and another compares the price with the website's quote.
- A picked suggestion on Price & book counts against the control app's share of the Place Details cap even when no job is booked.
- A customer opened from Price & book has no **Notes** box on the new form; add notes on their page.
