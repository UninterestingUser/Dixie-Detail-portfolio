---
id: 151
title: "The business number is ported to Quo before the re-registration"
summary: "The owner ported (423) 380-9120 to Quo before the launch instead of after registration; the carrier registration is still redone at the launch, and texts stay in test mode until it is approved."
date: 2026-12-03
area: texting
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-12-03
supersedes: [docs/decisions/0026-carrier-registration-timing.md]
superseded_by: []
related: [docs/reference/text-messages.md, docs/operations/texting-through-quo.md, docs/architecture/integrations.md, data/integrations.yaml, docs/decisions/0007-quo-phone-and-texts.md, docs/decisions/0133-texting-through-quo.md]
---

# 0151: The business number is ported to Quo before the re-registration

**Status:** accepted · **Date:** 2026-12-03 · **Area:** texting

## Context

[Decision 0026](0026-carrier-registration-timing.md) kept the business number (423) 380-9120 with its old VoIP provider until carrier registration was approved, because Quo blocks texts from unregistered numbers. Phase 4 was built and tested on a new Quo number. Quo said on 2026-11-25 that an approved registration can't be edited, so it is removed and submitted again at the launch, the day the new site is live.

## Decision

The business number is ported to Quo now, before the launch. The owner confirmed the port on 2026-12-03. The rest of 0026 stands as already planned: the registration is redone at the launch, and `TEXTS_MODE` goes to `live` only after the new one is approved.

## Alternatives considered

- **Port after the re-registration is approved,** as 0026 planned. Calls and the owner's own texts would have stayed split between two providers until then.

## Consequences

- Calls, the owner's texts and the automated texts come from one number in one app.
- `QUO_FROM_NUMBER` is the business number. The control app's text buttons fill it in as Quo's "from" ([decision 0149](0149-call-and-text-buttons-open-quo.md)).
- Automated texts still go only to the test numbers until the re-registration is approved.
