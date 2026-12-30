---
id: 146
title: "Selling, redeeming and voiding gift cards"
summary: "Gift cards are sold in the control app by hand or by a Tap to Pay payment, with a readable DD-XXXX-XXXX code and no text to the recipient; redeemed by code on the payment screen; voided by a manager."
date: 2026-11-29
area: payments
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-30
supersedes: []
superseded_by: []
related: [app/billing/gift_cards.py, app/billing/models.py, app/control/gift_card_views.py, docs/reference/payments.md, docs/reference/bookkeeping-gnucash.md, data/gnucash-accounts.yaml, docs/guides/selling-and-using-gift-cards.md, docs/decisions/0054-gift-cards-and-vouchers.md, docs/decisions/0144-recording-payments-and-stripe-pay-links.md, docs/decisions/0145-matching-tap-to-pay-payments.md, docs/decisions/0053-check-and-trade-owner-only.md]
---

# 0146: Selling, redeeming and voiding gift cards

**Status:** accepted, amended by [0199](0199-gift-cards-for-a-service.md) and [0200](0200-a-gift-cards-buyer-is-optional.md) · **Date:** 2026-11-29 · **Area:** payments

## Context

[Decision 0054](0054-gift-cards-and-vouchers.md) settled what a gift card is: a dollar balance, sales tax included, owed until used, spent across any number of jobs, and posted to Liabilities:Gift Cards Outstanding. The gift card record and its balance check existed since Phase 1, but nothing sold a card, found one by its code or ended one. Phase 4, Step 6 builds that, using the payment methods of [decision 0144](0144-recording-payments-and-stripe-pay-links.md).

## Decision

**Selling a card** (Account, Gift cards, or a customer's page):

- **The amount** is from $5.00 to $2,000.00, a limit against typing mistakes. It includes sales tax, and none is charged at the sale.
- **The buyer** is a customer on record, or a first name and mobile number. A number already on record is that customer, matched as a website booking is; any other makes a new customer. Buying a card records no text consent.
- **The recipient** is optional, and a name only. Nothing is texted to the recipient, who hasn't consented, or to the buyer.
- **The payment** is one of the payment screen's methods by hand: cash, Venmo, PayPal, Cash App to the $cashtag, Bitcoin or, for the owner only, check ([decision 0053](0053-check-and-trade-owner-only.md)). A card is never sold for a trade, which has no account to post to.
- **A card payment** is taken by Tap to Pay in Stripe's app, then picked on the sell screen from the last two days' unmatched Stripe payments ([decision 0145](0145-matching-tap-to-pay-payments.md)). It must be exactly the card's amount, since a card takes no tip. Picking it stores Stripe's fee and net on the card, and the payment is no longer unmatched. Pay links stay one per job.
- **The card screen** shows the code, the amount, the recipient and the business's name, phone, website and mailing address, to show, copy or print.

**The code** reads like DD-7KQ4-M9XP: "DD" and two groups of four random characters from the pay link's alphabet, with no 0, O, 1, I, L or U, so it can be read aloud or copied by hand. That is about 6.6 × 10^11 codes. A code is found however it is typed, in lower case, with spaces or without the dashes or "DD". The control app always posts a code and never puts it in an address, so codes stay out of the server's logs.

**Redeeming a card:** **Gift card** on a job's payment screen takes the code and shows the balance. **Apply gift card** takes up to the card's balance and the job's balance, or less if typed, as a gift-card payment on the job. The rest is paid another way. A card can span several jobs and never goes below zero. It pays no tip, because decision 0054 posts a card's use only to income and sales tax. A wrong code says only that no card has that code.

**A refund of a gift-card payment** goes back onto the card, since the payment came from Liabilities:Gift Cards Outstanding. A payment from a card that was taken off as recorded by mistake also puts its amount back.

**Voiding a card** is a manager's only, with a reason. It ends the card and records:

- the balance the void released;
- how that went back to the buyer: card refunded in Stripe, or a method by hand, with a reference, or "not given back";
- who voided it, and when.

What the card already paid stays on its jobs. A used-up card has nothing to void. A refund made in Stripe of a Tap to Pay sale is shown on the card for a manager to void it. **How a void posts in GnuCash is decided in Phase 6,** with the owner's accountant, from what is stored; until then the export has no void entry.

**Tracking:** each card has its history (the sale, each use, each refund back onto it and the void) with the balance after each. **Account, Gift cards** shows the total outstanding, a liability, with the totals sold, used and released by voids, and lists cards with a balance, used up or voided. Each card keeps change history.

**For the Phase 6 export** (decision 0054's entries): the sale's day, amount, method (the account the buyer paid into), reference, Stripe fee and net, and its own export batch. Each use is a gift-card payment on its job, which posts from Liabilities:Gift Cards Outstanding like any paid job. A void has an export batch of its own.

## Alternatives considered

- **A pay link for a gift card.** The card would have to wait unpaid until Stripe's webhook arrived, with its code unusable meanwhile, and the pay link, Checkout and webhook would all change. Remote buyers can pay by Venmo, PayPal or Cash App, and Tap to Pay covers a buyer in person.
- **Texting the card to the recipient.** The recipient never agreed to texts ([text-messages.md](../reference/text-messages.md)). The buyer can pass on the code or a printed card.
- **A shorter or numeric code.** Easier to type, but guessable. Eight characters from 30 are unguessable and still short enough to read out.
- **Deciding the void's GnuCash entry now.** Releasing a balance that isn't given back is income of some kind, and that is the accountant's call. Storing what happened lets Phase 6 post it either way.
- **Letting a card pay the tip.** Decision 0054 posts a card's use to income and sales tax only. A customer who wants to tip from the card can ask for it to go toward the job instead.

## Consequences

- **Account, Gift cards** is a new screen, and the customer page and the payment screen each gain a gift card section.
- A Tap to Pay payment can now go on a job or on a gift card, and the unmatched list offers both.
- The $5.00 to $2,000.00 limits are a guard, not a business rule from the owner; change them in `app/billing/gift_cards.py`, with a new decision, if a real sale needs it.
- Phase 6 has to settle the void's entry before the first export that includes a voided card.
