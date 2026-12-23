---
title: Taking payments
summary: "How to get paid at the job in the control app: the payment screen, Tap to Pay, the pay link and its QR code, cash and the other methods, gift cards, split payments, tips, matching, refunds and unpaid jobs."
audience: [owner, staff]
visibility: internal
status: current
updated: 2026-12-23
tags: [guides, payments, stripe, tap-to-pay, control-app]
related: [docs/decisions/0170-payments-recorded-by-amount-received.md, docs/reference/payments.md, docs/guides/selling-and-using-gift-cards.md, docs/decisions/0144-recording-payments-and-stripe-pay-links.md, docs/decisions/0145-matching-tap-to-pay-payments.md, docs/guides/running-a-job-day.md, docs/reference/control-app.md, docs/reference/bookkeeping-gnucash.md]
---

# Taking payments

Payment is due when the job is done. Tap **Completed** and the job's payment screen opens; until it's paid, **Today** has **Take payment**; any job has **Take payment** under **Price** until it is paid, then **Payments and refunds** ([payments.md](../reference/payments.md)). The screen shows the **Balance** first, with the tax and what was paid under it.

## By card: Tap to Pay

1. Tap **Tap to Pay**. The screen waits for the payment, for up to 2 hours.
2. In Stripe's Dashboard app, take the balance, plus any tip the customer adds, with Tap to Pay.
3. Within a few seconds the payment screen offers it: "$215.00 at 2:14 PM: match to this job? $15.00 over the balance as a tip".
4. Tap **Match**. The job is paid, the extra is the tip, and the customer gets the receipt text. Tap **Not this one** if it was someone else's payment; the screen keeps waiting.

Nothing is matched until you tap. If you forgot to tap **Tap to Pay** first, the payment still arrives: it is listed on the job's payment screen under **Unmatched Stripe payments**, and on **More, Stripe payments**, with the jobs it may be for. Tap **Match** on the right one.

## By the pay link: texted or as a QR code

- **Text link** texts the customer "Dixie Detail: Your total today is $250.00. Pay securely here:" and the job's short link. It goes at once, even in the evening, to a customer who agreed to texts.
- **QR code** shows the same link full screen, for a customer standing next to you to scan.

The customer pays by card, Apple Pay, Google Pay or Cash App Pay. The payment records itself on the job, usually within seconds, and the receipt text goes. The link always asks for what is owed at the moment it is opened, and never expires; once paid it says "Already paid, thank you".

## Cash, Venmo, PayPal, Cash App, Bitcoin, check or trade

Under **Record**, tap the method and type what you **Received**: everything the customer handed over, tip included. It starts at the balance. Under it, the screen shows how it splits, such as "$280.30 toward the job ($256.00 + $24.30 tax), $19.70 tip". Add a reference if there is one (a check number, or the Venmo or PayPal note), and tap **Record payment**.

**Paid less than the balance?** The rest stays owed, and the screen offers **Take off $80.30**. Use it when the customer won't pay the rest: it sets the on-site adjustment so the balance is $0.00 with tax. Keep or change the reason ("Customer paid $200.00; rest taken off") and tap the button.

- **Cash App** here is a payment straight to the $cashtag. Cash App Pay through the pay link records itself.
- **Bitcoin** is recorded by hand.
- **Check** and **Trade** are the owner's only. **Trade** adds a box for the goods and their value.

## Gift card

Under **Record**, tap **Gift card**, type the card's code and tap **Record payment**. Tap **Check balance** first to see what is left on it. The card pays up to its balance; take the rest another way. Selling cards and the rest are in [selling-and-using-gift-cards.md](selling-and-using-gift-cards.md).

## Paid two ways, or in parts

Record each method as its own payment: $100.00 cash, then the rest by Tap to Pay, for example. A payment for part of the balance leaves the rest owed. The job is marked **Paid in full** when the balance reaches $0.00, and the receipt text goes once, with every method and the tip: "Dixie Detail: Thank you! We received $265.00 by cash and card on Thursday, Dec 3 for your Full Detail, including a $15.00 tip."

Tips never count toward the balance and are never taxed. Anything received over the balance is the tip.

## Change the price first

Tap **Reprice** on the Payment screen to set a new price, before or after tax ([Reprice a job](booking-a-job.md#reprice-a-job)). Saving brings you back to the payment.

## When the price changes after payment

If the job's price changes after it was paid (an on-site adjustment, a changed job, a pricebook re-price, or a new address that changes the tax), the app works the payments' splits out again in the order they were made. A higher price takes from the tip first, then leaves a balance; a lower price adds to the tip. Each change shows under its payment as "Split changed", with the old and new amounts and why. Imported payments, payments already sent to the books, and gift-card payments never change; if the price falls below what they paid, the payment screen shows **Overpaid**, and a manager refunds it.

## A payment recorded by mistake

A manager can tap **Recorded by mistake** on a payment recorded by hand, if it isn't in the books yet and has no refund. A Stripe payment can't be taken off; refund it in Stripe instead.

## Refunds

- **Card and Cash App Pay:** refund it in Stripe's Dashboard. The refund shows on the payment by itself.
- **Anything else:** give the money back, then a manager opens **Record a refund** on the payment, enters the amount and the reason, and taps **Record refund**.

A refund doesn't put the job back on the unpaid list. A refund of a gift-card payment goes back onto the card.

## Unpaid jobs

**More, Unpaid** lists completed jobs with a balance. One still unpaid 3 days after it was completed goes on **Alerts**; a manager changes the 3 days on **More, Payments**, in **Alert after**. Open the job's payment screen and text the pay link again, or record the payment when it comes.

## Payments from before the launch

Tap to Pay payments taken before the launch on 2026-12-07, for jobs booked through Setmore, are unmatched Stripe payments. They never go on **Alerts** or send a push. On **More, Stripe payments**, open **Not a job** on any still listed, enter "A job booked through Setmore" and tap **Set aside**.
