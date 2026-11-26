---
id: 134
title: "Text wording is checked by parts in the encoding it will use, and curly quotes and dashes are made plain"
summary: "Wording is checked by GSM-7 or UCS-2 parts; curly quotes and dashes are made plain on save and in every queued text, whose parts and encoding are recorded."
date: 2026-11-25
area: texting
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-11-25
supersedes: []
superseded_by: []
related: [app/messaging/outbox.py, docs/decisions/0133-texting-through-quo.md, docs/reference/text-messages.md, docs/reference/control-app.md, app/messaging/sms.py, app/messaging/templates.py, data/message-templates.yaml]
---

# 0134: Text wording is checked by parts in the encoding it will use, and curly quotes and dashes are made plain

**Status:** accepted · **Date:** 2026-11-25 · **Area:** texting

## Context

[Decision 0133](0133-texting-through-quo.md) has the control app refuse text wording longer than 320 characters with long sample details, meant as two text parts. That holds only for GSM-7, the standard text alphabet. One character outside it, such as a curly apostrophe that a phone or word processor types for "we're", sends the whole text as UCS-2, at about 67 characters a part instead of 153. So a 320-character text with one curly apostrophe is five parts, each charged, and the check passed it. This replaces 0133's 320-character rule; the rest of 0133 stands.

## Decision

- **Parts, by encoding** (`messaging.sms`, after 3GPP TS 23.038). A text that is all GSM-7 is 160 characters in one part, or 153 a part when split. The extension characters ^ { } \ [ ] ~ | and the euro sign take two places each. Any other character makes the whole text UCS-2: 70 UTF-16 units in one part, or 67 a part, an emoji taking two. A two-place character is never split between parts. Wording is refused when its preview with long sample details is more than two parts.
- **Curly quotes, apostrophes and dashes made plain on save.** ‘ ’ and similar become ', “ ” become ", and en, em and other dashes become -, before the checks, so the parts are counted as the text will be sent. The preview lists each change, and the confirmation after saving says what was made plain.
- **Other characters outside GSM-7 are kept,** such as an emoji, with a warning that the text is sent as UCS-2 and its part count. They are refused only when they push it past two parts.
- **The edit screens show each text's parts and encoding** with long details.
- **Every text is made plain again just before it is queued.** Curly quotes, apostrophes and dashes in the whole message, the wording and the details filled in (a street name from Google, a service name), become plain, the same way as on save. Letters never change: accented letters in GSM-7, such as é and ñ, stay, and a name with characters outside GSM-7, such as Ł, stays as written and the text goes as UCS-2. Resend makes the words plain the same way.
- **Each outgoing text records its parts and encoding** (`Message.parts`, `Message.encoding`), and a job's text list shows them, marked when a text is UCS-2 or more than two parts, so a costly text is visible.
- **A real text is never blocked or shortened at send time for its length.** The two-part limit applies only to wording, with sample details; a long street or name sends the whole text, in as many parts as it takes.

## Alternatives considered

- **Keep the 320-character limit.** Simple, but it lets one curly apostrophe triple the parts and the cost.
- **Refuse every character outside GSM-7.** Safe, but it blocks an emoji the owner picks on purpose. The warning shows its cost instead.
- **Make the whole text plain, emoji included.** An emoji has no plain equivalent, so it can't be converted without changing what the owner wrote.
- **Turn letters outside GSM-7 into their nearest GSM-7 letters** (Ł to L). Cheaper, but it misspells a customer's name or street.
- **Shorten or refuse a text that comes out long at send time.** A confirmation that is cut or never sent costs more than an extra part.

## Consequences

- Wording typed on a phone saves as plain quotes and dashes, and stays GSM-7.
- A street name with a curly apostrophe no longer makes a text UCS-2. A name with letters outside GSM-7 still does, by design: it is the customer's name or street as written, and the text list shows the cost.
- Texts queued before this have no part count recorded.
