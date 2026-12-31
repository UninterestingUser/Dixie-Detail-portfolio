---
id: 204
title: "SALE and the sale's name, at the right beside the sale price"
summary: "On the booking page a sale line reads SALE: and the sale's name, at the right against the sale price. It never wraps: a name that doesn't fit leaves SALE alone."
date: 2026-12-30
area: website
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-12-30
supersedes: []
superseded_by: []
tags: [website, promotions, booking]
related: [site/src/scripts/booking/main.js, site/src/pages/book.astro, docs/reference/booking-flow.md, docs/guides/running-a-promotion.md, docs/decisions/0197-two-line-sale-prices-a-closed-day-sentence-and-schedule-under-more.md]
---

# 0204: SALE and the sale's name, at the right beside the sale price

**Status:** accepted · **Date:** 2026-12-30 · **Area:** website

## Context

The sale's name sat at the left, under the service's name and far from the price it explains. Nothing said it was a sale unless the name did, and a long name wrapped.

## Decision

- **The line reads "SALE: New Year Sale",** at the right, against the sale price.
- **It never wraps.** When the whole name doesn't fit, only "SALE" shows. The estimate still gives the name, and screen readers read it.
- **It sits close under the service's name.**

**What it amends:**

| Decision | What changes | What stands |
| --- | --- | --- |
| [0197](0197-two-line-sale-prices-a-closed-day-sentence-and-schedule-under-more.md) | Where the sale's name sits, the word before it, and that a long one wraps | Two lines, both prices from the server, and the rest |

## Alternatives considered

- **Cut a long name short with "…".** Part of a name says little, and "SALE" is enough beside the price.

## Consequences

- A short name shows on more phones, so promotions are best named in two or three words.
