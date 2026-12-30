---
id: 201
title: "A tip with a gift card sale"
summary: "Anything paid over a gift card's amount, by hand or by Tap to Pay, is recorded as a tip. It is income at the sale and never part of the card's balance."
date: 2026-12-30
area: payments
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-30
supersedes: []
superseded_by: []
tags: [gift-cards, payments, tips]
related: [app/billing/gift_cards.py, app/billing/models.py, app/control/gift_card_sale_views.py, docs/guides/selling-and-using-gift-cards.md, docs/reference/payments.md, docs/reference/bookkeeping-gnucash.md, docs/decisions/0170-payments-recorded-by-amount-received.md, docs/decisions/0199-gift-cards-for-a-service.md]
---

# 0201: A tip with a gift card sale

**Status:** accepted · **Date:** 2026-12-30 · **Area:** payments

## Context

A gift card's payment took exactly the card's amount. A buyer who paid more had no way to have the rest recorded.

## Decision

- **Record asks what was received,** prefilled with the card's amount. Anything over it is the tip, shown as it is typed, as on a job ([decision 0170](0170-payments-recorded-by-amount-received.md)).
- **Tap to Pay offers a payment of at least the card's amount.** It names the tip before someone confirms it.
- **Less than the amount is refused.** A card is paid for all at once.
- **The tip is kept apart on the card's record.** It is not in the card's balance, what is outstanding or what a void releases, and no sales tax is charged on it. It will post to Income:Tips on the day of the sale.
- **The pay link takes the card's amount alone.** The buyer's paid page shows a tip taken another way.

**What it amends:**

| Decision | What changes | What stands |
| --- | --- | --- |
| [0199](0199-gift-cards-for-a-service.md) | A sale can take a tip, and Tap to Pay can be over the amount | The whole amount at once, and that someone confirms a Tap to Pay payment |

## Alternatives considered

- **Add the extra to the card.** The buyer meant it for the crew, not the recipient, and a Full service card's amount is worked out, never typed.

## Consequences

- Money given back for a voided card doesn't include the tip. Give that back apart if it is owed.
