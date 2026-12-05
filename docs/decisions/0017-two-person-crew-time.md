---
id: 17
title: "Two people take 60% of the one-person time"
summary: "Matrix hours are one-person hours; a two-person crew takes 60% of them, rounded to 15 minutes; crews are one or two people."
date: 2026-10-07
area: crew
status: superseded
audience: [owner, developer]
visibility: internal
updated: 2026-12-04
supersedes: []
superseded_by: [docs/decisions/0161-monthly-maintenance-hours-and-two-person-crew-factor.md]
related: [docs/reference/pricing.md, data/pricing-rules.yaml]
---

# 0017: Two people take 60% of the one-person time

**Status:** superseded in part by [0161](0161-monthly-maintenance-hours-and-two-person-crew-factor.md): two people take 75% of the one-person service time; one or two people and the 15-minute rounding stand · **Date:** 2026-10-07 · **Area:** crew

## Context

The owner measured how much faster two people finish.

## Decision

Store the 60% factor and 15-minute rounding as rules. Larger crews are not planned.

## Alternatives considered

- None recorded; the owner set this directly.

## Consequences

A 6.5-hour Full Detail becomes 4 hours with two people.
