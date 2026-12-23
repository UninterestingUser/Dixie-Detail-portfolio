---
title: Selling and using gift cards
summary: "How to sell a gift card in the control app, give the buyer the code, take a card on a job's payment screen, check a card's balance and history, and void a card."
audience: [owner, staff]
visibility: internal
status: current
updated: 2026-12-22
tags: [guides, gift-cards, payments, control-app]
related: [docs/reference/payments.md, docs/decisions/0146-selling-and-redeeming-gift-cards.md, docs/decisions/0054-gift-cards-and-vouchers.md, docs/guides/taking-payments.md, docs/reference/control-app.md, docs/reference/bookkeeping-gnucash.md]
---

# Selling and using gift cards

A gift card is a dollar balance, sales tax included, that the holder spends on one or more jobs ([payments.md](../reference/payments.md#gift-cards-and-vouchers)). Gift cards are on **Price, Gift cards**.

## Selling a gift card

1. On **More → Gift cards**, tap **Sell a gift card**. For a customer already on record, open their page and tap **Sell** beside Gift cards, under **Pricing,** instead.
2. Enter the **Amount**, such as $100.00. Sales tax is included; none is added.
3. For a new buyer, enter their first name, last name and mobile. A number already on record is that customer, and the card goes on their record.
4. Enter the **Recipient**'s name if the card is a present. It is optional.
5. Pick **Paid by**:
   - **Cash, Venmo, PayPal, Cash App or Bitcoin:** add the note or reference if there is one. **Check** is the owner's only.
   - **Card:** first take the amount in Stripe's app with Tap to Pay, with no tip. After a few seconds it appears here as "Tap to Pay: $100.00 at 2:14 PM". Pick it. It must be exactly the card's amount.
6. Tap **Sell gift card**. The card screen opens.

A Tap to Pay payment taken first can also be sold from **More, Stripe payments**: tap **Sell a gift card with it**.

## Giving the buyer the card

The card screen shows the code, such as DD-7KQ4-M9XP, the amount, the recipient and the business's phone and website.

- **Show it** to the buyer to write down or photograph.
- **Copy code** copies it, to paste into a message you send yourself.
- **Print** prints the card alone.

The system never texts the card to anyone. The recipient hasn't agreed to texts.

## Taking a gift card on a job

1. On the job's payment screen, under **Record**, tap **Gift card** and type the code. Capitals, spaces and dashes don't matter.
2. Tap **Check balance** to see what is left on the card. You can skip this: the card then pays as much as it can.
3. **From the card** starts at the most the card can pay: its balance or the job's balance, whichever is less. Change it to take less.
4. Tap **Record payment**.

When the card doesn't cover the bill, take the rest another way, such as by Tap to Pay or cash, as a second payment. Whatever is left on the card stays for a later job. A tip can't come from the card. When the job is paid in full, the customer's receipt text says "by gift card".

"No gift card has that code" means the code is wrong: check it letter by letter against the card. A used-up or voided card says so and takes nothing.

## Checking a card's balance and history

On **More → Gift cards**, type the code under **Look up a code** and tap **Look up**. Or tap a card in the list, or on the buyer's page. The card screen shows what is left and each line of its history: the sale, each job it paid toward, any refund put back on it, and any void.

**Outstanding**, on Price and at the top of Price, Gift cards, is everything left on the cards. The business owes it until the cards are used.

## Refunding a job paid by gift card

A manager records the refund on the gift-card payment, as for any payment ([taking-payments.md](taking-payments.md#refunds)). The amount goes back onto the card, not to the customer in cash.

## Voiding a card

A manager voids a card sold by mistake, or one the buyer wants the money back for:

1. For a card bought by Tap to Pay, refund it in Stripe's Dashboard first. Give back cash or the other methods by hand.
2. On the card screen, open **Void this card**.
3. Enter the **Reason**, pick how **The balance went back** (or **Not given back**), and add a reference if there is one.
4. Tap **Void card**.

The card can't be used again. What it already paid stays on its jobs.
