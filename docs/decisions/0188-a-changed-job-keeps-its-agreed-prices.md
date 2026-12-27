---
id: 188
title: "A changed job keeps its agreed prices"
summary: "Changing a booked job prices only the lines that changed. What is on it keeps its price, an added add-on gets the current one or a typed one, and the log says what changed."
date: 2026-12-27
area: pricing
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-27
supersedes: []
superseded_by: []
tags: [pricing, reprice, add-ons, control-app]
related: [docs/decisions/0189-promotions-apply-by-the-day-a-price-is-set.md, app/appointments/repricing.py, app/appointments/booking.py, app/pricebook/pricing.py, app/pricebook/customer_pricing.py, app/control/add_on_boxes.py, app/control/reprice_views.py, app/control/job_changes.py, docs/reference/pricing.md, docs/reference/pricebook-changes.md, docs/reference/control-app.md, docs/guides/booking-a-job.md, docs/guides/running-a-job-day.md, docs/decisions/0065-condition-lengthens-service-time.md, docs/decisions/0103-service-levels-for-interior-work-and-level-3-by-quote.md, docs/decisions/0170-payments-recorded-by-amount-received.md, docs/decisions/0171-customer-pricing-rules.md, docs/decisions/0177-move-and-reprice.md]
---

# 0188: A changed job keeps its agreed prices

**Status:** superseded in part by [0189](0189-promotions-apply-by-the-day-a-price-is-set.md): an added service can also get the promotion running that day; the rest stands · **Date:** 2026-12-27 · **Area:** pricing

## Context

Reprice and Edit priced the whole job again from the pricebook in effect on its date. Adding a $75 add-on to a job booked under an older pricebook also raised the Full Detail the customer had agreed to. A job with a custom price asked for one new price for everything. Adding an add-on on the day of the job always asked a manager for an off-hours reason, because the job was inside its own lead time.

Each line on a job already keeps the pricebook version it was priced from. Only the pricing function took one version for the whole job.

## Decision

**What is on the job keeps its price; what is added gets the current one.** One function, `repricing.work_out`, goes line by line. Reprice, Edit, the rules check and the save all use it, so the price shown is the price saved.

- **A service or add-on already on the job** keeps its amount, hours and discount, whatever has changed since in the pricebook or the customer's pricing rules. An on-site adjustment stays.
- **An add-on or another main service picked now** gets the standard price a new booking for that day would get, less a customer pricing rule only when the rule names that service. An amount-off rule already taken off the job isn't taken off again.
- **A new condition** works out the condition line again, from the version on the service's line and with decision 0065's rounding, and the discount figured on that service. A set price follows too, as decision 0171 has it: its condition percentage is on the set price.
- **A new vehicle class or size** prices each line for it from the line's own version. A version that has no price for the class, such as one added since, gives way to the day's.
- **Taking off an add-on** takes off its own lines and its part of a discount.
- **The time on site** moves only by the hours of the lines that changed.
- **Updating jobs from a customer pricing rule** changes only the discount. So does moving a job into or out of a rule's dates.
- **Only New in the pricebook's booked-jobs review** moves a whole job to a newer version.

**A price box for each add-on added.** On Reprice and Edit it holds the standard price, to type over, $0 included. The number is the line's price before tax: no customer pricing rule comes off it, and later changes keep it. An add-on with no standard price, such as on Full-size Vans, needs a price and a time.

**A custom price stays as agreed.** An add-on added to a job at 3: Custom, or booked from a quote request, goes on top as its own line with its own price and time. Typing over **Price** still sets the whole job's price, and the agreed line makes up the difference. Changing a job to 3: Custom shows the prices and times at conditions 1 and 2 above the price, from the service line's version, and **On site** is the quote request's menu.

**A reason** isn't needed to add or take off an add-on at its standard price. Everything else still needs one, a typed add-on price included.

**The scheduling rules** for a job that keeps its date, time and address are only those its new length can break, closing time and the job buffer, and only when it gets longer. The alert, who may go ahead and what is logged stay the same.

**Text customer** on Reprice starts off while only the condition changed, and on otherwise, until someone taps it.

**Paid ahead.** When the new total is less than what was paid, Reprice says so before saving: "$31.00 paid over becomes a tip. Refund it if it isn't." Refunding stays the owner's choice.

**The log** has one entry for each save, with who and when: what changed, the price before tax and the time on site before and after, then the reason. "Condition 1 to 2 · $310.00 to $341.00 before tax · 7 hours to 7 hours 30 min."

**A migration** makes the reason in a job's change history text instead of 100 characters, because what changed and the reason don't fit in 100. It changes no rows, and the code before it still works with the column.

**What it amends:**

| Decision | What changes | What stands |
| --- | --- | --- |
| [0065](0065-condition-lengthens-service-time.md) | On a booked job, the condition is figured from the version on the service's own line | The percentage on price and hours, and the rounding |
| [0103](0103-service-levels-for-interior-work-and-level-3-by-quote.md) | A custom-priced job can carry add-on lines beside its one line, and doesn't need a new price for them | Condition 3 has no set price; no pricebook change re-prices a custom price |
| [0171](0171-customer-pricing-rules.md) | On a booked job, a rule comes off only what is added and is named by it; discounts already given stay | One discount for each service, the lowest total, and how each kind is figured |
| [0177](0177-move-and-reprice.md) | Changed services price only the lines that changed; an add-on at its standard price needs no reason; a job today needs no off-hours reason for its lead time; Text customer starts off for a condition alone | The screen, one way to save, and a total typed after tax |

## Alternatives considered

- **Price the whole job from the version it was booked under.** An add-on added months later would get an old price, and one the old version didn't have couldn't be added.
- **Keep the old lines and add the difference as an adjustment.** The lines would no longer say what each service cost.
- **Take a customer pricing rule off a typed add-on price.** The line would then come to something other than the number typed.
- **Keep the log's reason at 100 characters.** It would cut off the reason, or the price.

## Consequences

- A job's lines can come from more than one pricebook version. Edit names each one under the price.
- A line imported from Baserow has no version, so its condition is figured from the day's pricebook, on the price it was imported at.
- A rule edited since is read back from its change history to work out a discount again. When nothing on record gives the discount, it keeps the same share of the price it was taken from.
- **New** in the booked-jobs review prices the whole job, so an add-on with a typed price goes to its standard price. The list shows both totals first, and Keep is the default.
- A job already past closing that gets longer asks for a reason again.
