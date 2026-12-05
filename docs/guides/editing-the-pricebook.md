---
title: Editing and publishing the pricebook
summary: How to read the prices in the control app, change them in a draft, publish the draft with an effective date, and decide what happens to each booked job the change touches.
audience: [owner]
visibility: internal
status: current
updated: 2026-12-04
tags: [guides, pricebook, pricing, versioning, control-app]
related: [docs/decisions/0103-service-levels-for-interior-work-and-level-3-by-quote.md, docs/reference/pricebook-changes.md, docs/reference/pricing.md, docs/reference/control-app.md, docs/decisions/0033-pricebook-versions-and-line-snapshots.md, docs/decisions/0069-booking-staffing-and-publishing-in-the-control-app.md, data/price-matrix.csv]
---

# Editing and publishing the pricebook

Prices live in numbered pricebook versions. A published version never changes; a change is made in a draft and published with an effective date. Completed jobs never change, and booked jobs change only as you choose. The rules are in [pricebook-changes.md](../reference/pricebook-changes.md). Only a manager edits or publishes.

## Read the prices

Tap **Price**, then **Pricebook**, the button at the bottom. It opens on the version in effect today, laid out like [data/price-matrix.csv](../../data/price-matrix.csv): one table per service, in the file's order, with each vehicle class and size, its one-person service hours and its price. Monthly and Quarterly Maintenance are worked out from Full Detail by their rule and marked "Rule". Below the tables are the rules: the maintenance percentages of the Full Detail price and of its hours (Monthly 50% and 75%, Quarterly 80% and 100%), the services that take a condition level (Full Detail and Interior Only), the condition levels, with Level 3 booked by quote, and the crew numbers. The buttons at the top open other versions, and the back arrow returns to Price. A manager starts a draft with **Start a draft**, at the bottom of the version in effect.

## Change prices in a draft

1. Tap **Start a draft**. The draft is the next version number, a copy of the latest published prices. There is one draft at a time.
2. Change any price or hours. To stop offering a combination, tick its **✕** box. The maintenance percentages and condition percentages can be changed in the rules. Which services take a condition level, and which level is booked by quote, come from the data files: change them there and run `load_pricebook`, which makes a draft.
3. Add a note on what changed, and tap **Save draft**. A number that cannot be read stops the save and nothing is changed. Customers and booked jobs see nothing until you publish.

To throw a draft away, tap **Discard this draft**.

## Publish

1. In the draft, tap **Publish…**, pick the effective date (today or later) and tap **Show the booked jobs this changes**.
2. The list shows every booked job on or after that date whose price, hours, service or time on site the draft changes, with the reason, such as "Price changes from $250.00 to $300.00", and a warning when the new hours make it a full day.
3. Where the service time changes, through the hours or the two-person factor, the job shows its booked and new service time and time on site, such as "Service time 2.5 hours → 2.25 hours; time on site 3 hours → 2.75 hours (2 people)". A warning starting "With the new time:" names any scheduling rule the new time would break, such as a two-job day running past closing or a job ending too close to the next. Under **Time on site** choose:
   - **Take new time**, the default: the job's time on site and calendar event change; its price and lines stay as booked;
   - **Keep booked time**, which leaves the job as it is.
4. Where there is a price to decide, choose under **Price**:
   - **Keep booked price**, the default;
   - **Use new price**, which re-prices the job from the new version;
   - **Custom amount**, typed in the box, which becomes the job's total before tax through an on-site adjustment line.
   A job the new version can no longer price, such as one whose service was removed, can only be kept or given a custom amount; change its service from the job page afterwards if needed. A job whose time alone changes says "The price stays $125.00." and has no price choice.
5. For a long list, **Keep all prices and publish** and **Use new prices for all and publish** decide every price in one tap, and **Take new time for all and publish** takes the new time for every job. A Monthly or Quarterly series with several visits in the list can have its price decided once for every visit left.
6. Tap **Publish version N**.

The version is published with that date. Jobs booked for that date or later, online or in the control app, use the new prices. The website rebuilds with the new prices within a few minutes; for a later date, it rebuilds early that morning ([previewing-and-deploying-the-website.md](previewing-and-deploying-the-website.md#how-changes-reach-the-site)). Every choice is logged with the old and new amounts, the old and new time on site where it changed, and who made it, and listed on that version's page under "Booked jobs decided when this version was published". Texting customers about a changed price isn't built (the updated estimate text was left out of Phase 4), so tell them yourself, and tell them about a new arrival-to-finish time too.
