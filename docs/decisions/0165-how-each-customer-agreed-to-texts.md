---
id: 165
title: "Text consent records how the customer agreed: in person or on the phone, or by a yes to the question texted by hand"
summary: "A control-app consent records how (in person or on the phone, or replied yes by text), when, a note and who; a YES with no consent confirms nothing and goes on Alerts; a manager can mark an answer recorded by mistake."
date: 2026-12-08
area: texting
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-12-08
supersedes: [docs/decisions/0160-launch-readiness.md]
superseded_by: []
related: [app/control/consent_views.py, app/customers/models.py, app/messaging/webhooks.py, app/control/action_items.py, data/consent-wording.yaml, docs/reference/text-messages.md, docs/reference/control-app.md, docs/decisions/0162-the-carriers-keywords.md]
---

# 0165: Text consent records how the customer agreed: in person or on the phone, or by a yes to the question texted by hand

**Status:** accepted · **Date:** 2026-12-08 · **Area:** texting

## Context

The owner turns on text consent for existing customers from the customer page, which shows the consent question ([decision 0160](0160-launch-readiness.md)). Many of them already text with the owner about appointments but have never heard that question. The owner gets a real yes from each one in person, on the phone, or by pasting the question into the existing text conversation, and the record has to say which. The screen recorded every answer as "Asked on the phone", at the time it was saved, with no note and no name.

A text conversation alone is not consent. There is no "existing customer" or "prior texting" option: every consent recorded in the control app is a yes to the current wording.

## Decision

- **How they agreed is the consent's source.** `Consent.source` holds it; there is no new field. The existing phone source is relabeled "Said yes in person or on the phone". A new source, "Replied yes by text", is a yes to the consent question texted in a conversation. "Text keyword (STOP or START)" stays for the carrier's keywords only, because START gives consent back only after a keyword's no ([decision 0162](0162-the-carriers-keywords.md)). Website answers are "Website checkbox", the old "Website booking form" relabeled.
- **Record text consent** (no longer "by phone") asks "How did they agree?", one of the two, required. It also asks "When they agreed": now by default, earlier if they said it before, never in the future. It takes an optional note, such as "Quo thread". **Copy wording** copies the question word for word, so what is texted is the version recorded. The record keeps the words, their version, the number, when it was recorded, and now who recorded it and when they agreed, separately. A no is recorded the same way and reads "Said no in person or on the phone" or "Replied no by text".
- **Existing answers keep their source.** The control app's earlier answers were all "phone", which now reads "Said yes in person or on the phone", what the screen asked for. Their agreed time is their recorded time. Who recorded them isn't known; the change history never covered consent.
- **The customer page** shows the latest answer's method, when they agreed, the wording version and the note beside the consent status, and each row of the history with who recorded it.
- **A YES from a customer with no text consent confirms no job.** The app never texted them, so their YES most likely answers the question the owner texted by hand. It goes on **Alerts**, under **Messages**, as "Replied YES, no text consent on file", for everyone, with a push. Its button, **Record consent**, opens Record text consent with "Replied yes by text" and the reply's time filled in. The owner still presses Save, which takes the alert off. This applies when none of the number's customers has appointment-text consent. A number on no customer's record, and a customer with consent, are handled as before.
- **Recorded by mistake.** A manager can cancel the latest answer recorded in the control app, entered wrongly, with a required reason. It adds a row with granted no, the source "Recorded by mistake", the reason and their name; nothing is deleted. The customer page then says "No answer recorded", not "Their latest answer is no", and so does Need text consent. START never gives consent back from it. Website, keyword and imported answers can't be marked.
- STOP and START are otherwise unchanged.

## Consequences

- The next carrier registration describes this opt-in for existing customers: asked in person, by phone, or by text in an existing conversation, with the same wording, and recorded with the method and time ([text-messages.md](../reference/text-messages.md#quo-registration-answers)).
- The texted question has no "Dixie Detail:" prefix and no "Reply YES" line, because it is the recorded wording word for word. It goes in a conversation the customer already has with the business number. A change to it is a new `phone_question` version.
- A customer who earlier agreed on the website and was then wrongly recorded again in the control app loses consent when the second answer is marked a mistake. Record their answer again.

## Supersedes

[Decision 0160](0160-launch-readiness.md), in part: its consent by phone, recorded as "Asked on the phone" at the time of saving.
