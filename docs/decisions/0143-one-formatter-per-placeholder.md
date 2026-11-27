---
id: 143
title: "One formatter per text placeholder, shared by sending, the preview and the two-part check"
summary: "Each placeholder has one formatter used by real texts, the preview and the two-part check. Typed names and streets are recased only when all lowercase or all capitals."
date: 2026-11-27
area: texting
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-11-27
supersedes: []
superseded_by: []
related: [app/messaging/placeholders.py, app/messaging/templates.py, app/appointments/day_of.py, app/messaging/scheduled.py, app/messaging/test_placeholders.py, docs/reference/text-messages.md, docs/decisions/0134-text-parts-counted-by-encoding.md, docs/decisions/0137-vehicle-placeholders.md, docs/decisions/0138-the-owners-placeholder-names.md, docs/decisions/0141-the-day-of-a-job.md]
---

# 0143: One formatter per text placeholder, shared by sending, the preview and the two-part check

**Status:** accepted · **Date:** 2026-11-27 · **Area:** texting

## Context

The Text wording preview and the two-part check ([decision 0134](0134-text-parts-counted-by-encoding.md)) used a fixed set of already formatted sample strings, while real texts were formatted in several places. The two could drift apart. The sample's `{eta}` read "8:25 AM", while On my way sends "8:05". Names and streets were sent exactly as typed, so a customer who typed in capitals got "Hi PAT,".

## Decision

- **One formatter per placeholder,** in `app/messaging/placeholders.py`. Real texts (booking texts, the reminder, the review request, On my way, the reply to HELP), the preview and the two-part check all use them. The formats are:
  - `{eta}`: "8:05", rounded up to 5 minutes, no AM or PM.
  - `{time}`: "8:00 AM".
  - `{date}`: "Thursday, Dec 3".
  - `{price}`: "$250.00", always with cents.
  - `{phone}`: "(423) 380-9120".
  - `{service}`: the job's main services only, never add-ons. Two are joined with " + ", as in "Full Detail + 1-Step Paint Correction".
- **Typed values are recased only when the whole value is lowercase or all capitals.** This covers `{customer_name}`, `{staff_name}` and a typed `{street}`. Such a value is title cased, and a street's short words keep their usual form ("St", "Rd", "NE", "PO"). Any other value is left exactly as entered, so "DeShawn" stays "DeShawn".
- **Never recased:** a street from a Google place (the address has a Google place ID), and the catalog's make and model names.
- **The sample is a job's raw facts, put through the same formatters.** They are realistic worst cases:
  - a long street;
  - the longest main service in `data/services.yaml`;
  - a long vehicle name;
  - the longest weekday;
  - a two-digit hour;
  - a four-digit price;
  - a payment link as long as a Stripe payment link.
- **A test books and sends that sample job for real,** through a fake Quo, and checks the sent text against the preview: the booking confirmation, change notice, confirmation request and On my way.

## Alternatives considered

- **Always title casing typed values.** It would break names like "DeShawn" and "McKenzie" that the customer typed correctly.
- **Recasing Google's streets too.** Google's formatting is already right, and recasing could undo it.
- **Keeping the formatted sample strings and testing them against the formatters.** That catches drift but still keeps two copies of each format.

## Consequences

- The sample is longer than before, so the two-part check is stricter. All the starting wording still fits in two parts.
- A job with two main services now names both in every text. The push notifications name both too, since they use the same `{service}` formatter.
- A new placeholder needs its formatter in `placeholders.py`, a row in the table in [text-messages.md](../reference/text-messages.md), and a value in the sample.
