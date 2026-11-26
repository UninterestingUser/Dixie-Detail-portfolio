---
id: 137
title: "Every text tied to a job may name its vehicle: {make}, {model} and {vehicle}, with fallbacks"
summary: "Texts tied to a job may use {make}, {model} and {vehicle}; a missing part reads \"vehicle\", several vehicles \"vehicles\", and saving warns when {make} and {model} are side by side."
date: 2026-11-26
area: texting
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-11-26
supersedes: []
superseded_by: []
related: [app/messaging/templates.py, data/message-templates.yaml, docs/reference/text-messages.md, docs/decisions/0133-texting-through-quo.md, docs/decisions/0134-text-parts-counted-by-encoding.md]
---

# 0137: Every text tied to a job may name its vehicle: {make}, {model} and {vehicle}, with fallbacks

**Status:** accepted · **Date:** 2026-11-26 · **Area:** texting

## Context

The owner wants to name the vehicle in the automated texts. A customer's vehicle record may lack its year, make or model, and a text must never show a blank or "None".

## Decision

- **Three placeholders,** allowed in every text tied to a job, which is every text but the reply to HELP:
  - `{make}`, such as "Toyota";
  - `{model}`, such as "RAV4";
  - `{vehicle}`, the year, make and model as on the booking, such as "2019 Toyota RAV4".
- **Fallbacks.** `{vehicle}` uses whatever parts are known. An unknown make or model reads "vehicle". A job with no vehicle reads "vehicle" for all three.
- **Several vehicles.** A job with more than one vehicle reads "vehicles" for all three. A job holds one vehicle today, so this only matters if jobs ever hold several.
- **Counted in the length check.** The long sample details include a long vehicle, "2024 Mercedes-Benz Sprinter 2500 High Roof", so the two-part check on save counts it.
- **A warning on save.** Saving warns when `{make}` and `{model}` are side by side, in either order, and suggests `{vehicle}`, which reads better when a part is missing. It is a warning, not a refusal.

## Alternatives considered

- **Leave a missing part empty.** That gives "Your  RAV4" or a sentence with a gap. "vehicle" always reads as words.
- **Refuse `{make} {model}`.** It isn't wrong when both are known, so it is a warning rather than a refusal.

## Consequences

- The details a text is queued with now include the vehicle, so they count toward the duplicate check's fingerprint. Editing the vehicle sends no text by itself.
- Texts built in later steps (On my way, payment link, receipt, updated estimate) must pass the vehicle details when they are built; the booking texts, the reminder and the review request already do.
