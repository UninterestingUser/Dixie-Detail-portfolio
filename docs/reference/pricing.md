---
title: Pricing rules
summary: How every price is built from the price matrix, which add-ons go with which service, what size variants mean, how condition and crew size change price and time, and why the quote is the price of record.
audience: [owner, staff, developer]
visibility: internal
status: current
updated: 2026-12-30
tags: [pricing, pricebook, crew, quote]
related: [docs/decisions/0189-promotions-apply-by-the-day-a-price-is-set.md, docs/decisions/0171-customer-pricing-rules.md, docs/decisions/0161-monthly-maintenance-hours-and-two-person-crew-factor.md, docs/decisions/0106-add-ons-go-with-listed-services.md, docs/decisions/0103-service-levels-for-interior-work-and-level-3-by-quote.md, docs/decisions/0083-applying-the-size-based-classes.md, docs/decisions/0082-size-based-vehicle-classes.md, docs/decisions/0072-motorcycles-class.md, docs/decisions/0065-condition-lengthens-service-time.md, docs/decisions/0058-service-times-exclude-setup-and-breakdown.md, docs/decisions/0059-quoted-price-is-price-of-record.md, docs/decisions/0056-scheduling-rules-are-settings.md, docs/decisions/0055-percentage-promotions-round-to-the-cent.md, data/booking-rules.yaml, data/price-matrix.csv, data/pricing-rules.yaml, data/services.yaml, data/vehicle-classes.yaml, docs/reference/pricebook-changes.md, docs/reference/sales-tax.md]
---

# Pricing rules

These rules are settled business policy. Since Phase 1 Step 3 the pricebook is in the database, loaded by the `load_pricebook` command (once loaded, it changes no published price and loads a matrix that differs from the published version as a draft for the owner to publish, after the price book check below), and one module, the pricing engine (`app/pricebook/pricing.py`), applies these rules, for the control app and the website's booking flow alike. The numbers live in [data/price-matrix.csv](../../data/price-matrix.csv) and [data/pricing-rules.yaml](../../data/pricing-rules.yaml); this page explains them.

## The price matrix is the only price source

The owner's price matrix holds 91 prices across 11 services, each with its one-person service time, for the size-based vehicle classes: Small, Medium, Large, Full-size, Light Pickups, Full-size Trucks and Motorcycles ([decision 0083](../decisions/0083-applying-the-size-based-classes.md)). Full-size Vans has no prices: it is booked by quote, priced by hand. It supersedes every price on the old website; for example, Headlight Restoration is $95, not the $80 the old site showed. No price is ever hard-coded, and the final price is always calculated on the server.

A price is looked up by three things together: service, vehicle class and size variant. A combination missing from the matrix does not exist, and the pricing engine refuses to price it. A service that ignores the size variant, such as Exterior Only, has one price per vehicle class, used whatever the size variant.

## How a price is built

1. **Base price,** looked up by service, vehicle class and size variant.
2. **Condition adjustment,** for Full Detail and Interior Only only: nothing at Level 1 and 10% of the base price at Level 2, rounded to the whole dollar. The same percentage lengthens the main service's service time. Level 3 has no price: the job is quoted by hand ([decision 0103](../decisions/0103-service-levels-for-interior-work-and-level-3-by-quote.md)).
3. **Add-ons,** each only with a service it goes with (below), then **discounts:** promotions and the customer's own pricing rules, at most one on each service (below). A percentage is rounded to the nearest cent, an exact half cent up ([decision 0055](../decisions/0055-percentage-promotions-round-to-the-cent.md)).
4. **Sales tax** at the rate for the service address, added on top. See [sales-tax.md](sales-tax.md).
5. **On-site adjustment,** entered by the owner at the job, always with a reason. The customer's receipt shows it as "Adjustment", without the reason ([decision 0190](../decisions/0190-receipts-sent-by-hand-from-one-page.md)).

Worked example: a 2019 Toyota RAV4 (Medium, two rows) booked for a Full Detail at the second condition level, with Seat Extraction. Base $250 and 4 hours, condition +10% = $25 and 0.4 hours, Seat Extraction $80 and 1.5 hours. Total $355 before tax. The service time is 4 + 0.4 + 1.5 = 5.9 one-person hours, rounded to 6 hours, and the time on site, with 30 minutes of setup and 30 of breakdown, is 7 hours, under the 8 hours that flag a full day.

## Which add-ons go with which service

An add-on is never booked on its own. Each add-on goes only with the services listed for it ([decision 0106](../decisions/0106-add-ons-go-with-listed-services.md)):

| Add-on | Goes with |
| --- | --- |
| Carpet Extraction | Full Detail, Interior Only |
| Seat Extraction | Full Detail, Interior Only |
| Headlight Restoration | Full Detail, Exterior Only, 1-Step Paint Correction, 2-Step Paint Correction |

The lists are `goes_with` in [data/services.yaml](../../data/services.yaml), stored with each pricebook version, so a change comes as a new version ([pricebook-changes.md](pricebook-changes.md)). Headlight Restoration became an add-on on 2026-11-18. Its price and time didn't change, and like every add-on it adds its own service hours and no extra setup or breakdown. No add-on goes with Motorcycle Detail or the maintenance plans.

The website offers only the add-ons that fit the service picked, and the public API refuses any other. In the control app a manager can add another add-on with a reason, logged with the job like a booking outside the scheduling rules ([booking-a-job.md](../guides/booking-a-job.md)).

## What the size variant means for each vehicle class

The matrix's size column holds 1, 2 or 3. What it measures depends on the vehicle class.

| Vehicle class | What sets the size variant | Customer asked? |
| --- | --- | --- |
| Small | Seat rows: 1 for an EPA Two Seater, otherwise 2 | Only for an optional third row |
| Medium, Large | Seat rows from the third-row data: 3 when it says always, otherwise 2 | Only for an optional third row |
| Full-size | Always 3 | Never |
| Light Pickups, Full-size Trucks | Cab style: regular cab = 1, extended or crew cab = 2 | As a cab question, unless the model has only one cab style |
| Full-size Vans | Nothing: quoted by hand, no prices | Never; the customer sends a quote request, with photos if they like ([decision 0099](../decisions/0099-quote-requests-with-photos.md)) |
| Motorcycles | Nothing: one price, no size variant | Never |

Doors no longer set a price ([decision 0082](../decisions/0082-size-based-vehicle-classes.md)). Exterior Only, both paint corrections and Headlight Restoration ignore the size variant. How the system sets the size variant from the vehicle is in [vehicle-classification.md](vehicle-classification.md).

## How promotions apply to a job

A promotion is a named sale, such as "Christmas Sale 20%", priced into every booking made while it runs ([decision 0189](../decisions/0189-promotions-apply-by-the-day-a-price-is-set.md)). Managers add them on **More → Promotions**; the steps are in [running-a-promotion.md](../guides/running-a-promotion.md).

- **Which apply:** those active on the day the price is set, in Eastern time: the day the job is booked, or the day a service is added to it. The job's own date doesn't count. The first and last day both count, up to midnight.
- **Only a whole one applies by itself:** percent or dollars off, with both dates, at least one service and no promo code. Promotions imported with past jobs have no dates or services, so they never do.
- **What it comes off:** the lines for the services it covers, a main service with its condition line. It comes after the condition and the add-ons and before sales tax, so the tax is on the lower price.
- **A percentage** is rounded to the nearest cent, an exact half cent up ([decision 0055](../decisions/0055-percentage-promotions-round-to-the-cent.md)).
- **A dollar amount** comes off once for each job, never more than the services it covers come to.
- **A maintenance plan** gets one only when the plan is picked on the promotion, and only the first visit of a series does.
- **A price the owner typed** gets no discount.
- **A quote** keeps its promotion until it expires. An offline request gets those that were active when the customer sent it.
- **Booked jobs keep their price** when a promotion is added, edited or ended.
- **Applies to** is new bookings, gift cards or both ([decision 0199](../decisions/0199-gift-cards-for-a-service.md)). One for gift cards only never comes off a booking, on the website or in the control app. One that includes gift cards comes off a Full service gift card sold while it runs, by the same rules; never off a cash value card.

Example: a two-row Medium Full Detail at condition level 2 is $250 + $25 = $275. With 20% off Full Detail, $55.00 comes off, and the 9.75% sales tax is on $220.00: $21.45.

A free voucher's dollar value also never takes off more than the lines come to.

## Customer pricing rules

A customer can have their own price for some services, such as a grandfathered price or a friends-and-family discount ([decision 0171](../decisions/0171-customer-pricing-rules.md)). Managers set these rules on the customer page. Each rule has:

- a **name,** shown on the job's line, such as "Grandfathered price";
- a **kind** and its value: a **percentage off,** an **amount off** in dollars, or a **set price**;
- the **services** it covers: main services, maintenance plans or add-ons. A set price covers exactly one service;
- the **vehicles** it covers: all of the customer's vehicles, including ones added later, or chosen ones of theirs. A retired vehicle, or one that isn't the customer's, never gets a rule;
- optional **start and end dates,** checked against the job's date.

How each kind works on a service it covers:

- **Percentage off:** that percentage of the service's line and its condition line, rounded to the cent ([decision 0055](../decisions/0055-percentage-promotions-round-to-the-cent.md)).
- **Amount off:** that many dollars off the services it covers, never below zero.
- **Set price:** the set price takes the place of the service's price before its condition level. The condition percentage is then figured on the set price and rounded to the whole dollar, as for any price. A Full Detail set at $200 at condition level 2 is $200 + $20 = $220. A set price above the regular price isn't used.

The rule's discount is its own line on the job, of kind "Customer pricing," described by the rule's name and linked to the rule. The regular price stays on the service's line above it, and the sales tax is on the lower total. Rules never change the time a job takes.

Rules apply on their own wherever a job is priced from the pricebook: booking a job in the control app, a service or add-on added to a booked job when the rule names it, each visit of a series on its own date, re-pricing booked jobs when a new pricebook version is published, and a website booking from a returning customer ([returning-customers.md](returning-customers.md)). A manager can turn them off for one job, with a reason logged on the job. A job priced by hand, such as condition level 3 or a quote request, never changes.

A discount already on a booked job stays as it was given, whatever has changed since in the rule ([decision 0188](../decisions/0188-a-changed-job-keeps-its-agreed-prices.md)). **Update jobs** after a change to a rule works out only the discounts of the jobs picked.

## Combining discounts on a job

Each service on a job, together with its condition line, gets at most one discount: one promotion or one customer pricing rule. When several could apply, the pricing engine picks the combination with the lowest job total, never two discounts on the same service. Two rules or promotions on different services both apply. Before decision 0171, promotions on one job were applied one after another on what was left; that stacking is gone.

## Changing a booked job's services

What is on a booked job keeps its price, and what is added gets the current one ([decision 0188](../decisions/0188-a-changed-job-keeps-its-agreed-prices.md)). Reprice, Edit and the save work it out line by line with one function, so the price shown is the price saved.

| What changes | What is priced | From which pricebook version |
| --- | --- | --- |
| An add-on is added | Its own line, less a customer pricing rule that names it or a promotion running today that covers it | The one in effect on the job's day |
| An add-on is taken off | Its own lines go, with its part of a discount | None |
| Another main service | That service and its condition line | The one in effect on the job's day |
| The condition | The condition line, and the discount figured on that service | The one on the service's own line |
| The vehicle class or size | Every service and add-on, for the new class | The one on each line; the day's when that one has no price for the class |
| The date | Nothing, unless a customer pricing rule starts or ends between the two days: then the discounts | None |

- **Example:** a two-row Medium Full Detail was booked at $250 at condition level 1. A new pricebook since has it at $280, level 2 at 20% and Seat Extraction $30 dearer. Changing the job to level 2 adds 10%, $25. Adding Seat Extraction adds the new, dearer price. The $250 stays.
- **A promotion on the job** stays as it was given. Reprice can add one that is running, or take one off, by hand; the other lines keep their prices.
- **A typed add-on price** is the line's price before tax, $0 included. No promotion or customer pricing rule comes off it, and later changes to the job keep it. An add-on with no standard price, such as on Full-size Vans, needs a price and a time.
- **A custom price** (condition level 3, a quote request, or typed on the booking) stays as agreed, with its time. An added add-on goes on top as its own line with its own price and time. An add-on the custom price already covers has no line, so taking it off changes neither.
- **An on-site adjustment** stays when the services change.
- **The time on site** moves only by the hours of the lines that changed, with the crew rules in effect on the job's day.
- **A whole job moves to a newer pricebook version** only with **New** in the pricebook's review of booked jobs ([pricebook-changes.md](pricebook-changes.md)).

## Condition adjustment

Condition levels, called service levels on the website, apply only to the services that cover the interior: **Full Detail and Interior Only** ([decision 0103](../decisions/0103-service-levels-for-interior-work-and-level-3-by-quote.md)). Exterior Only, both paint corrections and Motorcycle Detail have no condition level at all, and the condition adjustment never applies to add-ons, Headlight Restoration among them, or to maintenance plans either.

The customer picks one of three levels with plain descriptions, after picking the service:

- **Level 1** is preselected and adds nothing.
- **Level 2** adds 10% of the base price, rounded to the whole dollar. On a $280 Full Detail that is $28.
- **Level 3** has no price and no time. It is booked by quote, the same way as a vehicle in a class booked by quote: the website sends a quote request carrying the service, the level and any add-ons, and the owner replies with a price. In the control app, booking a Level 3 job asks for the price before tax and the time on site by hand, kept as a quote record ([decision 0059](../decisions/0059-quoted-price-is-price-of-record.md)), with the Level 2 price shown beside it for reference.

Which services take a level, and which level is booked by quote, are stored with each pricebook version, so a change reaches customers only when a new version is published, with the usual review of booked jobs ([pricebook-changes.md](pricebook-changes.md)). They come from `condition_applies` in [data/services.yaml](../../data/services.yaml) and `booked_by_quote` in [data/pricing-rules.yaml](../../data/pricing-rules.yaml); the price book check refuses the files if `applies_to` in pricing-rules.yaml lists other services.

## Condition lengthens the service time

A dirtier vehicle takes longer as well as costing more ([decision 0065](../decisions/0065-condition-lengthens-service-time.md), changed by [decision 0103](../decisions/0103-service-levels-for-interior-work-and-level-3-by-quote.md)). The condition level's percentage is added to the main service's one-person service time as well as its price, for Full Detail and Interior Only only. A Level 3 job's time on site is the one the owner sets by hand.

- **The condition line carries the extra time:** the base service hours times the percentage, unrounded. A 5-hour Full Detail at Level 2 adds 0.5 hours.
- **Nothing else is lengthened.** Add-ons, maintenance plans, and setup and breakdown never change with condition.
- **Rounded once.** The add-on hours are added, the two-person factor is applied, and the service time is rounded to the nearest 15 minutes once, at the end. Time on site follows from that service time.
- Examples: a one-row Small Full Detail at Level 2 is 3 + 0.3 = 3.3 hours, rounded to 3.25 hours of service and 4.25 hours on site. A two-person two-row Medium Full Detail at Level 2 is (4 + 0.4) × 0.75 = 3.3 hours, rounded to 3.25 hours of service and 3.75 hours on site. The three levels follow the Armstrong booking template to start, described in the owner's own words.

## Motorcycles have one service at one price

Motorcycles are a vehicle class with one price and no size variant ([decision 0072](../decisions/0072-motorcycles-class.md)). Their only service is **Motorcycle Detail**, offered only for Motorcycles: a flat $100, with no condition level and no add-ons, whatever condition the motorcycle is in. It is one person and 2 hours of service time, which is 3 hours on site with the 30-minute setup and breakdown ([decision 0083](../decisions/0083-applying-the-size-based-classes.md)). Like Monthly Maintenance, up to two can be booked on one day. Sales tax applies as usual.

## Maintenance plans are priced from Full Detail

Quarterly Maintenance is 80% and Monthly Maintenance 50% of the Full Detail price for the same vehicle class and size variant. Quarterly takes 100% of the Full Detail one-person service hours, and Monthly 75%, because a monthly visit is lighter work ([decision 0161](../decisions/0161-monthly-maintenance-hours-and-two-person-crew-factor.md); until then both took the Full Detail hours). These are stored as rules, a price percentage and an hours percentage, not as separate prices, so changing a Full Detail price or its hours moves both plans. Maintenance plans are booked only by the owner, never on the website.

- **The hours are exact.** 75% of a 6.5-hour Full-size three-row Full Detail is 4.875 hours, stored as it is and never rounded on its own. Service time is rounded once, for the crew, like every job's. Matrix hours hold three decimal places.
- **Examples:** a two-row Medium Monthly Maintenance ($125) is 3 one-person service hours: 3 hours of service and 4 on site for one person, 2.25 and 2.75 for two. A Full-size Monthly ($165) is 4.875 hours: 5 hours of service and 6 on site for one person, 3.75 and 4.25 for two. A two-row Medium Quarterly ($200) is 4 hours of service and 5 on site for one person.

## The price book check

`load_pricebook` runs the price book check on [data/price-matrix.csv](../../data/price-matrix.csv) before it loads anything, `apply_size_classes` runs it on the draft it publishes, and the tests run it on the file ([decision 0083](../decisions/0083-applying-the-size-based-classes.md)). It refuses a price book, and nothing changes, when:

- **a maintenance plan does not follow Full Detail:** Monthly Maintenance is not 50% and Quarterly Maintenance not 80% of the Full Detail price for the same class and size, a plan's hours are not its percentage of the Full Detail hours (Monthly 75%, Quarterly 100%, exact), or Full Detail has a price with no maintenance plan price beside it; or
- **a class and row count the rules can give has no base price:** Full Detail, or for Motorcycles, Motorcycle Detail. Every size variant a class lists in [data/vehicle-classes.yaml](../../data/vehicle-classes.yaml) counts, and `apply_size_classes` adds every class and size the classified catalog gives, such as a one-row vehicle in Small, with the model years that give it. A class booked by quote, Full-size Vans, needs no price; or
- **the condition rules disagree:** the services with `condition_applies` in [data/services.yaml](../../data/services.yaml) are not the `applies_to` list in [data/pricing-rules.yaml](../../data/pricing-rules.yaml), or a level booked by quote also adds a percentage.

`load_pricebook` also compares the rules with the latest published version: which services take a level, each level's percentage and which level is booked by quote, which add-ons go with which service, the two-person factor, the rounding, the full-day threshold and the maintenance plans' price and hours percentages. A difference, like a changed price, loads the data files as a new draft for the owner to publish ([pricebook-changes.md](pricebook-changes.md)).

## Service time and time on site

The price matrix holds **service time** only: the hours spent working on the vehicle, measured for one person working alone. Setup and breakdown are not part of it ([decision 0058](../decisions/0058-service-times-exclude-setup-and-breakdown.md)). Until 2026-10-17 the matrix hours included them; every main service then dropped by 1 hour, and Headlight Restoration became 1.5 hours.

- **Time on site** is setup + service time + breakdown. Setup and breakdown are 30 minutes each for one person, divided by the number of people: 15 + 15 minutes for two. They are scheduling settings in [data/booking-rules.yaml](../../data/booking-rules.yaml), explained in [scheduling-and-calendars.md](scheduling-and-calendars.md).
- **The pricing engine returns service time.** Time on site is worked out from service time and the setup and breakdown settings. Neither changes a price.
- **The estimate card shows time on site,** because that is how long the customer's driveway is in use.

## Crew size and service time

- Matrix hours are one-person service hours.
- Two people take 75% of the one-person service time, the owner's measured figure ([decision 0161](../decisions/0161-monthly-maintenance-hours-and-two-person-crew-factor.md); it was 60% until then). Crews are one or two people only. The factor is stored with each pricebook version, so a change to it comes as a new version with the owner's review of the booked jobs it changes ([pricebook-changes.md](pricebook-changes.md)).
- Service time for the crew is rounded to the nearest 15 minutes, and so is time on site. A two-row Medium Full Detail at the first condition level is 4 hours; with two people it is 3 hours of service and 3.5 hours on site.
- Monthly Maintenance defaults to a two-person crew, which puts it at 2.25 to 4.25 hours on site. Every other service defaults to one person.
- A crew change on a booked job recalculates its service time and time on site with the rules in effect on the job's date. The price doesn't change.
- A job of 8 or more hours of one-person **time on site** (7 or more one-person service hours, condition time included) is flagged in the control app for a second person, and the customer's estimate card shows "full day" instead of hours. Level 2 can therefore make a job a full day; a Level 3 job is a full day when the owner's hand time on site is. Long jobs are allowed; nothing blocks them.

## The quoted price is the price of record

The website and the control app show the same price from one source, and the owner is told about any change between booking and the appointment ([decision 0059](../decisions/0059-quoted-price-is-price-of-record.md)).

- **One source.** Only the server's pricing engine computes prices. The website's estimate card and the control app display its results and do no arithmetic of their own.
- **A price set by hand is a quote record too.** A quote request, or a job at a condition level booked by quote, gets its price and time on site from the owner, stored as a quote record marked priced by hand, with one line for the whole job and a line of its own for each add-on added since. A pricebook change never re-prices it ([decision 0103](../decisions/0103-service-levels-for-interior-work-and-level-3-by-quote.md)).
- **The price shown is the price booked.** The server issues a quote record holding the inputs, lines, totals, pricebook version, tax rate, service time and time on site. A quote never changes once issued. A booking refers to the quote, never to a price sent from the browser, and the quote's lines become the appointment's line snapshot exactly ([decision 0033](../decisions/0033-pricebook-versions-and-line-snapshots.md)). A quote books one appointment. Changing a booked job's services issues a new quote that keeps the agreed prices of what was on it ([decision 0188](../decisions/0188-a-changed-job-keeps-its-agreed-prices.md)). The quote record exists since Phase 1 Step 3, and the website has used it since Phase 3.
- **The owner is notified of any change.** If a booked job's price changes for any reason other than a choice the owner made, such as a sales tax rate change, the owner gets a push alert and the control app shows the booked total beside the new one. The owner's own edits are logged, with a reason for all but an add-on at its standard price.
- **Sales tax** is charged at the rate on the day of service. If the rate changes after booking, the new rate applies and the owner is notified; the price before tax never changes. See [sales-tax.md](sales-tax.md).
- **Nothing extra.** There is no customer re-confirmation step, no quote-number text, no nightly price check and no end-to-end booking test; the normal test suite covers pricing.

## Room for another price basis

Every vehicle class is priced from the fixed price list today. Each vehicle class records its price basis, and the pricing engine looks up a class's base price through that basis, so a class could later be priced another way, such as per foot of length for RVs, by adding one new basis without changing the rest of the engine. Only the fixed price list is built.

## Custom lines

Misc Services is an owner-only line for a one-off job at a price the owner sets. PPF Removal and Trim Restoration exist only as past services until the owner prices them.
