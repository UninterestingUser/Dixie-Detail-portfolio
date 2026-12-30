---
id: 199
title: "Gift cards sold for a service, and an unpaid sale that is not a card"
summary: "A gift card is sold for a cash value or for a service, which it then pays for in full whatever it costs later. A sale is its own record until it is paid, and a promotion can include gift cards."
date: 2026-12-30
area: payments
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-30
supersedes: []
superseded_by: []
tags: [gift-cards, payments, promotions, sales-tax, control-app]
related: [app/billing/gift_cards.py, app/billing/covers.py, app/billing/models.py, app/billing/payments.py, app/billing/tax.py, app/control/gift_card_sale_views.py, app/control/gift_card_views.py, app/promotions/offers.py, app/publicapi/pay.py, app/publicapi/receipt.py, docs/reference/payments.md, docs/reference/bookkeeping-gnucash.md, docs/reference/sales-tax.md, docs/reference/public-api.md, docs/guides/selling-and-using-gift-cards.md, docs/guides/running-a-promotion.md, docs/decisions/0054-gift-cards-and-vouchers.md, docs/decisions/0146-selling-and-redeeming-gift-cards.md, docs/decisions/0144-recording-payments-and-stripe-pay-links.md, docs/decisions/0145-matching-tap-to-pay-payments.md, docs/decisions/0177-move-and-reprice.md, docs/decisions/0189-promotions-apply-by-the-day-a-price-is-set.md]
---

# 0199: Gift cards sold for a service, and an unpaid sale that is not a card

**Status:** accepted, amended by [0200](0200-a-gift-cards-buyer-is-optional.md) and [0201](0201-a-tip-with-a-gift-card.md) · **Date:** 2026-12-30 · **Area:** payments

## Context

Every gift card was a dollar balance. A buyer who wants to give a Full Detail had to guess an amount, and a later price change left the recipient short. A card was made only once it was paid for, on the same screen, so it couldn't be paid by a link. Promotions had no way to include or leave out gift cards.

## Decision

**Selling**

- **Two types.** Cash value takes an amount from $5.00 to $2,000.00 and works as every card did. Full service takes a vehicle class and size, by year, make and model or by type, then a service, a condition and add-ons.
- **A Full service amount is worked out, never typed:** today's price, less a promotion that includes gift cards, with no customer pricing rule, plus sales tax at the highest approved rate in the service area's counties. The $5.00 to $2,000.00 limits don't apply. A class or condition with no set price is sold as Cash value.
- **An unpaid sale is a record of its own,** not a gift card. The card and its code are made with the payment, in one transaction, so no list, total or liability can count a card nobody paid for. The sale keeps the price it was made at. It can be opened again or deleted, which closes its pay link.
- **Payment is the next screen:** Tap to Pay, a pay link by text or QR code, or a method by hand, for the whole amount with no tip.
- **A pay link belongs to a job or to a gift card sale,** exactly one, enforced by the database. Once paid, a sale's link shows what was bought, the amount, the date and "Paid in full", never the code.

**Promotions**

- **Applies to:** New bookings, Gift cards or Both. Every promotion made before this is New bookings. One for gift cards only never touches a booking, the website, Reprice or an offline request. Cash value never gets one.

**Using a Full service card**

- **It matches** a job with the same service, class and size. It then pays for that service, the condition up to the card's, and the card's add-ons on the job, in full, whatever they cost now. Everything else on the job keeps its price and is paid another way.
- **The card's amount becomes the price of the covered lines,** split into a price before tax and the tax at the job's own rate. Any promotion or customer discount on those lines comes off, and so does their share of an on-site adjustment that took money off. Sold at $355.00 plus 9.75%, $389.61, and used where the rate is 9.25%: $356.62 plus $32.99 tax.
- **The price before tax is the amount divided by one plus the combined rate,** rounded to the cent, and the tax is the rest. Reprice's after-tax price rounds state and local tax apart, and would give $356.63 plus $32.98. The owner's example is followed.
- **It doesn't match:** use its dollar value, like a Cash value card, or **Cover it anyway**, for managers, with a reason in the job's log.
- **It is used whole and once.** The card ends at $0.00. An add-on on the card but not on the job is pointed out before it is used, and nothing is given back for it. Taking the payment off or refunding it in full puts the lines back to their earlier prices and makes the code work again. It has no part refund. Once part of a card's dollar value is used, it is dollars from then on.
- **Refused, with nothing changed,** when earlier payments leave less owed than the card's amount, or the job's address has no sales tax rate on file: with no rate, the whole amount would count as income.
- **Reprice leaves the covered lines alone.** A change is worked out on the lines as they are without the card, then the job is covered again. Changing the covered service, vehicle type or add-ons needs the payment taken off first. A new day or address with another rate splits the same amount again.
- **One function does it,** `billing.gift_cards.use()`: the check, the pricing and the payment, in one transaction, with no screen. Online booking will call it later.

**What it amends:**

| Decision | What changes | What stands |
| --- | --- | --- |
| [0054](0054-gift-cards-and-vouchers.md) | A card can be sold for a service, and then pays for it on one job | The liability until it is used, sales tax charged at use, never below zero, vouchers |
| [0146](0146-selling-and-redeeming-gift-cards.md) | The sale form and its payment, a pay link for a sale, how a Full service card is used and refunded | The code, the methods, the limits for Cash value, no text to the recipient, the void |
| [0144](0144-recording-payments-and-stripe-pay-links.md) | A pay link can be for a gift card sale | How a link, Checkout and the webhook work for a job |
| [0145](0145-matching-tap-to-pay-payments.md) | A gift card sale can wait for a Tap to Pay payment, of exactly its amount | Matching on a job, and that someone confirms it |
| [0189](0189-promotions-apply-by-the-day-a-price-is-set.md) | A promotion says whether it is for bookings, gift cards or both | When one applies, one discount for each service, booked jobs keep their price |

## Alternatives considered

- **Make the card when the sale starts, marked unpaid.** Every list, total and export would have to leave it out, and one that forgot would count money nobody paid.
- **Record the difference between the card and today's price as a discount or as income.** The income and tax would no longer add up to what was sold.
- **Give back what the card's service costs less than the card.** The buyer bought the service, not a balance.

## Consequences

- The tax charged at the sale's rate and the tax owed on the job differ when the rates differ. The difference moves between income and tax, and the total stays what was sold.
- The GnuCash export will post a covering payment from the two figures stored with it.
- A Stripe page left open for a deleted sale, or one already paid in cash, can still take a payment. It is listed with the unmatched payments, to refund.
