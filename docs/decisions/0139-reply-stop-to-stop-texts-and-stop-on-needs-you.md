---
id: 139
title: "The opt-out line is \"Reply STOP to stop texts.\", and a STOP goes on needs you"
summary: "The required STOP line becomes \"Reply STOP to stop texts.\", with saved wording migrated; a STOP reply also goes on needs you with the next appointment, since it may mean cancel, and nothing is canceled."
date: 2026-11-26
area: texting
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-11-26
supersedes: []
superseded_by: []
related: [app/messaging/templates.py, app/messaging/webhooks.py, app/control/action_items.py, app/messaging/migrations/0011_stop_texts_line.py, data/message-templates.yaml, docs/reference/text-messages.md, docs/reference/control-app.md, docs/decisions/0133-texting-through-quo.md]
---

# 0139: The opt-out line is "Reply STOP to stop texts.", and a STOP goes on needs you

**Status:** accepted · **Date:** 2026-11-26 · **Area:** texting

## Context

The confirmation request, booking confirmation and reminder must end with an opt-out line ([decision 0133](0133-texting-through-quo.md)). The owner prefers words a customer reads as plainly as possible. And a customer who replies STOP to a reminder may mean "cancel my appointment" rather than "stop texting me". Until now the system only recorded the opt-out, so the job could go ahead with nobody noticing.

## Decision

- **The line.** The required line is "Reply STOP to stop texts.". It applies to the `stop_line` rule, the starting wording and the save check.
- **Saved wording.** Migration `messaging/0011` rewrites the wording saved for those three texts, and records each change in the template's history. Texts already queued keep their words. Going back restores the old line.
- **The old line is refused on save,** with both lines named.
- **What stays as written:** the reply to HELP keeps the Text Message Terms' own words, and the website's consent text keeps its published wording ("Reply STOP to opt out or HELP for help"). Neither has the `stop_line` rule.
- **STOP on "needs you."** A STOP, or another opt-out word, goes on "needs you" as "Customer replied STOP". It shows the customer, the word, their next booked appointment (or "no appointment booked"), **Open in Quo** and **Done**. It links to that appointment, or to the customer.
- **Nothing is canceled.** The system still treats the reply only as a text opt-out: consent is withdrawn and texts to the number stop. It cancels nothing; the owner calls if the customer may have meant to cancel.

## Alternatives considered

- **Cancel the next appointment on STOP.** STOP is the carriers' opt-out word. Most customers who send it mean only "no more texts", and canceling a job is a decision for the owner.
- **Answer STOP with a question.** Quo already answers STOP, and after a STOP nothing more may be sent.

## Consequences

- The three texts are 3 characters longer; every starting wording still fits in two parts with long details.
- The registration sample messages carry the new line, so they match what is sent.
- A push notification for this item comes with the control app's push notifications, a later step of Phase 4; until then it shows on "needs you".
