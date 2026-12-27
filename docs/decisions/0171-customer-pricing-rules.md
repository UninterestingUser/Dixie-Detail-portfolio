---
id: 171
title: "Customers can have their own pricing rules, and each service gets at most one discount"
summary: "A manager gives a customer a percentage off, an amount off or a set price on chosen services and vehicles. The engine applies it with promotions, one discount per service, picking the lowest total."
date: 2026-12-11
area: pricing
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-27
supersedes: []
superseded_by: []
related: [docs/decisions/0189-promotions-apply-by-the-day-a-price-is-set.md, app/pricebook/pricing.py, app/pricebook/customer_pricing.py, app/pricebook/models.py, app/appointments/booking.py, app/publicapi/bookings.py, app/control/price_rule_views.py, docs/reference/pricing.md, docs/reference/returning-customers.md, docs/reference/bookkeeping-gnucash.md, docs/architecture/data-model.md, docs/guides/finding-a-customer.md, docs/guides/booking-a-job.md, docs/decisions/0059-quoted-price-is-price-of-record.md, docs/decisions/0055-percentage-promotions-round-to-the-cent.md, docs/decisions/0034-quiet-customer-matching.md, docs/decisions/0170-payments-recorded-by-amount-received.md]
---

# 0171: Customers can have their own pricing rules, and each service gets at most one discount

**Status:** superseded in part by [0188](0188-a-changed-job-keeps-its-agreed-prices.md): on a booked job, a rule comes off only what is added, and discounts already given stay; and by [0189](0189-promotions-apply-by-the-day-a-price-is-set.md): a promotion's dates are checked against the day the price is set; the rest stands · **Date:** 2026-12-11 · **Area:** pricing

## Context

Some customers pay their own price: a grandfathered maintenance price from before a price change, or a friends-and-family discount. Until now the owner gave it by hand each time, with an on-site adjustment or a custom price, which was easy to forget and left no record of why. Promotions were the only discount the pricing engine knew, and how two promotions on one job combine had never been set: the engine applied them one after another.

## Decision

The owner decided the following on 2026-12-11.

- **Customer price rule:** a customer's own price, set on the customer page by a manager. It has a name shown on the job's line; a kind (percentage off, amount off, or set price) and its value; the services it covers (main services, maintenance plans or add-ons; a set price covers exactly one); all of the customer's vehicles, including ones added later, or chosen ones; optional start and end dates; a note; and who added it. Everyone else can see the rules. A rule used on a job is never deleted: **End rule** sets its end date to today. An unused rule can be deleted. A retired vehicle, or a vehicle that isn't the customer's, never gets a rule.
- **In the pricing engine** (step 4 of `pricebook.pricing`): the job's discounts are its promotions and the customer's rules in effect on the job's date for its vehicle.
  - A percentage is figured on the covered services' lines, rounded to the cent (decision 0055).
  - An amount off is taken from the covered services, never below zero.
  - A set price takes the place of the service's price before its condition level. The condition percentage is figured on the set price, rounded to the whole dollar as for any price.
- **One discount per service:** each service, with its condition line, gets at most one discount, from a rule or a promotion. When several could apply, the engine uses the combination with the lowest job total, never two discounts on the same service. This replaces stacking promotions one after another.
- **The line:** each discount is its own line. A rule's line is of kind `customer_price` (never positive), is linked to the rule and is described by its name. The regular price stays on the service's line, and the tax is on the lower price. In the GnuCash export the line maps to Income:Discounts & Refunds, as promotions do.
- **What it doesn't touch:** rules never change a job's time. A job priced by hand (condition level 3 or a quote request) never changes.
- **Where it applies:** booking and changing a job in the control app, each visit of a series on its own date, and re-pricing booked jobs for a new pricebook version. A manager can tick **Don't use customer pricing for this job** with a reason, logged on the job.
- **Changing a rule:** saving, changing or ending a rule lists the customer's booked jobs, not paid in full, whose price would change, all ticked. **Update selected** re-quotes them with the reason "Customer pricing: <name>". Payments on them are split again (decision 0170). Nothing is texted. A rule overlapping another of the customer's rules (same service, same vehicle, overlapping dates) is saved with a warning; the lower price is used.
- **Website bookings:**
  - The website never sees the rules.
  - A clean match is re-quoted with the rules, and that quote is the price of record, as is the confirmation text's price. A clean match means quiet matching (decision 0034) put the booking on a customer, with one of their current vehicles and nothing flagged.
  - The website's quote is kept on the job, and the job page shows both.
  - A flagged match keeps the website price. Once its differences are settled, Alerts offers **Apply customer pricing**.

## How it fits decisions 0059 and 0055

- **Decision 0059:** the pricing engine remains the only code that works out a price, and the quote remains the price of record. A customer's price is a new quote from the engine, never a number typed onto a job. A website booking keeps the quote the customer saw, as the website quote, beside the quote of record.
- **Alerts under decision 0059:** that decision alerts the owner to any price change not of the owner's making. A rule is the owner's own decision. Changes to jobs already booked happen only through **Update selected**, and the flagged-match case through **Apply customer pricing**.
- **Decision 0055:** it now applies to percentage rules too.

## Consequences

- Grandfathered and special prices are applied and recorded the same way every time, with the reason on the line.
- Two promotions on the same service no longer stack: only the better one applies. Promotions on different services still both apply.
- A customer can pay less than the website showed them, never more. The confirmation text has the lower price; the website's own pages never do.
- The engine tries every combination of discounts for a job, which is a handful in practice. Past 50,000 combinations it takes the best discount for each service on its own.
