---
id: 181
title: "The customer list and the customer screen in four parts"
summary: "A customer has four parts: Jobs, Details, Texts and Pricing. Whether texts reach them shows under their name. Need text consent is a filter on the list, and each switch and form comes back to its part."
date: 2026-12-22
area: control-app
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-22
supersedes: []
superseded_by: []
related: [docs/decisions/0176-control-app-v2.md, docs/decisions/0179-the-job-and-payment-screens.md, docs/decisions/0180-one-screen-for-price-and-open-times.md, docs/decisions/0095-canceling-and-removing-jobs.md, docs/decisions/0163-request-google-review-per-customer.md, docs/decisions/0165-how-each-customer-agreed-to-texts.md, docs/decisions/0168-current-and-previous-records-and-the-catalog-on-the-vehicle-screen.md, docs/decisions/0171-customer-pricing-rules.md, docs/reference/control-app.md, docs/guides/finding-a-customer.md, app/control/customer_view.py, app/control/views.py]
---

# 0181: The customer list and the customer screen in four parts

**Status:** accepted · **Date:** 2026-12-22 · **Area:** control-app

## Context

The customer page was one long column of a dozen sections. Their next job was far below their contact details, and a STOP was a line in the middle. The customers to ask for text consent were behind a link at the top of the list.

## Decision

- **The list** has the look of the booking's customer step: the city in gray after the name, the newest vehicle, and the count of completed jobs. A search also shows the phone number, every vehicle and the second contacts, since any of them can be what matched.
- **Ask for consent,** with its count, is a filter beside **All.** It opens the same screen, at the same address, as Need text consent did.
- **One line under the count of jobs** says since when, whether texts reach them, and their pricing in effect today. "Replied STOP", "No text consent" and "No phone number" are red.
- **Four parts,** built as the job's are ([0179](0179-the-job-and-payment-screens.md)): Jobs, Details, Texts and Pricing. From 1000 px all show at once, with the jobs at the left.
- **Jobs** are Booked, soonest first, then Past and Canceled, newest first. Canceled is a fold. A row has the total and whether it is paid; how it was paid is on the job.
- **Details:** tapping a row edits it. Its Current switch is beside it, outside the link, so a tap on one is never a tap on the other.
- **Saving comes back to the part it was in,** such as `#texts` after consent is recorded.
- **The forms** use chips, switches and folds. A fold with something filled in, or a problem, starts open. The consent wording is unchanged.

**What it amends:**

| Decision | What changes | What stands |
| --- | --- | --- |
| [0095](0095-canceling-and-removing-jobs.md) | Canceled jobs are a fold under Past | Who canceled, the notice and the quoted total |
| [0163](0163-request-google-review-per-customer.md) | The switch is in Texts and saves when tapped | Only a manager changes it |
| [0165](0165-how-each-customer-agreed-to-texts.md) | Need text consent is the Ask for consent filter; the button is **Record consent** | The address, the wording, the history and the mistake form |
| [0168](0168-current-and-previous-records-and-the-catalog-on-the-vehicle-screen.md) | The switch is on the row; its word (Previous, Retired) starts the line under the name | What Current means, and the note of booked jobs |
| [0171](0171-customer-pricing-rules.md) | Pricing is a part; the kind, services and vehicles are chips | The rules and who changes them |

## Alternatives considered

- **"In Quo contacts" for the Quo switch,** as the design drew it. It reverses what the switch saves, so a stale screen could save the opposite. It stays **Keep out of Quo.**
- **A search box on Ask for consent.** The list is short, and the box at the top of the screen searches everyone.

## Consequences

- Second contacts still have no form of their own: a row shows them, and its number calls.
- A link to a section of the old page, such as `#addresses` or `#canceled`, still opens it.
