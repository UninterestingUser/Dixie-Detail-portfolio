---
id: 200
title: "A gift card's buyer is optional, and its channel is kept"
summary: "A gift card can be sold with no buyer name, phone number or recipient. What is typed stays on the card, and a customer record is made only with a first name and a number. The sale also keeps its channel."
date: 2026-12-30
area: payments
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-30
supersedes: []
superseded_by: []
tags: [gift-cards, customers, control-app]
related: [app/billing/gift_cards.py, app/billing/models.py, app/control/gift_card_sale_views.py, docs/guides/selling-and-using-gift-cards.md, docs/reference/payments.md, docs/decisions/0146-selling-and-redeeming-gift-cards.md, docs/decisions/0199-gift-cards-for-a-service.md]
---

# 0200: A gift card's buyer is optional, and its channel is kept

**Status:** accepted; amended by [0202](0202-text-as-a-gift-card-channel.md) · **Date:** 2026-12-30 · **Area:** payments

## Context

Selling a gift card needed the buyer's first name and phone number. A buyer who writes on Facebook Messenger may give a name and no number, and the sale couldn't go on to payment. Nothing said where a sale came from.

## Decision

- **The buyer's name, their phone number and the recipient are all optional.** The type of sale and its amount or service are still needed.
- **A number on record is that customer,** with or without a name.
- **A new customer record takes a first name and a number.** With only one of them, no record is made, and what was typed stays on the sale and its card.
- **Text link needs a customer** with a number and text consent, as before. Without one, send the link by hand or show the QR code.

- **Channel** says where the conversation and the sale happened: Phone, Email, In person, or Other with a few words, such as "Facebook Messenger". It is optional too, and shows on the payment and card screens, not on the printed card.

**What it amends:**

| Decision | What changes | What stands |
| --- | --- | --- |
| [0146](0146-selling-and-redeeming-gift-cards.md) | The buyer can be unknown, or a name or number with no customer record | How a number is matched, and no text consent from a sale |
| [0199](0199-gift-cards-for-a-service.md) | A sale can have no buyer, and has a channel | The rest |

## Alternatives considered

- **Make a customer from a name alone.** With no number, the next booking can't be matched to it, so the same person ends up with two records.

## Consequences

- A card with no customer isn't on any customer's page. It is on **More → Gift cards**, and its code works the same.
- Without the buyer's number, the code is the only way to find a lost card, apart from the name and date.
