---
id: 134
title: "Text wording is checked by parts in the encoding it will use, and curly quotes and dashes are made plain"
summary: "The two-part check counts GSM-7 or UCS-2 parts as the text will be sent; saving makes curly quotes, apostrophes and dashes plain, and keeps an emoji with a warning."
date: 2026-11-25
area: texting
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-11-25
supersedes: []
superseded_by: []
related: [docs/decisions/0133-texting-through-quo.md, docs/reference/text-messages.md, docs/reference/control-app.md, app/messaging/sms.py, app/messaging/templates.py, data/message-templates.yaml]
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

## Alternatives considered

- **Keep the 320-character limit.** Simple, but it lets one curly apostrophe triple the parts and the cost.
- **Refuse every character outside GSM-7.** Safe, but it blocks an emoji the owner picks on purpose. The warning shows its cost instead.
- **Make the whole text plain, emoji included.** An emoji has no plain equivalent, so it can't be converted without changing what the owner wrote.

## Consequences

- Wording typed on a phone saves as plain quotes and dashes, and stays GSM-7.
- Customer details filled in at send time, such as a street name with a curly apostrophe, are not made plain by this check, which uses sample details. They may make a single text UCS-2.
