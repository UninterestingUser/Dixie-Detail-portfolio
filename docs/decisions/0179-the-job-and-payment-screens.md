---
id: 179
title: "The job and payment screens, and Completed as the only way to finish"
summary: "The job is one screen in four parts with the same next step as Today. Completed is the only way to finish a job, and Mark booked undoes it. The payment screen has the balance first and one set of method chips."
date: 2026-12-22
area: control-app
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-22
supersedes: []
superseded_by: []
related: [docs/decisions/0176-control-app-v2.md, docs/decisions/0178-today-and-completed.md, docs/decisions/0141-the-day-of-a-job.md, docs/decisions/0144-recording-payments-and-stripe-pay-links.md, docs/decisions/0146-selling-and-redeeming-gift-cards.md, docs/decisions/0163-request-google-review-per-customer.md, docs/decisions/0170-payments-recorded-by-amount-received.md, docs/reference/control-app.md, docs/guides/running-a-job-day.md, docs/guides/taking-payments.md, app/control/next_step.py, app/control/job_view.py, app/control/payment_views.py]
---

# 0179: The job and payment screens, and Completed as the only way to finish

**Status:** accepted · **Date:** 2026-12-22 · **Area:** control-app

## Context

The job screen was one long page of about ten sections. What to do next was in the middle of it, and problems, such as a Time Off clash, were near the end. A job could be finished two ways: **Completed**, which records the time, and **Mark completed**, which didn't, so the time-on-site report missed those jobs. The payment screen had separate sections for a card, a payment by hand and a gift card.

## Decision

- **Four parts,** Job, Price, Texts and Log, all in one response. A phone shows one at a time; from 1000 px all show. The part in the address opens first, and an error opens the part and the fold that hold it. Without the script they follow in order.
- **One next step.** `next_step` works out the button and the progress line for Today and the job alike.
- **Problems first.** Not confirmed, differences from the record, an open Time Off clash and "Booked outside the rules" are notices above the facts.
- **Completed is the only way to finish a job** (the owner's decision). Someone who forgot taps it late, then a manager corrects the time under **Times**. **Mark completed** is gone. A page still open with the old button records the time too.
- **Mark booked** undoes Completed. It clears the Completed time, logged like any change to the times, so Completed can finish the job again.
- **Edit and Cancel job** share the row at the foot. The cancel popup keeps every choice.
- **Directions** shows whenever the job has an address.
- **The log** is one list, newest first: overrides, calendar notes, changes to the times and the job's last 50 changes.
- **Ask for a review** is a switch that saves at once.
- **Payment:** the balance is first and large. **Tap to Pay**, **Text link** and **QR code** are under Card. Under Record, one set of chips holds every method. **Gift card** shows the code with **Check balance**; **Trade** shows the goods. The button always says **Record payment**.
- **Send receipt** (Phase 6) has its place on Price. It shows only once a payment is recorded. Paid in full, it takes the place of Take payment; part paid, both show.

**What it amends:**

| Decision | What changes | What stands |
| --- | --- | --- |
| [0141](0141-the-day-of-a-job.md) | The Day of the job section is now the next step, Times and Text “On my way” | What is recorded, and when |
| [0144](0144-recording-payments-and-stripe-pay-links.md), [0170](0170-payments-recorded-by-amount-received.md) | The names of the buttons, and Received for Amount received | Every rule about payments, the split and the tip |
| [0146](0146-selling-and-redeeming-gift-cards.md) | Gift card is a method chip; Record payment replaces Apply gift card | The code is posted, never in an address; the card's limits |
| [0163](0163-request-google-review-per-customer.md) | The job's box is the switch Ask for a review | When a request goes, and who changes it |
| [0178](0178-today-and-completed.md) | A job booked again offers Completed, not Open job | The rest |

## Alternatives considered

- **Keep Mark completed for a forgotten tap.** It leaves no time, and the report can't tell a missing time from a short job.
- **Keep the old Completed time after Mark booked.** Completed refuses a time already recorded, so with Mark completed gone the job could never be finished.
- **A page for each part.** Each tap would load again, and a wide screen shows them all together.

## Consequences

- A job finished late carries the time of the tap until a manager corrects it.
- Staff who aren't managers can't correct a time, as before.
- The part shown follows the address, so a link can open any of them.
