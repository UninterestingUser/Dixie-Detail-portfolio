---
id: 147
title: "Stripe API version 2025-08-27.basil, to match the live webhook"
summary: "The server pins Stripe API version 2025-08-27.basil, the live webhook's version, since the Dashboard no longer offers 2025-03-31.basil; later basil versions only add fields."
date: 2026-12-01
area: payments
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-12-01
supersedes: []
superseded_by: []
related: [app/billing/stripe.py, app/billing/webhooks.py, app/billing/payments.py, docs/operations/setting-up-stripe.md, docs/reference/public-api.md, docs/decisions/0144-recording-payments-and-stripe-pay-links.md]
---

# 0147: Stripe API version 2025-08-27.basil, to match the live webhook

**Status:** accepted · **Date:** 2026-12-01 · **Area:** payments

## Context

[Decision 0144](0144-recording-payments-and-stripe-pay-links.md) built payments against Stripe API version `2025-03-31.basil`: the server sent it as `Stripe-Version` on every call, and the webhook endpoint was to be created with it. When the owner created the live endpoint, Stripe's Dashboard no longer offered `2025-03-31.basil` for a new event destination, so it was created with `2025-08-27.basil`, the newest version of the same major release. The server's calls and the webhook's payloads should be read under one version.

The server calls Stripe's REST API directly with Python's standard library. There is no Stripe SDK to pin.

## Decision

The server pins `2025-08-27.basil` (`API_VERSION` in `app/billing/stripe.py`), the same version as the webhook endpoint.

Stripe's basil changelog says the versions after `2025-03-31.basil` add features only, and each of `2025-04-30`, `2025-05-28`, `2025-06-30`, `2025-07-30` and `2025-08-27.basil` lists no breaking change. The entries that touch what the server uses only add fields: `context` on events, `pending_reason` on refunds, `balance_type` on balance transactions, and `transaction_id` under a charge's `payment_method_details` for Cash App and some other methods. None changes what the server sends to make a Checkout session, or what it reads: an event's `id`, `type` and `data.object`; a Checkout session's `id`, `url`, `payment_status`, `payment_intent` and `metadata`; a PaymentIntent's expanded `latest_charge`; a charge's amount, time, balance transaction and card or wallet details; a balance transaction's `fee` and `net`; or a refund's `status`, `charge`, `amount`, `created` and `reason`. The signature check is not versioned. One entry includes Brazil's IOF tax in Pix amounts; the server charges only in US dollars and offers no Pix.

## Alternatives considered

- **Keep the server on `2025-03-31.basil`.** Calls and webhook payloads would be read under two versions. They are the same for what the server reads today, but a later field would differ between a fetched object and one in an event.
- **Move to the newest Stripe version.** That is a later major release with breaking changes, and needs its own review of every field the server reads.

## Consequences

A new endpoint, or a replaced one, is created with `2025-08-27.basil` ([setting-up-stripe.md](../operations/setting-up-stripe.md)). Moving to another version means changing `API_VERSION` and the endpoint's version together, after checking the changelog for every field above.
