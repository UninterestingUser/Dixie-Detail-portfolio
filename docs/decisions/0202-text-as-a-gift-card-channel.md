---
id: 202
title: "Text is a gift card sale's channel"
summary: "The Channel of a gift card sale can be Text, listed after Phone and before Email."
date: 2026-12-30
area: payments
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-30
supersedes: []
superseded_by: []
tags: [gift-cards, control-app]
related: [app/billing/models.py, docs/guides/selling-and-using-gift-cards.md, docs/reference/payments.md, docs/decisions/0200-a-gift-cards-buyer-is-optional.md]
---

# 0202: Text is a gift card sale's channel

**Status:** accepted · **Date:** 2026-12-30 · **Area:** payments

## Context

A gift card sale keeps the channel it came by: Phone, Email, In person or Other. A sale arranged by text had to go under Other, with the word typed.

## Decision

- **Text is a choice of its own,** after Phone and before Email.

**What it amends:**

| Decision | What changes | What stands |
| --- | --- | --- |
| [0200](0200-a-gift-cards-buyer-is-optional.md) | The channels also include Text | The rest |

## Alternatives considered

- **Keep typing it under Other.** The same channel would end up spelled several ways.

## Consequences

- Cards already sold keep the channel they have.
- Picking Text records where the sale happened. It is not consent to texts.
