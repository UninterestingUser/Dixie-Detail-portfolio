---
title: Selling and using gift cards
summary: "How to sell a gift card in the control app, give the buyer the code, take a card on a job's payment screen, check a card's balance and history, and void a card."
audience: [owner, staff]
visibility: internal
status: current
updated: 2026-12-30
tags: [guides, gift-cards, payments, control-app]
related: [docs/decisions/0199-gift-cards-for-a-service.md, docs/guides/running-a-promotion.md, docs/reference/payments.md, docs/decisions/0146-selling-and-redeeming-gift-cards.md, docs/decisions/0054-gift-cards-and-vouchers.md, docs/guides/taking-payments.md, docs/reference/control-app.md, docs/reference/bookkeeping-gnucash.md]
---

# Selling and using gift cards

A gift card is sold as a **Cash value**, a dollar balance the holder spends on one or more jobs, or as a **Full service**, which pays for one service in full whatever it costs later ([payments.md](../reference/payments.md#gift-cards-and-vouchers)). Sales tax is included in both. Gift cards are on **More → Gift cards**.

## Selling a gift card

1. On **More → Gift cards**, tap **Sell gift card**. For a customer already on record, open their page and tap **Sell** beside Gift cards, under **Pricing,** instead.
2. For a new buyer, enter **Buyer first and last name** and **Buyer phone number**. Both are optional. A number already on record is that customer, and the card goes on their record. A name with no number stays on the card alone, with no customer record.
3. Under **For**, enter the recipient's name if the card is a present. It is optional.
4. Pick the **Channel**, where the conversation and sale happened: **Phone**, **Text**, **Email**, **In person** or **Other**. For Other, type where, such as Facebook Messenger. It is optional.
5. Pick the **Type of sale**:
   - **Cash value:** enter the **Amount**, from $5.00 to $2,000.00.
   - **Full service:** pick the vehicle by **Year, make, model**, or by **Vehicle type** when you only know the class and size. Then pick the service, the condition and any add-ons. The price, tax and total show; you can't type them. When a promotion includes gift cards, its chip picks itself; tap **None** to leave it off.
6. Tap **Take payment**.

"No set price" means that class or condition is priced by hand. Sell it as **Cash value** instead.

## Taking the payment

The payment screen takes the whole amount at once. Anything over it is recorded as a tip, and never goes on the card:

- **Tap to Pay:** tap it here, take the amount, plus any tip, in Stripe's app, then tap **Match** when it shows. It says how much is the tip.
- **Text link** texts the buyer the payment link. It needs their number and text consent. Without them, tap **Copy link** and send it yourself, or show the **QR code**.
- **Record:** Cash, Venmo, PayPal, Cash App or Bitcoin. Under **Received**, enter everything you were given; the split between the card and the tip shows under it. Add a reference if there is one, then tap **Record payment**. **Check** is the owner's only.

The card and its code are made when it is paid. Until then the sale is under **Unpaid sales** on **More → Gift cards**: tap it to open it again, or **Delete** it, which closes its link. It keeps the price it was made at.

If the buyer pays by the link, it then shows what they bought, the amount and "Paid in full". It never shows the code: give them the card yourself.

A Tap to Pay payment taken first can also be sold as a Cash value card from **More, Stripe payments**: open **Not a job** and tap **Sell gift card**.

## Giving the buyer the card

The card screen shows what goes on the certificate: the code, such as DD-7KQ4-M9XP, the amount or the service and add-ons, the vehicle type, the vehicle if you gave one, the recipient and the business's phone and website.

- **Show it** to the buyer to write down or photograph.
- **Copy code** copies it, to paste into a message you send yourself.
- **Print** prints the card alone.

The system never texts the card to anyone. The recipient hasn't agreed to texts.

## Taking a gift card on a job

1. On the job's payment screen, under **Record**, tap **Gift card** and type the code. Capitals, spaces and dashes don't matter.
2. Tap **Check balance** to see what is left on the card, or what a Full service card covers.
3. For a Cash value card, **From the card** starts at the most the card can pay: its balance or the job's balance, whichever is less. Change it to take less.
4. Tap **Record payment**.

### A Full service card

**Check balance** shows the card beside the job: the service, vehicle type, condition and add-ons.

- **It matches** when the service, class and size are the same. **Record payment** then pays for the card's service, condition and add-ons in full, at any price. The job's price for them changes to what the card was sold for. Anything else on the job, such as another add-on or a higher condition, is left to pay another way.
- **"Not on this job"** names an add-on the card includes and the job doesn't have. Add it on **Reprice** first; the card can't give it later.
- **It doesn't match:** pick **Dollar value** to use it like a Cash value card, with anything left staying on it. A manager can pick **Cover it anyway** and give a reason, and it then works like a match.
- **"Is left to pay, less than the card's"** means earlier payments left too little for the card. Nothing was changed. Take one of those payments off, or save the card for another job.
- **"Verify the address first"** means the job's address has no sales tax rate yet.

A Full service card works once. **Recorded by mistake** or a full refund puts the job's prices back and makes the code work again.

### A Cash value card

When the card doesn't cover the bill, take the rest another way, such as by Tap to Pay or cash, as a second payment. Whatever is left on the card stays for a later job. A tip can't come from the card. The customer's receipt lists the payment as "Gift card", never with the card's code.

"No gift card has that code" means the code is wrong: check it letter by letter against the card. A used-up or voided card says so and takes nothing.

## Checking a card's balance and history

On **More → Gift cards**, type the code under **Code** and tap **Look up**. Or tap a card in the list, or on the buyer's page. The card screen shows what is left and each line of its history: the sale, each job it paid toward, any refund put back on it, and any void.

**Outstanding**, on **More → Gift cards**, is everything left on the cards. The business owes it until the cards are used.

## Refunding a job paid by gift card

A manager records the refund on the gift-card payment, as for any payment ([taking-payments.md](taking-payments.md#refunds)). The amount goes back onto the card, not to the customer in cash. A Full service card's payment is refunded whole or not at all.

## Voiding a card

A manager voids a card sold by mistake, or one the buyer wants the money back for:

1. For a card bought by Tap to Pay, refund it in Stripe's Dashboard first. Give back cash or the other methods by hand.
2. On the card screen, open **Void card**.
3. Enter the **Reason**, pick **Given back by** (or **Not given back**), and add a reference if there is one.
4. Tap **Void card**.

The card can't be used again. What it already paid stays on its jobs.
