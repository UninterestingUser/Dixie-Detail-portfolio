---
id: 133
title: "Texts go through an outbox the calendar worker sends through Quo, behind a mode switch, consent, STOP and quiet hours"
summary: "Each text is queued and sent by the calendar worker through Quo after the mode, STOP, consent, duplicate and quiet-hours checks; a signed webhook brings replies; the owner edits the wording."
date: 2026-11-25
area: texting
status: superseded
audience: [owner, developer]
visibility: internal
updated: 2026-12-08
supersedes: []
superseded_by: [docs/decisions/0162-the-carriers-keywords.md]
related: [app/messaging/templates.py, app/control/text_views.py, docs/reference/text-messages.md, docs/reference/public-api.md, docs/reference/control-app.md, data/message-templates.yaml, data/configuration.yaml, app/messaging/outbox.py, app/messaging/quo.py, app/messaging/webhooks.py, app/messaging/booking_texts.py, docs/operations/texting-through-quo.md, docs/decisions/0112-confirming-bookings-from-new-customers.md, docs/decisions/0108-one-text-consent.md, docs/decisions/0007-quo-phone-and-texts.md, docs/decisions/0098-calendar-sync-queue-and-worker.md]
---

# 0133: Texts go through an outbox the calendar worker sends through Quo, behind a mode switch, consent, STOP and quiet hours

**Status:** superseded in part by [0162](0162-the-carriers-keywords.md): the carrier answers HELP too; only the whole word is a keyword; START records appointment-text consent; the system's reply to HELP is a switch, off by default; the rest stands · **Date:** 2026-11-25 · **Area:** texting

## Context

Phase 4, Step 1 builds the automated texts: the Quo client, the outbox, consent and STOP, and the booking texts, including the confirmation request that review finding H1 led to ([decision 0112](0112-confirming-bookings-from-new-customers.md)). Carrier registration isn't approved yet, so nothing may reach a real customer until the owner says so. A text sent twice, at night, or to someone who said STOP is a real harm to a small business's reputation and to its registration.

Quo's current API (version 2026-03-30, read 2026-11-25) differs from the older OpenPhone API in three ways that shaped the design. A send names the business number by its Quo ID (`PN…`), not its digits. Sends have no idempotency key. And webhooks are signed the Standard Webhooks way: `webhook-id`, `webhook-timestamp` and `webhook-signature` headers, HMAC-SHA256 over "id.timestamp.body" with a `whsec_` secret. Quo answers STOP, STOPALL, UNSUBSCRIBE, CANCEL, END, QUIT, START and UNSTOP by itself, but not HELP, and its opt-outs cover every number on the account.

## Decision

- **An outbox.** Every outgoing text is a `Message` (queued, sent, delivered, failed, or not sent, with the reason, Quo's message ID and the times), written in the same transaction as the booking, change or cancellation that causes it. The calendar worker sends the due ones every few seconds ([decision 0098](0098-calendar-sync-queue-and-worker.md)), whether or not the calendars are connected. Bodies are customer data: kept in the database and shown in the control app, never logged and never in the repository.
- **Never sent twice.** Quo has no idempotency key, so each text has its own key, the worker sends only a text it holds in the queued state, it records the attempt before calling Quo, and after a timeout or server error it asks Quo (`GET /messages`, same number, same words, since the attempt) whether the text went before trying again. A 429 is retried twice at once (1 and 2 seconds); anything longer waits in the outbox, 30 seconds doubling to 15 minutes, for 8 tries, then fails with a note to check Quo.
- **The checks, in order, each recorded as the reason when it stops a text:** `TEXTS_MODE` (off, test or live; test, the default, sends only to `TEST_PHONE_NUMBERS`); the number hasn't replied STOP; appointment-text consent recorded and not withdrawn (a reply to the customer's own HELP needs none); the text is still wanted (a confirmation request only while its job is unconfirmed, a booking text only while its job is booked and ahead); no duplicate (the same kind for the same job with the same details goes once); and quiet hours, 8 PM to 8 AM Eastern (`TEXTS_QUIET_START`, `TEXTS_QUIET_END`): a text the system sends by itself waits until they end, and one someone taps for (On my way, payment link, receipt, Resend) or the HELP reply goes at once.
- **Settings in `.env`, secrets in Bitwarden.** `TEXTS_MODE`, the quiet hours and `QUO_FROM_NUMBER` are `.env` settings, shown on the control app's Texts screen and changed on the server, so switching to live is a deliberate step. `QUO_API_KEY` is mounted only in the calendar worker, which sends; `QUO_WEBHOOK_SECRET` only in the public service, which takes the webhook. The control app only queues texts and holds neither.
- **The webhook,** `POST /api/public/v1/webhooks/quo`: refused without a valid signature (5 minutes' tolerance) or without the secret; rate-limited like the rest of the API; no Turnstile and no CORS; still open in requests mode. Each delivery is handled once, by its `webhook-id`. Delivery updates set a text's status. Replies: the single opt-out words withdraw every consent of the number's customers, as rows of the consent history (source "text reply", with the word), and stop texts to the number; START or UNSTOP clears that and restores only consent a text reply withdrew; HELP gets the Text Message Terms' help text; YES, Y or CONFIRM confirms the number's soonest unconfirmed job and queues its booking confirmation; anything else, a YES with nothing to confirm included, goes on "needs you" as "Customer replied" with a link to the conversation in Quo, and the system never answers it.
- **H1, the confirmation request.** It is now sent. When it can't go (the mode, STOP, consent, or Quo refusing it) or Quo reports it undelivered, the job's reason changes to "Call to confirm", so it goes on "needs you" at once with the call links and **Mark confirmed**.
- **The booking texts:** the booking confirmation (service, day and date, arrival time, the street only, and the estimate total with tax) for a known customer's website booking, after a new customer's YES, and for every booking made in the control app, one per series; a change notice when a booked job's date, time, services or address change in the control app, unless "Don't text the customer about this change" is ticked; a cancellation notice for "Customer canceled" and "Dixie Detail canceled", one for a series canceled with its later visits; nothing for "Created by mistake", which also stops the job's queued texts.
- **The wording is the owner's, in the control app; the rules stay in code.** Each text's wording is a field on **Account, Texts, Text wording**, kept in `MessageTemplate` with its change history, and only a manager saves it. The rules the wording can't change are in `data/message-templates.yaml`, changed only by a pull request: the consent it needs, whether it waits out quiet hours, the placeholders it may use, and whether it must keep "Reply STOP to opt out." (the confirmation request, booking confirmation and reminder). Saving refuses wording that doesn't start with "Dixie Detail:", drops a required STOP line, uses a placeholder it may not or a stray brace, or runs past 320 characters (two text parts) with long sample details, and the screen previews it with those details first. A migration copied the file's wording in to start; a template with no saved wording uses the file's. A text keeps the words it was queued with, so an edit changes only texts queued after it. The edit screens remind the owner that the carrier registration quotes these texts as samples.
- **In the control app:** each job lists its texts with their status and Resend for one that failed or wasn't sent; each customer shows their consent, its history and their texts; the Texts screen shows the mode, quiet hours and from number; a banner shows on every screen while the mode isn't live; a text still queued 30 minutes after it was due (quiet hours not counted) goes on "needs you".

## Alternatives considered

- **Send from the web request.** A slow or down Quo would slow or fail the booking, and a retry could double-send. The outbox keeps the booking fast and every attempt visible.
- **A worker of its own for texts.** Another container to run, monitor and hold during a move. The calendar worker already runs a PostgreSQL queue, is held with the tunnel on a host that isn't production yet, and needs the internet.
- **Retry after any error.** Without an idempotency key, a server error may hide a sent text. Asking Quo first costs one call and never doubles a text.
- **The mode as a control-app setting.** Easier to flip, and easier to flip by mistake. Going live is a one-time step after registration, so it is a server setting, with the banner as the reminder.
- **Wording only in a data file,** changed by pull request. Reviewed and tested, but the owner asked to change wording without a code change; the checks on saving keep the same guarantees the tests gave.
- **Every template setting editable,** consent and quiet hours included. Those are compliance rules, not wording, so they stay in the reviewed file.
- **Answer STOP and START ourselves.** Quo already answers them, and a second confirmation would be a second text.
- **An arrival window in the booking confirmation.** There is none in the scheduling rules: the customer picks an arrival time (decision 0020), so the text gives that time.

## Consequences

- Nothing reaches a customer until the owner sets `TEXTS_MODE=live`. In test mode a new customer's confirmation request isn't sent, so their job goes straight to "Call to confirm".
- The website's "Check your phone. We've texted you" message is true only in live mode; the site isn't public before then.
- The calendar worker now also sends texts, so a stopped worker stops texts too; the 30-minute "needs you" item shows it.
- A YES that comes during quiet hours confirms the job at once; its booking confirmation waits until 8 AM.
- Webhook deliveries already handled are kept 7 days (`clean_public_api`).
- The registration samples for On my way, payment link and review request lose their STOP line; the confirmation request, booking confirmation and reminder keep it.
- The wording sent can drift from the registration samples once the owner edits it. Settle the wording before registering, and keep later edits close in meaning.
- The wording now lives in the database, so it is in the backups and restored with them; the file holds only the starting wording.
