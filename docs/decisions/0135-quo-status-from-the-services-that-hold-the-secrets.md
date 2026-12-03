---
id: 135
title: "The Texts screen shows the Quo status recorded by the services that hold the Quo secrets"
summary: "The worker records every 15 minutes whether the Quo key works, the public service whether each webhook verified; the control app, holding neither secret, shows them and lists a stale one on needs you."
date: 2026-11-26
area: texting
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-11-26
supersedes: []
superseded_by: []
related: [app/messaging/status.py, app/messaging/models.py, app/control/text_views.py, app/control/action_items.py, app/calendars/management/commands/calendar_worker.py, app/publicapi/views.py, compose.yaml, docs/decisions/0133-texting-through-quo.md, docs/operations/texting-through-quo.md, docs/reference/control-app.md, docs/reference/text-messages.md]
---

# 0135: The Texts screen shows the Quo status recorded by the services that hold the Quo secrets

**Status:** accepted · **Date:** 2026-11-26 · **Area:** texting

## Context

[Decision 0133](0133-texting-through-quo.md) gives `QUO_API_KEY` only to the calendar worker and `QUO_WEBHOOK_SECRET` only to the public service, so the control app holds neither. The Texts screen, though, judged "Sending" and the webhook by looking for those settings in the control app, so it could never say "Ready" in production. And having a secret proves little: a key can be revoked and a webhook can stop arriving.

## Decision

- **The services that hold the secrets record what they see,** in one row (`QuoStatus`), each updating only its own fields.
  - **Sending.** The calendar worker, as it starts and every 15 minutes, records whether it has the key, then looks up `QUO_FROM_NUMBER` in Quo (`GET /phone-numbers`, a read that sends nothing and isn't cached), and records the result, the time, and when it last worked.
  - **The webhook.** The public service records, for each delivery it receives, whether the signature verified and when, and for a failure the signature check's own words, such as "signature doesn't match". Never the body.
- **Nothing recorded is secret or personal:** only times, yes or no, Quo's HTTP status and short title, or the check's words. Never a secret or part of one, a phone number or a text's words. An error that repeated the key would have it replaced.
- **The Texts screen reads the row.**
  - Sending shows "Ready (checked 9:15 AM)" when the last check passed within 30 minutes. Otherwise it shows the error, or "No check since …" when the worker has stopped checking, and when sending was last seen working.
  - The webhook shows "Last verified 9:12 AM", "None received yet", or "The last one failed its signature check (…)" when the latest delivery failed, with when one last verified.
- **A stale reading goes on "needs you",** like a stuck text, linking to the Texts screen.
  - "Texts can't be sent" is listed when sending hasn't been checked for 30 minutes, or when Quo refused or couldn't be reached with a key the worker has. A worker that is running but has no key yet isn't listed: that is setup not yet done, and the Texts screen says so.
  - "No delivery updates from Quo" is listed when a text was sent more than 30 minutes ago and no verified webhook delivery has come since. Quo reports every sent text's delivery, so a verified delivery should follow every send. The item clears when the next one verifies.
- **Tested:** the control app's code never reads either secret, and the production settings loaded with each `compose.yaml` service's own environment and secret files give the key only to the calendar worker and the webhook secret only to the public service.

## Alternatives considered

- **Give the control app the secrets** to check them itself. That is what decision 0133 kept apart: the control app only queues texts.
- **Check by sending a text.** It proves more but costs a text, and needs a number to send to. Reading the from number proves the key and the number and sends nothing.
- **Count no webhook for a while as stale.** Webhooks come only when texts are sent or received, so a quiet week would look broken. A sent text that got no verified delivery since is the real sign.
- **List a failed signature on "needs you".** Anyone can post to the public webhook address, so a stranger's request would list it. It shows on the Texts screen instead, and a real problem also shows as "No delivery updates from Quo".

## Consequences

- The worker makes one extra read call to Quo every 15 minutes, far under the rate limit.
- Each webhook delivery writes one small update, including a refused one; refused ones are rate-limited like the rest of the API.
- Until the owner finishes the Quo setup, the Texts screen shows "No Quo key" and "None received yet", and "needs you" stays quiet unless the worker stops.
- `tools/run-tests.sh` now gives the test container `compose.yaml`, read-only, for the test that checks each service's secrets.
