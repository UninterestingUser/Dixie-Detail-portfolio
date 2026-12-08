---
id: 162
title: "The carrier answers its keywords; the system's replies to HELP and START are switches, off by default"
summary: "Quo confirmed the carrier answers HELP, STOP and START words itself. Only the whole word counts; consent follows it; each goes on Alerts; the system's HELP and START replies are switches, off by default."
date: 2026-12-08
area: texting
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-12-08
supersedes: [docs/decisions/0133-texting-through-quo.md, docs/decisions/0148-notification-settings-and-one-way-to-notify.md]
superseded_by: []
related: [app/messaging/webhooks.py, app/messaging/templates.py, app/messaging/outbox.py, app/messaging/models.py, app/control/action_items.py, app/control/text_views.py, app/messaging/migrations/0016_carrier_keywords.py, app/customers/migrations/0006_consent_source_keyword.py, data/message-templates.yaml, docs/reference/text-messages.md, docs/reference/control-app.md, docs/decisions/0139-reply-stop-to-stop-texts-and-stop-on-needs-you.md]
---

# 0162: The carrier answers its keywords; the system's replies to HELP and START are switches, off by default

**Status:** accepted · **Date:** 2026-12-08 · **Area:** texting

## Context

[Decision 0133](0133-texting-through-quo.md) built the replies on the understanding that Quo answers the opt-out and opt-in words by itself but not HELP, so the system sent its own reply to HELP every time. The Texts screen said "Quo doesn't answer HELP".

Quo support confirmed on 2026-12-08 that the carrier sends its own automated reply, in standard wording that can't be changed, when a customer texts one of these as a single-word reply:

- **Help:** HELP.
- **Opt-out:** STOP, STOPALL, UNSUBSCRIBE, CANCEL, END, QUIT.
- **Opt-in (resubscribe):** START, UNSTOP.

So a customer who texted HELP got two replies, and the opt-out reply can't be customized as the registration answers had hoped.

## Decision

- **The keywords.** A text that is exactly one of these words, in any letter case, with only spaces around it, is a help, opt-out or opt-in keyword. Anything longer, punctuation included ("Stop.", "HELP!", "cancel my appointment"), is an ordinary text, as the carrier treats it. The list is `carrier_keywords` in `data/message-templates.yaml`. YES keeps its own looser rule ([decision 0112](0112-confirming-bookings-from-new-customers.md)).
- **Consent follows the keyword,** so the system's consent always matches what the carrier will deliver. An opt-out keyword records the customer's consent as withdrawn (the follow-up consent too, since the carrier stops everything) and stops texts to the number. An opt-in keyword clears that and records appointment-text consent as given again, for each of the number's customers, including one who had never given it, since the carrier delivers from then on. A follow-up consent comes back only if a keyword withdrew it. Each row has the keyword as its source: source "Text keyword (STOP or START)", wording "Replied STOP".
- **Every keyword goes on Alerts,** under **Messages**, with **Done**, whatever the switches and the SMS setting say: "Customer replied HELP", "Customer replied STOP" and, new, "Customer replied START". CANCEL gets its own item, "Customer texted CANCEL": it says the customer opted out of texts by texting CANCEL and may mean an appointment, and shows their next booked job, so the owner knows to call. Nothing is ever canceled ([decision 0139](0139-reply-stop-to-stop-texts-and-stop-on-needs-you.md)).
- **Two switches.** The system's **Reply to HELP** and a new **Reply to START** (editable wording, no consent needed, goes at once, like the reply to HELP) each have an on/off switch on **Admin, Texts**, beside the wording, kept in `TextSchedule` with its change history. Both are off by default, existing installs included. Off, nothing is sent. On, one reply, sent at once. The screen notes that the carrier already sends its own reply.
- **Never a reply to an opt-out keyword.** Nothing may follow the carrier's opt-out confirmation. There is no switch for it, and the Texts screen says so beside the other two.
- **The registration answers** give the carrier's standard wording for the HELP and opt-out replies.

## Alternatives considered

- **Keep sending the system's reply to HELP.** The customer would get two replies to one word, and the carrier's already covers what a help reply must say.
- **Drop the system's replies altogether.** The owner may still want the business's own words to follow the carrier's; a switch keeps that choice without a pull request.
- **Keep matching a keyword with punctuation ("Stop.").** The carrier doesn't treat that as a keyword, so the system would record an opt-out the carrier never made, and consent would stop matching delivery.
- **Give consent on START only where a keyword withdrew it** (decision 0133). After START the carrier delivers to the number, and a START is the customer's own request for texts; recording it keeps the two in step.

## Consequences

- A customer texting HELP or START gets only the carrier's reply until the owner turns a switch on.
- "Stop." or "HELP!" now goes on **Alerts** as an ordinary reply and changes nothing.
- [Decision 0133](0133-texting-through-quo.md) is superseded in part: Quo answers HELP too, only the whole word counts, START gives appointment-text consent, and the system's reply to HELP is a switch. [Decision 0148](0148-notification-settings-and-one-way-to-notify.md) is superseded in part: a HELP goes on Alerts, and gets the system's reply only with its switch on.
- Migration `messaging/0016` adds the switches, off, and copies in the reply to START's starting wording; `customers/0006` renames the consent source's label.
