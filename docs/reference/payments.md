---
title: Payments
summary: How each payment method is taken and recorded, the payment screen, Stripe pay links, Tap to Pay matching, receipts, refunds, unpaid jobs, gift cards and the rules for every payment.
audience: [owner, staff, developer]
visibility: internal
status: current
updated: 2026-12-30
tags: [payments, stripe, billing]
related: [docs/decisions/0190-receipts-sent-by-hand-from-one-page.md, app/billing/receipts.py, docs/decisions/0170-payments-recorded-by-amount-received.md, docs/decisions/0146-selling-and-redeeming-gift-cards.md, docs/guides/selling-and-using-gift-cards.md, app/billing/gift_cards.py, docs/decisions/0145-matching-tap-to-pay-payments.md, docs/decisions/0144-recording-payments-and-stripe-pay-links.md, docs/guides/taking-payments.md, docs/operations/setting-up-stripe.md, app/billing/payments.py, docs/decisions/0110-one-website-list-of-payment-methods.md, docs/reference/bookkeeping-gnucash.md, docs/decisions/0008-stripe-and-manual-payments.md, docs/decisions/0009-bitcoin-later-phase.md, docs/decisions/0053-check-and-trade-owner-only.md, docs/decisions/0054-gift-cards-and-vouchers.md, docs/architecture/data-model.md]
---

# Payments

Payment is due at the time of service, with no deposit and no card on file. The customer's preferred payment method is saved at booking. The website offers one list, one entry per method, in the order of `payment_methods_accepted` in [data/business.yaml](../../data/business.yaml): cash, card, Venmo, PayPal, Cash App and Bitcoin; a Cash App choice is saved as Cash App Pay, and both Cash App routes below stay for recording payments ([decision 0110](../decisions/0110-one-website-list-of-payment-methods.md)).

Recording payments is built (Phase 4, Step 5, [decision 0144](../decisions/0144-recording-payments-and-stripe-pay-links.md)). Card and Cash App Pay payments through the pay link record themselves; Tap to Pay payments are matched with one tap ([decision 0145](../decisions/0145-matching-tap-to-pay-payments.md)); the rest are recorded by hand on the payment screen. How to take each one is in [../guides/taking-payments.md](../guides/taking-payments.md); connecting Stripe is in [../operations/setting-up-stripe.md](../operations/setting-up-stripe.md).

## How each method works

| Method | How it is taken at the job | How it is recorded |
| --- | --- | --- |
| Credit or debit card, Apple Pay, Google Pay | The pay link, texted or shown as a QR code; or Tap to Pay on the Pixel in Stripe's Dashboard app | Pay link: by itself, from Stripe's webhook. Tap to Pay: offered to the job waiting for it, then confirmed with one tap |
| Cash App Pay | Inside the same pay link | By itself |
| Cash App to the owner's $cashtag | Direct transfer | By hand, as "Cash App to the owner's $cashtag" |
| Venmo | The owner's Venmo | By hand |
| PayPal | The owner's PayPal | By hand |
| Cash | In hand | By hand |
| Bitcoin | The owner's wallet QR code | By hand, until Phase 7 adds BTCPay invoices |
| Check (owner only) | Handed to the owner, by arrangement | By the owner, with the check number |
| Trade (owner only) | Goods instead of money, by arrangement | By the owner, with what was received and its value |
| Gift card | The card's code, given by the customer | On the payment screen, by its code, up to its balance ([Gift cards](#paying-with-a-gift-card)) |

## The payment screen

Completed opens it, **Take payment** on Today does until the job is paid, and the job has it under **Price** ([decision 0144](../decisions/0144-recording-payments-and-stripe-pay-links.md)).

- **The balance** is the job's quoted total with tax (its lines, and the sales tax at its address on its day) less what its payments put toward it so far.
- **Recording a payment** takes the method and the amount received, prefilled with the balance ([decision 0170](../decisions/0170-payments-recorded-by-amount-received.md)). Up to the balance goes toward the job, services and sales tax; anything past it is the tip. Under the balance, all of it goes toward the job and the rest stays owed. The split shows under the amount as it is typed, such as "$280.30 toward the job ($256.00 + $24.30 tax), $19.70 tip" or "$200.00 toward the job, $80.30 still owed". Stripe payments split the same way when matched.
- **Tips** are never taxed and never count toward the balance.
- **Take the rest off the price:** after a payment that leaves a balance, the screen offers "Take $80.30 off the price". It sets the on-site adjustment so the balance is exactly $0.00 with tax, with a required reason, prefilled as "Customer paid $200.00; rest taken off". Where rounding leaves no exact price, the price is a cent under and that cent is the tip. Anyone who can make an on-site adjustment can use it.
- **When the total changes** after payments (an on-site adjustment, a changed job, a pricebook re-price, or a new address or day that changes the tax), the payments' splits are worked out again in the order they were made, and each change is shown under its payment with the old split, the new one and the cause. A higher price takes from the tip first, then leaves a balance; a lower one adds to the tip. Imported payments, payments already in an export batch, and gift-card payments never change. If the total falls below what they paid, the screen shows the overpayment, for a manager to refund.
- **A split or a partial payment** is simply one payment per method or per time. A partial payment leaves the rest owed.
- **Paid in full:** paying the balance in full marks the job paid. Nothing is texted; **Send receipt** is on the job ([Receipts](#receipts)).
- **Card:** **Tap to Pay**, **Text link** and **QR code** ([decision 0179](../decisions/0179-the-job-and-payment-screens.md)).
- **By hand:** Cash, Venmo, PayPal, Cash App to the $cashtag and Bitcoin, plus, for the owner only, Check and Trade.
- **A payment recorded by mistake** can be taken off by a manager, while it isn't in the books and has no refund. A Stripe payment can't be: refund it in Stripe.

## The pay link and the QR code

Each job has one short link on the business's own domain, such as `https://api.dixiedetail.com/pay/7KQ4M9XP` (the setting `PAY_LINK_BASE`). The code is 8 random characters with no 0, O, 1, I, L or U, so it can't be guessed or misread.

- **Opening it** makes a Stripe Checkout session for the job's balance at that moment, carrying the job's reference, and goes to it, so the link never expires and always asks for what is owed. The customer pays by card, Apple Pay, Google Pay or Cash App Pay, as turned on in Stripe.
- **When nothing is owed** it opens the job's [receipt](#receipts), and so does coming back from Stripe. If Stripe hasn't reported the payment yet, the page says the receipt will be there in a moment and refreshes itself every 5 seconds, 5 times at most. An unknown code gets a plain not-found page, and a canceled job's link is closed.
- **Text link** sends "Dixie Detail: Your total today is $250.00. Pay securely here: https://api.dixiedetail.com/pay/7KQ4M9XP". It goes at once, at any hour, but only while texts are live and to a customer with text consent ([text-messages.md](text-messages.md)).
- **QR code** shows the same link full screen, black on white, for a customer standing next to you.
- **Stripe's Checkout address is never texted:** it is several hundred characters long and expires within a day.

The public door lets through exactly `/pay/` or `/receipt/` and a code, rate-limited ([public-api.md](public-api.md#the-pay-link-get-paycode)).

## Stripe's webhook

Stripe reports each payment and refund to `/api/public/v1/webhooks/stripe`, verified with `STRIPE_WEBHOOK_SECRET` and handled once ([public-api.md](public-api.md#stripes-webhook-post-webhooksstripe)).

- **A paid pay link** records the payment on its job by itself, with the method Stripe reports: card, with Apple Pay or Google Pay noted, or Cash App Pay.
- **A Tap to Pay payment** becomes an unmatched Stripe payment.
- **A refund made in Stripe** records a refund on its payment.
- **Every Stripe payment** stores Stripe's fee and the net, for the Phase 6 export.

The server uses a restricted live key, `STRIPE_SECRET_KEY`, with only Checkout Sessions Write and PaymentIntents, Charges and Balance Read. It is held by the public service alone ([../operations/setting-up-stripe.md](../operations/setting-up-stripe.md)).

## Matching Tap to Pay payments

Tap **Tap to Pay**, then take the payment in Stripe's app ([decision 0145](../decisions/0145-matching-tap-to-pay-payments.md)).

- **The wait:** for up to 2 hours the job waits for the next card-present payment of at least its balance, and offers it: "$215.00 at 2:14 PM: match to this job? $15.00 over the balance as a tip".
- **Nothing is matched without a tap.** **Match** records it, with the extra as the tip. **Not this one** waits for the next.
- **Two jobs waiting for the same amount** are each offered it; the first confirmed takes it.
- **Unmatched Stripe payments** are on **More, Stripe payments**, each with suggested jobs: the same day, owing no more than it, nearest in time first. Match one there, or set it aside under **Not a job**, such as a job booked through Setmore. A job's payment screen also lists the last two days' unmatched payments, to match one there.
- **With `PAYMENTS_LIVE` on,** as it has been since the launch on 2026-12-07, one still unmatched 24 hours after it arrived goes on **Alerts**, and the person waiting for a Tap to Pay payment gets a push when one arrives.

**Before the launch,** with `PAYMENTS_LIVE` off (its default), the owner took real Tap to Pay payments in Stripe's app for jobs still booked through Setmore. While it is off:

- **Listed only:** they arrive and are listed, but none goes on **Alerts** or sends a push.
- **Never to an imported job:** none is matched or suggested to one, automatically or by suggestion.
- **Turning the setting on** starts the normal rules for payments from then on. Payments received before stay off **Alerts**.

## Receipts

A job's receipt is also its invoice ([decision 0190](../decisions/0190-receipts-sent-by-hand-from-one-page.md)). Nobody gets one by itself: someone taps **Send receipt** on the job, under **Price**.

**The receipt page** is `https://api.dixiedetail.com/receipt/<code>`, with the code of the job's pay link, so a job has one code for paying and for its receipt. It exists once a payment has been recorded here; a job whose only payments were imported has none.

- **It shows the job as it stands now:** the business, the invoice number (the job's reference, such as J-1042), the job's date, the customer's name, the city and state, the vehicle, each line, the subtotal, the sales tax with its jurisdiction and rate, and the total. Then each payment with its date, method, amount and Stripe's card label, the tip, any refunds, and the balance due or "Paid in full". Every figure is the one on the job's **Price** part.
- **A payment's amount** is what went toward the job. When it had a tip, the line also gives the whole amount, which is what the customer's card statement shows.
- **Discounts** show by name. An on-site adjustment reads "Adjustment", never its reason.
- **It leaves out** the street address, the customer's phone and email, payment references, a gift card's code and the reason for a refund.
- **With a balance due,** it links to the pay page. A canceled job's says "Canceled. Nothing is owed."
- **Save as PDF** opens the browser's print screen. The file is named for the invoice, such as "Dixie-Detail-Invoice-J-1042".

**Send receipt** shows once the page exists, for anyone who can record a payment. Paid in full, it takes the place of **Take payment**; part paid, both show.

| Choice | What it does |
| --- | --- |
| **Text** | Sends the receipt text at once: "Dixie Detail: Thank you! We received $265.00 on Thursday, Dec 3 for your Full Detail. Your receipt: https://api.dixiedetail.com/receipt/7KQ4M9XP". The amount is everything received, tips included, and the date is the last payment's. It can be sent again. Without a mobile number or text consent it is off, with the reason |
| **Email** | Opens the receipt as it will be emailed, with **To** filled in from the customer and **Send** ([Emailing it](#emailing-the-receipt)). Until Gmail is connected, it opens an email already filled in with plain text instead: the mail app on a phone, or Gmail in a new tab on a computer, in the account set in `GMAIL_ACCOUNT` ([configuration.md](configuration.md)) |
| **QR code** | Shows the page's link full screen |
| **View receipt** | Opens the page |

- **A very long email opened filled in** leaves out the service lines, to keep its link under 2,000 characters. The totals are always there. One the app sends has every line.
- **Stripe's own email receipt** also goes to a customer with an email on record, for a pay link payment, when it is turned on in Stripe. For Tap to Pay, offer it on the success screen of Stripe's app.

### Emailing the receipt

The app sends the email itself, through the Gmail API, from support@dixiedetail.com ([decision 0203](../decisions/0203-receipts-emailed-through-gmail.md)). Connecting it is in [../operations/connecting-gmail-for-receipts.md](../operations/connecting-gmail-for-receipts.md).

- **One email, two versions.** HTML that looks like an invoice, and plain text for mail programs that show only that. Both come from the receipt page's data and leave out what it leaves out. The HTML has no picture or tracking, follows dark mode, and ends with a **View receipt** button.
- **To** can be changed for that email. The customer's record keeps its own address.
- **It sends the job as it stands** when **Send** is tapped.
- **The job's Log** says "Receipt emailed", to whom, when and by whom. Gmail's Sent folder has the copy, and replies come to its inbox.
- **A failure shows on the screen,** and nothing is tried again. If Gmail doesn't confirm an email, the screen says to look in its Sent folder before sending again.
- **A wrong address** that is typed well isn't refused: the bounce comes to the inbox.

## Refunds

- **A card or Cash App Pay refund** is made in Stripe's Dashboard and arrives by webhook. A refund for a Tap to Pay payment not yet matched waits on it, and is recorded when it is matched.
- **Any other refund** (cash, Venmo, PayPal and the rest) is recorded by a manager on the payment screen with the amount and a reason. The money goes back by hand.
- **The sales tax in it** is recorded with each refund: the part toward the job (the tip goes back last) times the job's share of tax in its total. It posts as [bookkeeping-gnucash.md](bookkeeping-gnucash.md) says.
- **The balance stays closed:** a refund doesn't reopen it, so a refunded job isn't listed as unpaid.

## Unpaid jobs

**More, Unpaid** lists the completed jobs with a balance, oldest first, with what is owed in all.

- **Alerts:** one unpaid 3 days after it was completed goes on **Alerts**, under **Payments**. The days are the setting **Alert after**, changed by a manager on **More, Payments**, with change history.
- **Not sent to the books:** receivables live in the control app only. The export sends a job to the books only once it is paid.
- **Imported jobs are left out:** their payments are in the old books.

## Paying helpers

Helpers are paid a flat amount per job, set for each helper, which the owner can override for one job. Each helper has a pay type, and the pay type decides how their pay is booked:

- **Family helper,** the only type in use: paid as professional services, on the advice of the owner's accountant. The owner confirmed on 2026-10-17 that family helper pay posts to Expenses:Professional Services. How family helpers are paid will be revisited when their help becomes regular.
- **Employee,** planned: paid normal wages per job. The wages account and payroll are a later decision, made before the first employee is hired.

The accounts are in [bookkeeping-gnucash.md](bookkeeping-gnucash.md). Helpers' names, ages and pay totals are kept in the control app, never in these docs. See [decision 0053](../decisions/0053-check-and-trade-owner-only.md).

## Gift cards and vouchers

A gift card is sold for a **cash value**, a dollar balance that can be spent across several jobs, or for a **full service**, which pays for that service once ([decision 0054](../decisions/0054-gift-cards-and-vouchers.md), [decision 0146](../decisions/0146-selling-and-redeeming-gift-cards.md), [decision 0199](../decisions/0199-gift-cards-for-a-service.md)). Sales tax is included in the amount either way. The amount is money owed until the card is used. How to do each is in [../guides/selling-and-using-gift-cards.md](../guides/selling-and-using-gift-cards.md).

### Selling a gift card

- **The buyer** is optional ([decision 0200](../decisions/0200-a-gift-cards-buyer-is-optional.md)): a customer on record, or a name and phone number as far as they are known. A number already on record is that customer. A first name with a new number makes a customer record, with no text consent. With only one of them, it stays on the card and no record is made.
- **The recipient** is optional, a name only. Nothing is texted to the recipient, who hasn't consented.
- **The channel** is optional: Phone, Text, Email, In person, or Other with a few words. It says where the sale happened, and stays on the card's screen.
- **Cash value** takes an amount from $5.00 to $2,000.00.
- **Full service** takes the vehicle, by year, make and model or by its type, then the service, the condition and the add-ons. The amount is worked out, never typed: today's price, less a promotion that includes gift cards, with no customer pricing rule, plus sales tax at the highest rate on file for the service area. A class or condition with no set price is sold as Cash value.
- **An unpaid sale is not a gift card.** It has no code, can't be used and is in no total. It keeps the price it was made at, even when a promotion ends. **More → Gift cards** lists unpaid sales, to open again or delete.
- **The payment** is the next screen, for the whole amount at once. Anything over it is a tip ([decision 0201](../decisions/0201-a-tip-with-a-gift-card.md)), kept apart from the card's balance and not taxed. It is taken by Tap to Pay, of at least the amount and confirmed with one tap; the sale's pay link, texted or as a QR code; or cash, Venmo, PayPal, Cash App to the $cashtag, Bitcoin or check (owner only). A card is never sold for a trade or another card. The gift card and its code are made with the payment. Texting the link needs the buyer's number and text consent, as on a job; it also shows on the screen, to send by hand.
- **No sales tax is recorded at the sale.** It is charged when the card is used on a job.
- **The code** reads like DD-7KQ4-M9XP, eight random characters with no 0, O, 1, I, L or U. It is found however it is typed. The card screen shows what goes on the certificate: the code, the amount or the service and add-ons, the vehicle type, the vehicle if one was given, and the recipient. The code is never in an address, a log or the buyer's paid page.

### Paying with a gift card

- **Gift card,** a method under **Record**, takes the code. **Check balance** shows what is left on the card, or what a Full service card covers beside what the job is, and records nothing.
- **A card never goes below zero,** and pays no tip, since its use posts to income and sales tax only.
- **A wrong code** says only that no card has that code. A used-up or voided card says so and takes nothing.

**Cash value.** **Record payment** takes up to the card's balance and the job's balance, or less when you say so. When the balance doesn't cover the bill, the rest is paid another way. What is left on the card is spent on a later job. A refund goes back onto the card.

**Full service.** When the job has the card's service, class and size, the card pays for that service, its condition and its add-ons in full, whatever they cost now:

- **The covered lines and their tax come to exactly the card's amount,** at the job's own rate. A card sold at $355.00 plus 9.75% tax, $389.61, used where the rate is 9.25%, shows $356.62 plus $32.99 tax. A promotion or customer discount on those lines comes off.
- **Everything else is paid another way:** another add-on, or what a higher condition costs over the card's.
- **When it doesn't match,** use its dollar value like a Cash value card, or, for a manager, **Cover it anyway**, with a reason in the job's log.
- **When earlier payments leave less owed than the card's amount,** or the address has no tax rate on file, the screen says so and nothing changes.
- **The code works once.** Taking the payment off, or refunding it in full, puts the job's lines back to their earlier prices and makes the code work again. There is no part refund.
- **Reprice leaves the covered lines alone.**

### Gift card history, the total outstanding and voids

- **Each card's history** lists the sale, each use with its job, each refund back onto it and any void, with the balance after each. Cards keep change history.
- **More → Gift cards** shows the total outstanding, what is left on cards not voided. It is a liability: Liabilities:Gift Cards Outstanding in GnuCash. It also shows what was sold, used and released by voids, and lists cards with a balance, used up or voided.
- **A void** is a manager's only, with a reason. It ends the card and records the balance released and how it went back to the buyer, if it did. What the card already paid stays on its jobs. A card refund is made in Stripe's Dashboard first; one made in Stripe is shown on the card.

### Free vouchers

- **A free voucher** is a promotion with a code and a dollar value. It appears on the job as a promotion line, and never takes more than the job's price.
- How gift cards and vouchers post in GnuCash is in [bookkeeping-gnucash.md](bookkeeping-gnucash.md).

## Owner-only methods

Checks and trades are accepted by the owner case by case and are never offered on the website. A check posts to the business checking account in GnuCash. A trade is left out of the GnuCash export and listed for manual entry, like bitcoin. See [decision 0053](../decisions/0053-check-and-trade-owner-only.md).

## Rules for every payment

- **Totals include sales tax,** shown as its own line on the payment link and the receipt.
- **Tips** are recorded separately and are not taxed. A payment of less than the balance leaves the rest owed. The imported Baserow history records a short payment as a negative tip, so those jobs' lines still show the full price; new payments never have one. To settle for less, type the price on **Reprice**, before or after tax, which adds an on-site adjustment line with its reason ([decision 0177](../decisions/0177-move-and-reprice.md)).
- **Card details never touch the server.** Stripe handles them.
- **Prepayments** are recorded as payments before the job, so the appointment shows as already paid. The one imported gift-card job is such a prepayment.
- **A job paid two ways,** such as part cash and part check, has one payment for each method.
- **A job given as a gift** carries a "no charge" line, with a reason, that brings its total to zero. It has no payment.
- **A final price that differs from the list price** is an on-site adjustment line with a reason. The list price stays on the job's lines.
- **Unpaid finished jobs** stay as open balances in the control app ([above](#unpaid-jobs)); they are not sent to the books until paid.

## Later options

- A deposit or card on file can be added; the data model leaves room for it.
- PayPal Checkout could automate PayPal and Venmo; its Venmo button works for US merchants and customers.
- Bitcoin automation is Phase 7, with BTCPay Server on the home server and the Lightning decision made then.

## Account checks still open

The owner is to confirm the Stripe account is in the business's name, create the restricted key and the webhook, and run a small pay link and Tap to Pay test ([../operations/setting-up-stripe.md](../operations/setting-up-stripe.md)). The owner is also to confirm that the Venmo and Cash App accounts are business profiles, because both restrict business use of personal accounts.
