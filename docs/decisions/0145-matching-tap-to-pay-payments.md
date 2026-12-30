---
id: 145
title: "Matching Tap to Pay payments, and payments before the launch"
summary: "Card by Tap to Pay waits 2 hours for a card-present payment of at least the balance and offers it; nothing is matched without a tap. PAYMENTS_LIVE keeps payments off needs you until the launch."
date: 2026-11-27
area: payments
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-30
supersedes: []
superseded_by: []
related: [app/billing/payments.py, app/billing/webhooks.py, app/control/payment_views.py, app/control/action_items.py, app/notifications/notify.py, docs/reference/payments.md, docs/guides/taking-payments.md, docs/operations/setting-up-stripe.md, docs/decisions/0144-recording-payments-and-stripe-pay-links.md, docs/decisions/0140-push-notifications-in-the-control-app.md]
---

# 0145: Matching Tap to Pay payments, and payments before the launch

**Status:** accepted, amended by [0199](0199-gift-cards-for-a-service.md) · **Date:** 2026-11-27 · **Area:** payments

## Context

A Tap to Pay payment is taken in Stripe's Dashboard app on the Pixel. It reaches the server as a card-present charge with an amount and a time, and nothing that says which job it was for. Until the launch, the owner also takes real Tap to Pay payments for jobs still booked through Setmore, which this system knows only as imported jobs, if at all.

## Decision

- **Card by Tap to Pay** on a job's payment screen makes the job wait up to 2 hours. It is offered the next card-present payment of at least its balance (the balance when the wait started), taken after the wait started, give or take 5 minutes for the clocks, and not already on a job.
  - **The offer** reads "$215.00 at 2:14 PM: match to this job? $15.00 over the balance as a tip", with **Match** and **Not this one**. The screen checks for it every 5 seconds.
  - **Nothing is matched without a tap.** Matching records the payment toward the balance, the rest as the tip, with Stripe's fee and net.
  - **Not this one** passes that payment over and waits for the next.
  - **Two jobs waiting for the same amount** are each offered the payment. The first confirmed takes it, and the other is no longer offered it.
- **Unmatched Stripe payments** have a list on **Account, Payments**. Each one suggests the jobs on the same day, in Eastern time, that owe no more than it, nearest in time first.
  - **From the list:** a payment is matched with one tap on a suggestion, or set aside as not for a job here, with what it was for.
  - **From a job's payment screen:** it lists the last two days' unmatched payments, to match one there, even one for less than the balance.
- **After the launch:**
  - an unmatched payment still unmatched 24 hours after it arrived goes on "needs you";
  - the person waiting for a Tap to Pay payment gets a push when one arrives, showing the customer's first name and service only, under their **Alerts for your own jobs** preference.
- **Before the launch,** while the setting `PAYMENTS_LIVE` is off, Stripe payments still arrive and are listed. None goes on "needs you" or sends a push, and none is matched or suggested to an imported job, automatically or by suggestion. Each payment records whether it arrived before the launch. Turning the setting on at launch starts the normal rules for payments from then on, and those that arrived before stay off "needs you" and away from imported jobs.

## Alternatives considered

- **Matching by itself on an exact amount and time.** Two jobs of the same price on one day are common, a single wrong match moves money between customers' records, and the tip makes amounts differ anyway.
- **Typing the job's reference into Stripe's app.** It would have to be typed by hand for every payment, on a customer's doorstep, and one typo leaves it unmatched anyway. One tap here is quicker.
- **Suggesting imported jobs before the launch.** Setmore's jobs are imported with their payments already in the old books; a suggestion would invite recording one twice.

## Consequences

- A Tap to Pay payment taken without starting the wait is still found: on the unmatched list, on the job's payment screen, and after 24 hours on "needs you".
- Payments taken for Setmore jobs before the launch are set aside by hand from the list; nothing reminds anyone about them.
- One more push category, "Card payment to match", follows the person's job alerts preference.
