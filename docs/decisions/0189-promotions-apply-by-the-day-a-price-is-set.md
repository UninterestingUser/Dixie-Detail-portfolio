---
id: 189
title: "Promotions apply by the day a price is set"
summary: "A promotion is a named sale priced into every booking made while it runs, on the website and in the control app, for the services picked. Booked jobs keep the price they were given."
date: 2026-12-27
area: pricing
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-30
supersedes: []
superseded_by: []
tags: [pricing, promotions, website, control-app, reprice]
related: [app/promotions/models.py, app/promotions/offers.py, app/promotions/management/commands/adjustments_to_promotion.py, app/pricebook/pricing.py, app/appointments/repricing.py, app/control/promotion_views.py, app/publicapi/catalog.py, site/src/scripts/booking/main.js, docs/reference/pricing.md, docs/reference/booking-flow.md, docs/reference/public-api.md, docs/reference/control-app.md, docs/reference/bookkeeping-gnucash.md, docs/guides/running-a-promotion.md, docs/decisions/0055-percentage-promotions-round-to-the-cent.md, docs/decisions/0059-quoted-price-is-price-of-record.md, docs/decisions/0171-customer-pricing-rules.md, docs/decisions/0188-a-changed-job-keeps-its-agreed-prices.md]
---

# 0189: Promotions apply by the day a price is set

**Status:** accepted, amended by [0197](0197-two-line-sale-prices-a-closed-day-sentence-and-schedule-under-more.md) and [0199](0199-gift-cards-for-a-service.md) · **Date:** 2026-12-27 · **Area:** pricing

## Context

The database had promotions and the pricing engine could take them off, but there was no screen to add one and no job got one on its own. A sale was an on-site adjustment typed on each job, with the same reason each time. The engine also checked a promotion's dates against the job's date, so a customer who booked during a sale for the week after it would have lost it.

## Decision

The owner decided the following on 2026-12-27.

**A promotion is a named sale priced into every booking made while it runs.** Its name, dates, amount, type and services decide who gets it, and nothing else does.

- **Which apply:** those active, in Eastern time, on the day the price is set: the day the job is booked, or the day a service is added to it. The job's own date doesn't count. The first and last day both count, up to midnight.
- **Only a whole one applies by itself:** percent or dollars off, both dates, at least one service and no promo code. Those imported with past jobs have no dates or services, so they never do. Vouchers and promo codes are unchanged.
- **Everywhere:** an active promotion applies on the website and in the control app. The `on_website` field no longer decides anything.
- **A maintenance plan** gets one only when the plan itself is picked, and then only the first visit of a series does.

**The engine's discount step stays as decision 0171 has it.** Each service, with its condition line, gets at most one discount, a promotion or a customer pricing rule, in the combination with the lowest total. A dollar promotion comes off once for each job and never takes it below $0. A price the owner typed gets no discount.

**Booked jobs keep their price.** Adding, editing or ending a promotion never changes a booked job. A promotion's change history gives its terms on any past day, so a later change to the job works its discount out again at the terms it was given.

- **A service added on Reprice or Edit** gets the promotion running that day, if it covers that service. The other lines keep their prices (decision 0188).
- **An add-on added beside a custom price,** at its standard price, can get one too. The custom price itself never does.

**In the control app,** a **Promotion** row of chips shows on Price & book, the booking screen and Reprice, only when a promotion applies. The one that gives the lowest total picks itself; anyone can pick **None** or another. On Reprice nothing is added until it is picked by hand, and **Discount** then picks itself as the reason.

**Custom price on the booking screen** sets the price before tax for the whole job, with a required reason. The job keeps its regular lines, with no discount, and one on-site adjustment line makes up the difference, as typing a price on Reprice does. If the customer has pricing rules, they are skipped for that job, so a later change to a rule doesn't come off the custom price. Each visit of a series gets the same custom price.

**On the website,** `GET services` sends the regular and the sale price of each service, and the page shows the first crossed out. The page asks for them as it opens and again after midnight Eastern, so a sale starts and ends with no rebuild.

- **A dollar promotion on an add-on** shows on the add-on's card only when nothing else it covers can be on the same job. It comes off once for each job, so a sale price on both cards would promise it twice. The estimate card is always exact.
- **"From" prices** on the other pages stay regular, and so do the prices on the offline form.
- **A quote** keeps its promotion until it expires, also when a new quote is issued for another day before then.
- **An offline request** gets the promotions that were active when the customer sent it. The form showed regular prices, so the request is flagged as priced differently.

**The screen,** **More → Promotions**, is for managers. One that has been used on a job or a quote can be ended but not deleted. **End now** stops it at once, not at midnight. One that was ended runs again only when it is given new dates.

**Jobs priced the old way** are changed by a command, `adjustments_to_promotion`: a dry run by default, and only where the promotion gives the same total to the cent. It lists the rest for the owner.

**In the books,** a promotion stays its own kind of line. The GnuCash export posts it to Income:Discounts & Refunds as an extra debit split.

**What it amends:**

| Decision | What changes | What stands |
| --- | --- | --- |
| [0171](0171-customer-pricing-rules.md) | A promotion's dates are checked against the day the price is set, not the job's date | One discount for each service and the lowest total; a customer rule's dates are still checked against the job's date |
| [0188](0188-a-changed-job-keeps-its-agreed-prices.md) | An added service can also get the promotion running that day, a custom-priced job's add-ons included | What is on a job keeps its price and its discount |

## Alternatives considered

- **Go by the job's date.** A customer would see one price while booking and pay another, and a full calendar during a sale would mean nobody could get it.
- **Bake sale prices into the website's pages.** A sale would start and end only with a rebuild, and a failed rebuild would show a wrong price.
- **Update booked jobs when a promotion changes.** Customers agreed to the price they booked at.
- **Take a promotion off a custom price.** The price would then come to something other than the number typed.

## Consequences

- A migration changes only the help text of the promotion fields. No row and no column changes, and the code before it works with the database as it is.
- A customer who booked the day before a sale doesn't get it. The owner can add it by hand on Reprice.
- Moving a job to another day neither adds nor takes off a promotion.
- A browser can keep the `services` answer for up to five minutes, but never past midnight Eastern. A sale ended early with **End now** can show for those minutes; the estimate card and the booking go by the server.
