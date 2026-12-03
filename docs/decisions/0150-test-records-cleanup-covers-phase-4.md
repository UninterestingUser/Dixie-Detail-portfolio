---
id: 150
title: "The test records cleanup covers Phase 4's records"
summary: "delete_test_records also deletes test customers' texts, pushes about them, payments on their jobs with refunds and Stripe charges, and gift cards they bought, keeping any card that paid a real job."
date: 2026-12-02
area: control-app
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-12-02
supersedes: []
superseded_by: []
related: [app/publicapi/test_records.py, app/publicapi/management/commands/delete_test_records.py, app/billing/test_gift_cards.py, docs/reference/public-api.md, docs/decisions/0100-public-api-quotes-and-bookings.md, docs/decisions/0102-removing-or-canceling-a-job-booked-from-a-request.md]
---

# 0150: The test records cleanup covers Phase 4's records

**Status:** accepted · **Date:** 2026-12-02 · **Area:** control-app

## Context

`delete_test_records` deletes every customer marked test and everything of theirs ([decision 0100](0100-public-api-quotes-and-bookings.md)). Phase 4 added records it didn't know about. Checked at the Phase 4 close on 2026-12-02:

- **A test job with a payment was kept.** Removing a job refuses one with a payment, so the cleanup reported "Kept" and left the job, its customer, the payment, any refund and the Stripe charge behind it. Phase 4's acceptance pays every test job.
- **A gift card bought by a test customer stopped the whole run.** A card protects its buyer, so deleting the customer failed and nothing was deleted.
- **Texts** went with their customer, but a test customer who was kept kept them too.
- **Pushes** about test records stayed in the Notifications screen's list until they aged out, and one still queued could be sent.

## Decision

`delete_test_records` also deletes, for the test customers:

- their texts, queued and sent, so a queued one is never sent;
- the pushes queued or logged about them: each marked "(test)", and any that opens a test job's or customer's screen;
- the payments on their jobs, with their refunds and the Stripe charges they came from, before the jobs are removed;
- the gift cards they bought, with their change history and the Stripe charge a card was sold by.

A card a test customer bought that paid for a real customer's job is kept, with that payment and its buyer, and the report says why. `--dry-run` counts every one of these. The deleted Stripe charges are real Stripe records of the acceptance payments, which were refunded; Stripe keeps its own copy.

## Consequences

- After acceptance, one run leaves no test record behind, and the restore test sees only real data.
- A gift card sold to a name and mobile in the control app is never a test customer's, even from a test number, because the control app doesn't mark customers test. Such a card, and any job booked for that customer in the control app, has to be voided or canceled by hand.
