---
title: Editing and publishing the pricebook
summary: How to read the prices in the control app, change them in a draft, publish the draft with an effective date, and decide what happens to each booked job the change touches.
audience: [owner]
visibility: internal
status: current
updated: 2026-12-23
tags: [guides, pricebook, pricing, versioning, control-app]
related: [docs/decisions/0184-one-service-at-a-time-and-a-vehicle-in-folds.md, docs/decisions/0103-service-levels-for-interior-work-and-level-3-by-quote.md, docs/reference/pricebook-changes.md, docs/reference/pricing.md, docs/reference/control-app.md, docs/decisions/0033-pricebook-versions-and-line-snapshots.md, docs/decisions/0069-booking-staffing-and-publishing-in-the-control-app.md, data/price-matrix.csv]
---

# Editing and publishing the pricebook

Prices live in numbered pricebook versions. A published version never changes; a change is made in a draft and published with an effective date. Completed jobs never change, and booked jobs change only as you choose. The rules are in [pricebook-changes.md](../reference/pricebook-changes.md). Only a manager edits or publishes.

## Read the prices

Tap **More**, then **Pricebook**. It opens on the version in effect. The chips pick what shows: each service, then **Add-ons**, then **Rules**. A service's table has a line for each vehicle class and size, with its one-person service hours, such as "6:30" for 6 hours 30 minutes, and its price in whole dollars. Cents show only when a price has them.

- **Monthly** and **Quarterly** are worked out from Full Detail, and the line under the table says so.
- **Add-ons** has a table for each add-on and the services it goes with.
- **Rules** has the maintenance percentages of the Full Detail price and hours (Monthly 50% and 75%, Quarterly 80% and 100%), the condition levels and the services that take them, with Level 3 by quote, and the crew numbers.

**Versions**, at the top, lists every version; tap one to open it. The back arrow returns to More.

## Change prices in a draft

1. Tap **Edit prices**. The draft is the next version number, a copy of the latest published prices. There is one draft at a time; while there is one, the button is **Edit draft**.
2. Change any price or hours. Type hours as "6:30" or "6.5"; both save the same. A box you leave alone keeps its exact stored hours: 4.875 hours shows as "4:53" and stays 4.875. To stop offering a combination, tick its **Remove** box. The maintenance and condition percentages are under **Rules**. Which services take a condition level, and which level is booked by quote, come from the data files: change them there and run `load_pricebook`, which makes a draft.
3. Add a note on what changed, and tap **Save draft**. It saves every table, whichever chip is showing. If a box can't be read, nothing is saved: the screen names each one, colors its chip and keeps what you typed. Customers and booked jobs see nothing until you publish.

To throw a draft away, tap **Discard draft**.

## Publish

1. In the draft, tap **Publish…**, pick the date (today or later) and tap **Show booked jobs**.
2. The list shows every booked job on or after that date whose price, hours, service or time on site the draft changes, with the reason, such as "Price changes from $250.00 to $300.00", and a warning when the new hours make it a full day.
3. Where there is a price to decide, choose under **Price**:
   - **Keep $250.00**, the booked price and the default;
   - **New $300.00**, which re-prices the job from the new version;
   - **Custom**, then the total before tax, which is reached through an on-site adjustment line.
   A job the new version can no longer price, such as one whose service was removed, can only be kept or given a custom amount; change its service from the job page afterwards if needed. A job whose time alone changes says "The price stays $125.00." and has no price choice.
4. Where the service time changes, through the hours or the two-person factor, the job shows its booked and new service time and time on site, such as "Service time 2 hours 30 min → 2 hours 15 min; time on site 3 hours → 2 hours 45 min (2 people)". A warning starting "With the new time:" names any scheduling rule the new time would break, such as a two-job day running past closing or a job ending too close to the next. Under **Time on site** choose:
   - **New 2 hours 45 min**, the default: the job's time on site and calendar event change; its price and lines stay as booked;
   - **Keep 3 hours**, which leaves the job as it is.
5. A Monthly or Quarterly series with several visits in the list can have its price decided once for every visit left.
6. Tap **Publish version N**. For a long list, open **Publish, all alike** instead: **Publish, keep prices** and **Publish, new prices** decide every price in one tap, and **Publish, new times** takes the new time for every job.

The version is published with that date. Jobs booked for that date or later, online or in the control app, use the new prices. The website rebuilds with the new prices within a few minutes; for a later date, it rebuilds early that morning ([previewing-and-deploying-the-website.md](previewing-and-deploying-the-website.md#how-changes-reach-the-site)). Every choice is logged with the old and new amounts, the old and new time on site where it changed, and who made it, and listed on that version's page under **Booked-job choices**. Texting customers about a changed price isn't built (the updated estimate text was left out of Phase 4), so tell them yourself, and tell them about a new arrival-to-finish time too.
