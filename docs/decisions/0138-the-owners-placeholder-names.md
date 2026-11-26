---
id: 138
title: "The text placeholders take the owner's names, and {date} gives the short month"
summary: "Eight placeholders are renamed ({date}, {time}, {price}, {phone}, {prep}, {staff_name}, {customer_name}, {review}); saved wording is rewritten, old names are refused on save, and {date} reads \"Thursday, Dec 3\"."
date: 2026-11-26
area: texting
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-11-26
supersedes: []
superseded_by: []
related: [app/messaging/templates.py, app/messaging/migrations/0010_rename_placeholders.py, data/message-templates.yaml, docs/reference/text-messages.md, docs/decisions/0133-texting-through-quo.md, docs/decisions/0136-the-reminder-and-the-review-request.md, docs/decisions/0137-vehicle-placeholders.md]
---

# 0138: The text placeholders take the owner's names, and {date} gives the short month

**Status:** accepted · **Date:** 2026-11-26 · **Area:** texting

## Context

The owner edits the text wording in the control app ([decision 0133](0133-texting-through-quo.md)). They chose shorter names for the placeholders, and a shorter date that leaves more room in two text parts.

## Decision

- **The renames:**

  | Old | New |
  | --- | --- |
  | `{day_and_date}` | `{date}` |
  | `{arrival}` | `{time}` |
  | `{total}` | `{price}` |
  | `{business_phone}` | `{phone}` |
  | `{preparation}` | `{prep}` |
  | `{staff_first_name}` | `{staff_name}` |
  | `{first_name}` | `{customer_name}` |
  | `{review_link}` | `{review}` |

  `{service}`, `{street}`, `{make}`, `{model}`, `{vehicle}`, `{eta}` and `{payment_link}` are unchanged.
- **What changes in what they give:** only `{date}`. It is the weekday and the short month, such as "Thursday, Dec 3": Jan, Feb, Mar, Apr, May, Jun, Jul, Aug, Sep, Oct, Nov, Dec, with no period. The names are written out, whatever the server's locale. The long sample details use "Wednesday, Sep 30", so the two-part check counts the new format.
- **Unchanged values:**
  - `{time}` is "8:00 AM".
  - `{price}` is the estimate total with tax, or the amount due in the payment link.
  - `{phone}` is the business number.
  - `{staff_name}` and `{customer_name}` are first names only.
- **`{customer_name}` everywhere.** It is allowed in every text tied to a job, which is all but the reply to HELP. When the customer's record has no first name it is left out, with the space and comma it would leave: "Hi {customer_name}," reads "Hi,", and "Thanks, {customer_name}!" reads "Thanks!".
- **Saved wording.** Migration `messaging/0010` rewrites the wording saved in the database to the new names, and records each change in the template's history as "Placeholders renamed". Texts already queued keep their words. Going back restores the old names.
- **Old names refused.** Saving refuses an old name and names the new one: "{arrival} is now {time}."

## Alternatives considered

- **Accept both names for a while.** Two names for one thing confuse whoever edits the wording next, and the migration leaves no saved wording with the old names, so there is nothing to keep working.
- **The full month.** It is longer by up to six characters, and the owner chose the short one.

## Consequences

- Migration `messaging/0009` reads the starting wording from the data file. It now reads it back in the old names, so it does what it did when it was written.
- The accepted decisions 0133, 0136 and 0137 keep the old names in their text, as written at the time. This record and `text-messages.md` give the current ones.
