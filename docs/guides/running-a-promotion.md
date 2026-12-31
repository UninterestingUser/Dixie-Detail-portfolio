---
title: Running a promotion
summary: How a manager adds, edits and ends a promotion, what customers and staff see while it runs, how to add or take one off a job, and how to change jobs priced with a sale the old way.
audience: [owner, staff]
visibility: internal
status: current
updated: 2026-12-30
tags: [guides, promotions, pricing, control-app]
related: [docs/decisions/0189-promotions-apply-by-the-day-a-price-is-set.md, docs/reference/pricing.md, docs/reference/control-app.md, docs/reference/booking-flow.md, docs/guides/booking-a-job.md, app/promotions/management/commands/adjustments_to_promotion.py]
---

# Running a promotion

A promotion is a named sale, such as "Christmas Sale 20%". It is priced into every booking made while it runs, on the website and in the control app ([decision 0189](../decisions/0189-promotions-apply-by-the-day-a-price-is-set.md)), into Full service gift cards, or both ([decision 0199](../decisions/0199-gift-cards-for-a-service.md)). Only managers can add or change one.

## Add a promotion

Tap **More**, then **Promotions**, then **Add promotion**.

1. **Name:** customers see it on the estimate and the receipt.
2. **First day** and **Last day:** both count, from midnight to midnight Eastern.
3. **Type** and **Amount:** a percent, or dollars. Dollars come off once for each job, not once for each service.
4. **Applies to:** **New bookings**, **Gift cards** or **Both**. Gift cards means Full service cards sold while it runs; a Cash value card never gets one.
5. **Services:** pick each one on sale, under Main, Add-ons and Maintenance. None is picked to start. A maintenance plan gets the discount only when you pick it here, and only on the first visit of a series.

Tap **Save**. There is nothing else to turn on: it starts and ends on its own, on the website too.

**What counts is the day the customer books,** not the day of the job. A job booked on the last day for two weeks later gets the sale. A job booked the day before the sale doesn't, even if the work is done during it.

## Change or end one

Tap it in the list. The list has three parts: **Active**, **Upcoming** and **Ended**.

- **Edit** anything and tap **Save**. It applies to bookings from then on. Booked jobs keep their price.
- **End now** stops it at once. To run it again, give it new dates.
- **Delete** shows only for one that has never been used on a job or a quote.

## What customers see

On the booking page, a service or add-on on sale takes two lines: its name with the regular price crossed out, then "SALE:" and the promotion's name beside the sale price. Keep the name short: when it doesn't fit on the line, as on a phone, customers see only "SALE" there. The estimate shows the promotion by name, with what it takes off. The "from" prices on the other pages stay regular.

If a customer also has their own pricing, each service gets whichever takes off more, never both.

## On a booking or a job

- **Price & book and the booking screen** show a **Promotion** row while one applies. It picks the best one; tap **None** or another to change it.
- **Custom price** on the booking screen sets your own price, with a reason. No promotion comes off it.
- **Reprice** has the same row. Tap a promotion to add it to a job booked earlier, or **None** to take it off. **Discount** picks itself as the reason.
- **A service added to a booked job** gets the promotion running that day, if it covers that service.

## Change jobs priced the old way

Before promotions, a sale was an on-site adjustment with the sale's name as the reason. This command finds those jobs, booked and completed, and replaces the adjustment with the promotion's line. Run it on the production host, in `/srv/dixie-detail`:

```bash
sudo docker compose exec app python manage.py adjustments_to_promotion "Christmas Sale 20%"
```

It only lists the jobs whose reason contains that text, in capitals or not. Add the promotion first, with the dates the sale had; past dates are fine. Then see what would change:

```bash
sudo docker compose exec app python manage.py adjustments_to_promotion "Christmas Sale 20%" --promotion "Christmas Sale 20%"
```

A job changes only when the promotion gives the same total to the cent. The rest are listed with what the promotion would give, for you to check, and are never changed. To make the changes, run it again with `--apply`:

```bash
sudo docker compose exec app python manage.py adjustments_to_promotion "Christmas Sale 20%" --promotion "Christmas Sale 20%" --apply
```

No total, tax or payment changes, and nobody is texted.
