---
id: 177
title: "Move and Reprice, and a price typed after tax"
summary: "Moving a job and changing its price get a short screen each, saved the same way as Edit. A price can be typed after tax, and the total always comes to the number typed."
date: 2026-12-22
area: control-app
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-27
supersedes: []
superseded_by: []
related: [docs/decisions/0176-control-app-v2.md, docs/decisions/0069-booking-staffing-and-publishing-in-the-control-app.md, docs/decisions/0096-booking-off-hours-inline-and-calendar-views.md, docs/decisions/0170-payments-recorded-by-amount-received.md, docs/guides/booking-a-job.md, docs/reference/sales-tax.md, app/control/job_changes.py, app/control/move_views.py, app/control/reprice_views.py, app/billing/tax.py, app/billing/payments.py]
---

# 0177: Move and Reprice, and a price typed after tax

**Status:** superseded in part by [0186](0186-quoted-not-booked-and-a-customers-own-alerts.md): "Customer asked" is no longer a reason, and Text customer is in Move's bar; and by [0188](0188-a-changed-job-keeps-its-agreed-prices.md): changed services price only the lines that changed, and an add-on at its standard price needs no reason; the rest stands · **Date:** 2026-12-22 · **Area:** control-app

## Context

Moving a job meant a form of 14 fields that didn't show the open times. A new price was split between that form, for the services, and the final price form on the job. These are the owner's two most common changes. The owner also agrees on whole-dollar totals with customers, such as "$400, tax included", and had to work the price before tax out by hand.

State and local tax are each rounded to the cent, so the total sometimes jumps two cents when the price goes up by one. About 1 whole-dollar total in 11 has no price that comes to it exactly.

## Decision

- **Move** lists the days as Check availability does, for the job's own length, service and address, with the job itself left out of its day. Pick a time and tap **Move**. It starts with two weeks and loads more to the end of the control app's scheduling window. A manager's **Override** on a day asks for a time and, when it breaks a rule, the reason. Only a booked job moves, and a series visit moves alone.
- **Reprice** shows the service, condition and add-ons as chips, then the price, with what each was and becomes. The number in the price field is worked out until someone types over it. Tapping another service, condition or add-on works it out again.
  - Changed services re-price the job, and a typed price makes one on-site adjustment line, both as before and in one step with one reason. An adjustment already on the job stays when only the services change. A Custom condition's typed price is the whole job's.
  - The reason is Condition, Customer asked, Discount or a typed one. Condition picks itself when only the condition changed.
  - A completed job, or one not priced from the price book, offers only the price. A canceled job offers neither.
- **One way to save.** Edit, Move and Reprice save through the same code: the rules check, the drive, the price, the tax, the payments' splits, the change text, the calendar and the notifications. What a screen doesn't show stays as it was.
- **Text customer** is on by default on both. Reprice shows it only when the services change, the only reprice that texts.
- **After tax always comes to the number typed.** The price is the lowest one whose total reaches it. When that one lands a cent over, the cent comes off the price and the tax keeps it, on the local part. At 7% + 2.75%, $152.00 is $138.49 + $13.51, and $400.00 is exact: $364.47 + $35.53.
- **The job keeps the total typed,** in `typed_total`, because its tax is worked out each time and never stored. While the price and its tax come to exactly a cent less, the cent is added. At any other difference the job has changed since, and the total typed is ignored. Setting a price any other way clears it.
- **The off-hours line** is now "Outside the rules. Reason needed."

**What it amends:**

| Decision | What changes | What stands |
| --- | --- | --- |
| [0069](0069-booking-staffing-and-publishing-in-the-control-app.md) | The final price is typed on Reprice, not on the job; its old address still works | A re-price needs a reason; one adjustment line makes up the difference |
| [0096](0096-booking-off-hours-inline-and-calendar-views.md) | The alert's line for managers is shorter | The alert, who may go ahead and what is logged |

## Alternatives considered

- **Leave the total a cent over or under.** The customer agreed to a number, and the books would show another.
- **Take the cent off the total and call it a tip or a rounding line.** Every such job would carry a line no one can explain. The owner chose the clean books.
- **Store the job's tax.** It would have to be worked out again whenever the address, the day or a line changed, and could then be wrong. One number that is ignored once it no longer fits can't be.
- **Work the price out from one combined rate.** Rounding once doesn't match the two parts on the bill.

## Consequences

- On about 1 whole-dollar total in 11, the local tax on a job is a cent more than its rate on the price.
- At rates other than Tennessee's, such as 4% + 4%, a total can fall two cents short of the price under it. Reprice then charges a cent over, because the tax is only ever a cent off.
- `typed_total` is one nullable column. The code before it ignores it, so going back is safe; the total then shows a cent less.
- Move checks a time with the length the job was booked at, as its list does. Edit still checks with the length the price book gives the job on that day.
- A job inside the lead time, such as today's, needs a manager's reason when its services change, as on Edit. A typed price alone doesn't.
