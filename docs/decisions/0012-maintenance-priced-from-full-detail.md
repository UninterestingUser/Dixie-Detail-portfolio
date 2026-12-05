---
id: 12
title: "Maintenance plans are priced as a share of Full Detail"
summary: "Quarterly Maintenance is 80% and Monthly Maintenance 50% of the Full Detail price, stored as a rule."
date: 2026-10-07
area: pricing
status: superseded
audience: [owner, developer]
visibility: internal
updated: 2026-12-04
supersedes: []
superseded_by: [docs/decisions/0161-monthly-maintenance-hours-and-two-person-crew-factor.md]
related: [docs/reference/pricing.md, data/pricing-rules.yaml]
---

# 0012: Maintenance plans are priced as a share of Full Detail

**Status:** superseded in part by [0161](0161-monthly-maintenance-hours-and-two-person-crew-factor.md): Monthly Maintenance takes 75% of the Full Detail hours and Quarterly 100%; the price ratios stand · **Date:** 2026-10-07 · **Area:** pricing

## Context

The owner's maintenance prices followed Full Detail by fixed ratios.

## Decision

Store the ratios as rules, not as separate prices. Both plans take the Full Detail hours and are booked by the owner only.

## Alternatives considered

- None recorded; the owner set this directly.

## Consequences

Changing a Full Detail price moves both maintenance prices.
