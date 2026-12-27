---
title: When prices or services change
summary: How pricebook edits are published as versions with an effective date, why completed jobs never change, and how the owner decides case by case for booked jobs.
audience: [owner, developer]
visibility: internal
status: current
updated: 2026-12-27
tags: [pricing, pricebook, versioning]
related: [docs/decisions/0184-one-service-at-a-time-and-a-vehicle-in-folds.md, docs/guides/editing-the-pricebook.md, docs/decisions/0161-monthly-maintenance-hours-and-two-person-crew-factor.md, docs/decisions/0106-add-ons-go-with-listed-services.md, docs/decisions/0103-service-levels-for-interior-work-and-level-3-by-quote.md, docs/decisions/0069-booking-staffing-and-publishing-in-the-control-app.md, docs/decisions/0059-quoted-price-is-price-of-record.md, docs/reference/pricing.md, docs/decisions/0033-pricebook-versions-and-line-snapshots.md, docs/architecture/data-model.md]
---

# When prices or services change

Completed jobs never change, and booked jobs change only when the owner says so. This is settled policy, built in Phase 1.

## What is built and what comes later

The pricebook screens in the control app do steps 1 to 5 and 7 below: the prices laid out like the price matrix, a draft copied from the latest published version, publishing with an effective date today or later, and the list of booked jobs the draft would change, each with its booked and new totals, its booked and new time on site where that changes, a note when the new hours make it a full day, a warning when the new time breaks a scheduling rule, and a note when the job can no longer be priced, with a choice for each and every choice logged. The text in step 6 isn't built. How to use the screens is in [../guides/editing-the-pricebook.md](../guides/editing-the-pricebook.md).

## Every appointment keeps its own copy of its prices

When a job is booked, each line is copied onto the appointment: the service, price, hours, condition level and any promotion. This line snapshot means a later pricebook edit cannot reach back into a booked or completed job. The lines come from the server's quote, so the price the customer saw is the price booked, and the control app never re-prices a booked job on its own ([decision 0059](../decisions/0059-quoted-price-is-price-of-record.md)). The choices below are the owner's, so they raise no price-change alert; they are logged instead.

Changing a booked job later keeps these copies too ([decision 0188](../decisions/0188-a-changed-job-keeps-its-agreed-prices.md)). Each line keeps the version it was priced from, and only what is added gets the version in effect on the job's day, so one job can hold lines from more than one version. **New** in the review of booked jobs below is the only thing that moves a whole job to a newer version. It prices every service and add-on again, an add-on with a typed price included.

## Publishing a pricebook change

1. The owner edits the pricebook as a draft and publishes it with an effective date, today or later. Each publish is kept as a numbered pricebook version. A version holds the prices and the rules: the maintenance percentages of the Full Detail price and hours, the condition levels, which services take a condition level and which level is booked by quote, which add-ons go with which service ([decision 0106](../decisions/0106-add-ons-go-with-listed-services.md)), and the crew numbers, among them the two-person factor ([decision 0161](../decisions/0161-monthly-maintenance-hours-and-two-person-crew-factor.md)). `load_pricebook` makes a draft when the data files differ from the latest published version in any of them.
2. Completed and paid jobs are left alone; they show what was done and charged.
3. On publish, the control app lists every booked, not-yet-completed job on or after the effective date whose price, hours, service or service time the change touches, and asks how to handle each one.
4. For each job the owner keeps the booked price (**Keep**, the default), takes the new one (**New**), which re-prices the job from the new version through a new quote, or gives a **Custom** amount, which becomes the job's total before tax through an on-site adjustment line. One button keeps or changes every price in a long list. A recurring Monthly or Quarterly series can be decided once for every visit left in it. A job whose time alone changes has no price to decide: it keeps its price and its lines.
   - Where the job's service time changes, through its service hours or the two-person factor, the owner also picks the **New** time (the default) or **Keep**, with one button to take every new time ([decision 0161](../decisions/0161-monthly-maintenance-hours-and-two-person-crew-factor.md)). The list shows the booked and new service time and time on site. Taking the new time changes the job's service time, and so its end and its Jobs calendar event; setup and breakdown stay as booked, and the lines stay as booked.
5. A removed service needs an explicit keep-as-is or a custom amount; its replacement service is then set from the job page. So does a job the new version can't price for another reason, such as a booked Level 3 job once Level 3 is booked by quote. A condition level the job's service no longer takes, such as Exterior Only after [decision 0103](../decisions/0103-service-levels-for-interior-work-and-level-3-by-quote.md), is dropped from the new price, so the job is listed with its lower total; keeping the booked price keeps its condition line. A job with an add-on the new version says doesn't go with its service is listed as breaking the add-on rules, priced with its add-ons as booked so any choice works, unless a manager booked it that way with a reason. A job booked alone as Headlight Restoration, an add-on since 2026-11-18, can no longer be priced. A job priced by hand, from a quote request or at a level booked by quote, is never listed: no pricebook change re-prices it. A service-hours change that would push a job into a full day is flagged before the owner confirms, and so is a new time that would break a scheduling rule the booked time didn't, such as a two-job day running past closing or a job ending too close to the next one. The check assumes every listed job takes its new time.
6. Where a price changes, a checkbox texts that customer the updated estimate, but only if they agreed to appointment texts.
7. Every choice is logged with the old and new amounts, the old and new time on site where it changed, and who made it, and listed on the version's page. The website shows the new prices, and online bookings and jobs booked in the control app use them, from the effective date.

## Publishing the add-on rules of 2026-11-18

The add-on rules of [decision 0106](../decisions/0106-add-ons-go-with-listed-services.md) come as a new pricebook version. After the deploy:

1. The migration gives every existing version the rule it was published with: any add-on with any main service or maintenance plan.
2. Run `cd /srv/dixie-detail && sudo docker compose exec app python manage.py load_pricebook`. It makes Headlight Restoration an add-on ("Changed: Headlight Restoration is now add-on.") and loads the new rules as a draft, listing each difference.
3. Open the draft on the pricebook screen, check the booked-job review, decide each listed job, and publish it effective today.

Until the draft is published, Headlight Restoration is an add-on under a version with no rules for it, so it isn't offered. Do steps 2 and 3 the same day as the deploy.

## Publishing the Monthly hours and the crew factor of 2026-12-04

[Decision 0161](../decisions/0161-monthly-maintenance-hours-and-two-person-crew-factor.md) comes as a new pricebook version: Monthly Maintenance at 75% of the Full Detail hours and two people at 75% of the one-person time. No price changes. After the deploy:

1. The migration gives every existing version the hours it was published with: 100% of the Full Detail hours for both plans. Its two-person factor stays 0.6.
2. Run `cd /srv/dixie-detail && sudo docker compose exec app python manage.py load_pricebook`. It loads the new rules and the Monthly hours as a draft, listing each difference, such as "Two-person time factor: version N has 0.6, the file 0.75". If a draft is already open, publish or discard it first.
3. Open the draft on the pricebook screen, tap **Publish…**, pick the effective date and check the booked-job review. Every two-person job and every Monthly visit from that date is listed with its booked and new time on site, and any job whose new time breaks a scheduling rule is flagged. Take the new time or keep the booked time for each, and publish.

Jobs before the effective date keep the old rules, and a crew change on one of them recalculates with the version in effect on its date.

## Sales tax is not part of a pricebook change

Each job is taxed at the rate in effect for its address on the day of service, so a quarterly rate update flows into booked jobs without a repricing prompt. Because the change is not the owner's choice, the owner gets a push alert for each booked job it touches. See [sales-tax.md](sales-tax.md).
