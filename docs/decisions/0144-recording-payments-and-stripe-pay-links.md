---
id: 144
title: "Recording payments, short Stripe pay links, receipts and refunds"
summary: "A payment screen records each method against the balance; a short pay link opens a fresh Stripe Checkout session; Stripe's webhook records payments, fees and refunds; paid in full texts a receipt."
date: 2026-11-27
area: payments
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-30
supersedes: []
superseded_by: []
related: [docs/decisions/0190-receipts-sent-by-hand-from-one-page.md, app/billing/payments.py, app/billing/stripe.py, app/billing/webhooks.py, app/billing/models.py, app/publicapi/pay.py, app/control/payment_views.py, caddy/Caddyfile, app/core/middleware.py, data/message-templates.yaml, docs/reference/payments.md, docs/reference/bookkeeping-gnucash.md, docs/reference/public-api.md, docs/operations/setting-up-stripe.md, docs/decisions/0008-stripe-and-manual-payments.md, docs/decisions/0038-two-doors-access-model.md, docs/decisions/0053-check-and-trade-owner-only.md, docs/decisions/0141-the-day-of-a-job.md, docs/decisions/0143-one-formatter-per-placeholder.md]
---

# 0144: Recording payments, short Stripe pay links, receipts and refunds

**Status:** superseded in part by [0190](0190-receipts-sent-by-hand-from-one-page.md): receipts are sent by hand, and a paid job's link opens its receipt; amended by [0199](0199-gift-cards-for-a-service.md): a link can be for a gift card sale; the rest stands · **Date:** 2026-11-27 · **Area:** payments

## Context

Phase 4, Step 5 builds what [payments.md](../reference/payments.md) settled: payment due at the time of service, cards through Stripe ([decision 0008](0008-stripe-and-manual-payments.md)), the other methods recorded by hand, and Check and Trade for the owner only ([decision 0053](0053-check-and-trade-owner-only.md)). The payment model and the bookkeeping's account mapping were already in place.

Stripe's own Checkout address is several hundred characters long. Texted, it would run the payment text past two parts, and carriers treat long, unfamiliar links as suspicious. A Checkout session also expires in at most 24 hours, and a job's balance can change after the link is sent.

## Decision

- **The payment screen,** opened by Departed (in place of the Price section, [decision 0141](0141-the-day-of-a-job.md)) or from any job. It shows:
  - the total with tax, what was paid toward it, and the balance;
  - each way to take the balance: Card by Tap to Pay, Text payment link, Show QR code, and by hand Cash, Venmo, PayPal, Cash App to the $cashtag, Bitcoin and, for the owner only, Check and Trade.

  Each method is its own payment, so a split payment or a partial one is simply several payments. The amount toward the job is never more than the balance. The tip is entered apart and never taxed. When the balance reaches zero the job is marked paid (`paid_at`). A refund doesn't reopen the balance: it is money given back on a paid job, booked to Discounts & Refunds. A payment of less than the balance leaves the rest owed; a new payment never records a negative tip, as the imported Baserow history does. Settling for less is a change to the final price, an on-site adjustment line with its reason.
- **The short pay link** is `https://api.dixiedetail.com/pay/<code>` (the setting `PAY_LINK_BASE`). The code is 8 random characters with no 0, O, 1, I, L or U, one per job.
  - **Opening it** makes a Stripe Checkout session for the job's balance at that moment, carrying the job's reference, and redirects to it. A session for the same amount made in the last 50 minutes is reused. So the link never expires and always asks for what is owed.
  - **Other pages:** a paid job shows "Already paid, thank you", and an unknown code gets a plain not-found page.
  - **The QR code** shows the same link, full screen.
  - **The text** is "Dixie Detail: Your total today is $X. Pay securely here: {link}". Someone taps it, so the mode and consent checks apply and quiet hours don't.
- **The two doors** ([decision 0038](0038-two-doors-access-model.md)): Caddy and the public service allow exactly `/pay/` followed by an 8-character code on the public door, with the same expression in both, and a test checks they agree. The page is rate-limited per visitor (20 every 10 minutes) and names no customer.
- **Stripe's webhook,** at `/api/public/v1/webhooks/stripe`:
  - **Checks:** each event is verified with `STRIPE_WEBHOOK_SECRET` (Stripe's signature, at most 5 minutes old) and handled once, by its ID, in one transaction with what it records.
  - **A paid Checkout session from a pay link** records the payment on its job by itself, with the method Stripe reports (card, with Apple Pay or Google Pay noted, or Cash App Pay).
  - **A card-present charge** (Tap to Pay in Stripe's app) becomes an unmatched Stripe payment ([decision 0145](0145-matching-tap-to-pay-payments.md)).
  - **A refund made in Stripe** records a refund on its payment.
  - **Every Stripe payment** stores Stripe's fee and the net, for the Phase 6 export.
- **The Stripe key** is a restricted live key, `STRIPE_SECRET_KEY`. It has exactly Checkout Sessions Write, and PaymentIntents, Charges and Balance Read. Both Stripe secrets are mounted only in the public service; the control app holds neither.
- **The receipt.** When a job is paid in full, it texts once: "Dixie Detail: Thank you! We received $X by {method} on {date} for your {service}, including a $15.00 tip." The tip part is left out when there is none. $X is everything received. Stripe's own email receipt also goes to a customer with an email, when it is turned on in Stripe.
- **Refunds.** A card refund is made in Stripe's Dashboard and arrives by webhook. Any other is recorded by a manager, with a reason. Each refund stores the sales tax in it: the part toward the job (the tip goes back last) times the job's share of tax in its total. The books post it as [bookkeeping-gnucash.md](../reference/bookkeeping-gnucash.md) says.
- **Unpaid jobs:** a list of completed jobs with a balance, kept in the control app only and never in the export. One unpaid 3 days after it was completed (the setting **Days before an unpaid job needs you**) goes on "needs you". Imported jobs, whose payments are in the old books, are left out.
- **The sample pay link for the two-part check** is now the short link, so [decision 0143](0143-one-formatter-per-placeholder.md)'s Stripe-length sample no longer applies. `{method}` and `{tip}` are new placeholders with their own formatters.

## Alternatives considered

- **Texting Stripe's Checkout address.** It expires within a day, would run the text past two parts, and looks like phishing to carriers.
- **A Stripe Payment Link per job.** It is short, but on Stripe's domain, and fixed to one amount, which goes stale after a partial payment.
- **A link shortener.** It is a third party between the customer and the payment, on another unfamiliar domain.
- **Giving the control app the Stripe key, to refund from it.** Refunds are rare and Stripe's Dashboard does them well. Keeping the key out of the app means a key that can only make Checkout sessions and read.
- **A refund reopening the balance.** The unpaid list would then show refunded jobs as owed, which they aren't.

## Consequences

- The public door serves one more path, and the public service holds two more secrets.
- The payment text fits in one part, and the receipt in two with the longest sample.
- A pay link payment for more than the balance when it arrives, for example after a cash payment in between, records the extra as a tip, with a note to check.
- Opening a link makes at most one Checkout session per amount per 50 minutes. One a link preview made and nobody pays expires by itself.
