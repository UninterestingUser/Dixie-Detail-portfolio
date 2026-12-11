---
id: 170
title: "Payments are recorded by the amount received, and the app works out the tip"
summary: "The payment screen takes the amount received: up to the balance goes toward the job, the rest is the tip, splits are redone when the total changes, and a short payment can be taken off the price."
date: 2026-12-11
area: billing
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-11
supersedes: []
superseded_by: []
related: [app/billing/payments.py, app/billing/models.py, app/control/payment_views.py, app/appointments/booking.py, docs/reference/payments.md, docs/guides/taking-payments.md, docs/reference/control-app.md, docs/decisions/0144-recording-payments-and-stripe-pay-links.md, docs/decisions/0145-matching-tap-to-pay-payments.md, docs/decisions/0146-selling-and-redeeming-gift-cards.md]
---

# 0170: Payments are recorded by the amount received, and the app works out the tip

**Status:** accepted · **Date:** 2026-12-11 · **Area:** billing

## Context

The payment screen asked for the amount toward the job and the tip separately ([decision 0144](0144-recording-payments-and-stripe-pay-links.md)). At the job, the person holding the cash knows only what the customer handed over. Splitting it by hand meant subtracting the balance in their head, and a mistake recorded the wrong tip or was refused as more than the balance. Stripe payments were already split by the app when matched ([decision 0145](0145-matching-tap-to-pay-payments.md)). When a job's total changed after it was paid, its payments kept a split that no longer matched the new total.

## Decision

- **One amount:** the record form asks for the method and the **Amount received**, prefilled with the balance, plus the reference and the trade's goods as before. The Tip field is gone.
- **The split** (`billing.payments.split`): up to the job's balance goes toward the job (services and sales tax), and anything past it is the tip. Under the balance, all of it goes toward the job and the rest stays owed. `Payment.amount` and `Payment.tip` keep their meaning. The split is worked out when the job is locked, so two payments at once can't both fill the same balance.
- **Shown before saving:** as the amount is typed, the screen shows the split under it, such as "$280.30 toward the job ($256.00 + $24.30 tax), $19.70 tip" or "$200.00 toward the job, $80.30 still owed".
- **Take the rest off:** after a payment that leaves a balance, the screen offers "Take $80.30 off the price". It sets the on-site adjustment (the job's final price) so the balance comes to exactly $0.00 with tax. It searches the prices before tax for one whose total with tax is exactly what was paid. Where rounding leaves no exact price, it takes the highest one under it, and the cent over becomes the tip. The reason is required and prefilled as "Customer paid $200.00; rest taken off". Anyone who can make an on-site adjustment can use it.
- **Re-splitting** (`billing.payments.resplit`): payments fill the balance in the order they were made. When a job's total changes after payments exist, each payment's split is worked out again, in order: an on-site adjustment, a re-quote from a changed job or a pricebook re-price, or a new address or day that changes the sales tax. Each change is recorded as a `SplitChange` (the old split, the new split, and what caused it) and shown under its payment on the payment screen. The job is then marked paid, or owing again, as its new balance says.
- **Never changed:** imported payments, payments in an export batch, and gift-card payments keep their split. They still count toward the total. If the total falls below what they paid, the payment screen shows the overpayment for a manager to refund.
- **Stripe:** matching a Stripe payment uses the same split.
- **Tips everywhere else** (the receipt text, the bill, the books) read `Payment.tip` as before.

## Consequences

- Recording at the job is one number, and the person sees the split before saving.
- A price change after payment moves money between the job and the tip, which is right for the books. A tip can shrink, or a job can owe again, when the price goes up after it was paid; the payment screen shows why.
- A receipt already texted isn't sent again when a later re-split changes the tip.
- Code that records a payment by its parts (gift cards, and the old form's two amounts in tests) still can: `record` takes either `received` or `amount` and `tip`.
