---
id: 190
title: "Receipts are sent by hand, from one page per job"
summary: "No receipt goes by itself. Each job with a payment recorded here has one receipt page, also its invoice, which Send receipt shares by text, email or QR code. The pay link becomes it once nothing is owed."
date: 2026-12-27
area: payments
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-27
supersedes: []
superseded_by: []
tags: [payments, receipts, invoices, texting, email, public-api]
related: [app/billing/receipts.py, app/publicapi/receipt.py, app/publicapi/pay.py, app/control/payment_views.py, app/control/email_links.py, app/messaging/outbox.py, caddy/Caddyfile, app/core/middleware.py, data/message-templates.yaml, site/src/pages/privacy-policy.md, docs/reference/payments.md, docs/reference/public-api.md, docs/reference/text-messages.md, docs/guides/taking-payments.md, docs/decisions/0144-recording-payments-and-stripe-pay-links.md, docs/decisions/0095-canceling-and-removing-jobs.md, docs/decisions/0149-call-and-text-buttons-open-quo.md]
---

# 0190: Receipts are sent by hand, from one page per job

**Status:** accepted; amended by [0203](0203-receipts-emailed-through-gmail.md) · **Date:** 2026-12-27 · **Area:** payments

## Context

A receipt text went out by itself the moment a job was paid in full. It gave only the amount, the method and the tip, and nobody could choose when it went, send it by email or send it again. There was no invoice to give a customer who asked for one. The database had an invoice table that nothing ever wrote to.

## Decision

The owner decided the following on 2026-12-27.

**No receipt goes by itself,** and there is no setting to bring that back. One still queued from before, which has no link, is stopped by the outbox's checks when its turn comes.

**Each job has one receipt page, which is also its invoice,** at `https://api.dixiedetail.com/receipt/<code>`, with the code of the job's pay link. It is worked out from the job each time it is opened and nothing is stored, so it always agrees with the job.

- **It exists once a payment has been recorded here.** A job whose only payments were imported has none and gets the plain not-found page, the same one an unknown code gets.
- **It shows** the business, the invoice number (the job's reference), the job's date, the customer's name, the city and state, the vehicle, each line, the subtotal, the sales tax with its jurisdiction and rate, the total, each payment, the tip, any refunds, and the balance due or "Paid in full".
- **It leaves out** the street address, the customer's phone and email, payment references, a gift card's code, and the reasons for an adjustment, a gift and a refund. An on-site adjustment reads "Adjustment"; a promotion or a customer discount shows by name.
- **A canceled job** with a payment keeps its receipt, which says "Canceled. Nothing is owed." Its pay link stays closed.
- **The PDF** is the browser's own: **Save as PDF** opens the print screen, a print style fits an ordinary job on one page, and the page's title is the file name.

**The pay link becomes the receipt.** Once nothing is owed, `/pay/<code>` redirects to it, and so does coming back from Stripe. If Stripe's webhook hasn't arrived, the page says the receipt will be there in a moment and refreshes itself every 5 seconds, 5 times at most. Only the first look counts as the customer's return, which the "Stripe silent" alert goes by.

**Send receipt,** the last button on a job's **Price** part, opens four choices for anyone who can record a payment:

- **Text** sends the receipt text at once, and again each time it is tapped. Without a mobile number or text consent it is off, with the reason.
- **Email** opens a message already filled in: the mail app on a phone, Gmail's compose screen on a computer, in the account named by `GMAIL_ACCOUNT` when that is set. The person sends it. The whole link stays under 2,000 characters; a longer one leaves out the service lines, never the totals. The app records nothing about emails, because Gmail's Sent folder does.
- **QR code** shows the page's link full screen.
- **View receipt** opens the page.

**The receipt text** gives the link through a new placeholder, `{receipt}`, which its wording must keep. Wording the owner had edited is kept, with the link added at its end.

**The invoice table is removed.** The migration stops, with nothing changed, if the table has any rows.

**What it amends:**

| Decision | What changes | What stands |
| --- | --- | --- |
| [0144](0144-recording-payments-and-stripe-pay-links.md) | The receipt text no longer goes by itself; a paid job's pay link opens the receipt, not "Already paid, thank you"; the public door also lets through `/receipt/` and a code | Recording payments, the pay link and its code, Stripe's webhook, refunds and unpaid jobs |
| [0095](0095-canceling-and-removing-jobs.md) | An invoice no longer keeps a job from being removed, since there is none | A job with a payment or a paid helper can't be removed |

## Alternatives considered

- **Keep the automatic text, with a switch.** The owner wants to choose each time, and a switch would be one more thing to check.
- **Store an invoice when a job is paid.** It would have to be corrected each time the job, its tax or a payment changed. The job already holds every figure.
- **A code of its own for the receipt.** One job would have two codes to look after, and the pay link couldn't simply turn into the receipt.
- **Send email from the server, or through Google's API.** Either needs a new secret and a sending reputation to look after, for a few emails a week.
- **Make the PDF on the server.** Every phone and computer already makes one.

## Consequences

- A customer gets no receipt unless someone sends one, or they open their pay link again.
- Anyone with the link can see the receipt, so it shows only what the customer may pass on. The code can't be guessed, and the page is kept out of search engines and caches.
- A receipt changes when the job does. A PDF saved or an email sent earlier keeps the figures of its day.
- A receipt counts toward the pay link's limit of 20 pages every 10 minutes for each visitor.
- Undoing the wording's migration puts the old starting wording back where it was never edited, and takes the link out of wording that was.
