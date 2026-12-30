---
id: 203
title: "The control app emails receipts, through the owner's Gmail"
summary: "Email shows the receipt as an invoice and sends it from support@dixiedetail.com through the Gmail API, with permission to send only. The job's log keeps who it went to. Until Gmail is connected, Email works as before."
date: 2026-12-30
area: payments
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-30
supersedes: []
superseded_by: []
tags: [payments, receipts, invoices, email, google, secrets]
related: [app/billing/receipts.py, app/billing/gmail.py, app/billing/templates/billing/receipt_email.html, app/control/payment_views.py, tools/gmail-sign-in.py, compose.yaml, ops/lib/stack.sh, docs/reference/payments.md, docs/reference/configuration.md, docs/architecture/secrets.md, docs/guides/taking-payments.md, docs/decisions/0190-receipts-sent-by-hand-from-one-page.md, docs/decisions/0123-a-separate-public-service-and-a-photo-sandbox.md]
---

# 0203: The control app emails receipts, through the owner's Gmail

**Status:** accepted · **Date:** 2026-12-30 · **Area:** payments

## Context

**Email** opened a message filled in with plain text, because a link can hold nothing else ([decision 0190](0190-receipts-sent-by-hand-from-one-page.md)). Customers got a list of labels and figures that didn't look like an invoice, and the job didn't say whether one had been sent.

## Decision

The owner decided the following on 2026-12-30.

- **One email, two versions.** The HTML version looks like an invoice. The plain text version has the lines the email had before. Both are made from the receipt page's own data, so they show the same figures and leave out the same things.
- **The HTML is plain on purpose:** one column of 600 px at most, inline styles, a real table for the lines, the business's name as text, and a button to the receipt page. It has no picture, web font or tracking, and nothing is fetched when it is opened. One small style block is for dark mode, which can't be inline.
- **Email opens a screen** with **To**, filled in from the customer; the subject; the email as it will look; and **Send**. A changed address is used for that email only. The receipt is made again as it is sent, so it is always the job as it stands.
- **The job's Log records** who it went to, when, and who sent it, for each email Gmail took. A second tap on **Send** doesn't send a second email.
- **Nothing goes by itself or is tried again.** A failure shows on the screen. When Gmail doesn't confirm an email it was handed, the screen says to look in its Sent folder first.
- **It is sent with the Gmail API** from support@dixiedetail.com, an alias of the owner's Google account, so the copy is in the owner's Sent folder and replies reach the owner's inbox. The app calls Google directly, with no new library, as it does Stripe.
- **The permission is `gmail.send` alone:** it can send, and read nothing.
- **Only the control app's service has the two secrets,** `GOOGLE_OAUTH_CLIENT_SECRET` and `GMAIL_SEND_REFRESH_TOKEN`. The public service, which the internet reaches, never does. `GOOGLE_OAUTH_CLIENT_ID` is a setting. Without all three, **Email** opens Gmail or the phone's mail app with the plain text, as before.
- **The owner signs in once,** with `tools/gmail-sign-in.py` on the workstation. It shows the token once and writes nothing to disk.

**What it amends:**

| Decision | What changes | What stands |
| --- | --- | --- |
| [0190](0190-receipts-sent-by-hand-from-one-page.md) | The app can send the email itself, and records that it did | One receipt page for each job, sent only by hand; Text, QR code and View receipt; and the filled-in email while Gmail isn't connected |

## Alternatives considered

- **An email service such as Postmark.** Another account, and its copies and replies wouldn't be in the owner's mailbox.
- **SMTP with an app password.** The password opens the whole mailbox. The token can only send.
- **The calendar's service account.** Sending as the owner would need permission across the whole Workspace.
- **Queue the email and try again later.** A receipt could then go long after someone gave up and sent it another way.

## Consequences

- Changing the Google password ends the sign-in, and so do six months without an emailed receipt. The screen says so, and the owner signs in again.
- Someone who took over the control app's container could send email as the owner until the access is removed, but not read any.
- The app can't tell whether an email arrived. A bounce comes to the owner's inbox.
- The database now holds the addresses receipts went to.
