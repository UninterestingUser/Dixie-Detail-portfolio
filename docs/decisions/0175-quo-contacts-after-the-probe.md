---
id: 175
title: "Quo contacts after the probe and the first dry run"
summary: "Addresses go as type address, values are capped, writes stop after 3 server errors, search replaces the list, records with no number aren't sent, and a second contact on the customer's number is named on their contact."
date: 2026-12-17
area: integrations
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-12-17
supersedes: []
superseded_by: []
related: [docs/decisions/0174-customer-contacts-in-quo.md, docs/reference/customer-contacts-in-quo.md, docs/reference/control-app.md, docs/architecture/data-model.md, app/contacts/content.py, app/contacts/quo_target.py, app/contacts/sync.py, app/contacts/migrations/0003_probe_findings.py]
---

# 0175: Quo contacts after the probe and the first dry run

**Status:** accepted · **Date:** 2026-12-17 · **Area:** integrations

## Context

[Decision 0174](0174-customer-contacts-in-quo.md) built the push of customer contacts to Quo from Quo's 2026-03-30 API reference, which left some questions open. The probe (`sync_quo_contacts --probe`) answered them on the production host on 2026-12-17:

- Quo takes a property of type `address` whose value is the address on one line, and refuses one in parts (an object) with 400.
- A second create with the same source and externalId is refused with 409.
- Search finds a contact by externalId, number or email.
- A value too long, a 201-character `sourceUrl` or a 300-character role, is answered with 500, not 400.
- The contact list, `GET /contacts`, answers 500.
- A new contact is shared with the key's user and with the organization.

The texts' client treats a 500 as "may have gone", to be tried again. For a contact write that is wrong when the 500 means Quo won't take the value: the worker would try it every 6 hours for good.

The first dry run the same day, with no contacts in Quo, listed two customers both to create and under the matches that would go to **Alerts**. Each has a second contact, with another name, on the customer's own number, which counted as two records sharing a number. The report didn't say what each match was, and had no lines for second contacts. Records with no number were sent without one.

## Decision

1. **Addresses as an address.** Every address goes as a property of type `address`, on one line. The fallback to text labeled Address, and the remembered address type, are dropped.
2. **Nothing Quo will refuse.** Lengths are checked before sending. The first name, last name, company and role are cut to at most 100 characters at the end of a word, ending with "…". A `sourceUrl` longer than 200 characters is left out, and the reason is kept on the contact and shown on **Admin, Contacts in Quo**.
3. **Giving up on server errors.** A create, change or delete of a contact or a property that Quo answers with 5xx is tried 3 times, 8 hours apart. Then the contact is marked Failed with Quo's reason and "Given up after 3 tries", and one **System** item, "Contacts not sent to Quo", goes on **Alerts** for all such contacts. It is tried again when the customer changes, or when a manager taps **Try again** on **Admin, Contacts in Quo**. The nightly repair leaves those tries spread over the day. Repeating a create is safe because of the 409.
4. **Search only.** A contact is found by `GET /contacts/search`, by externalId, number or email. Nothing uses the contact list: not the push, the nightly repair, the dry run or the probe.
5. **No number, not sent.** A customer or second contact with no phone number gets no Quo contact; the customer page says "No number — not in Quo." Entering a number sends them.
6. **A second contact on the customer's own number is no collision.** It gets no Quo contact of its own and nothing goes on **Alerts**; the customer's Quo contact names them in a text property labeled "Also on this number", such as "Jane Smith (wife)". A second contact with a different number still gets their own contact, and two different customers on one number still go to **Alerts**.
7. **A dry run that says what each match is.** Customers and second contacts are reported alike: to create, to update, to remove, matches, and left out for having no number. Each match line names the record, what it matched (a Quo contact's ID and name, or another record here) and on what (number or email). A record with a match waiting is never counted to create; the push holds it back. A Quo contact the system made, by its source or, once deleted, by its remembered ID, is never a match.

## Alternatives considered

- **Keep trying a 500 forever, as the texts do.** A value Quo won't take would be sent every 6 hours without end, and the owner would see only a quiet "Failed". Rejected.
- **Give up at the first 500.** A real outage at Quo would mark many contacts Failed at once. Rejected: three tries over a day ride out an outage.
- **Cut long names without marking the cut.** The owner couldn't tell from the phone that a name is shortened. Rejected: "…" says so.
- **Keep the probe's list of contacts by source.** It used the list, which answers 500. Removed.
- **Send a record with no number anyway.** A contact with no number never shows on a call or text, which is the point of the push, and it can only collide by email. Rejected.
- **Ask the owner about a second contact on the customer's number.** Every such household would land on **Alerts** to say what is already on the record. Rejected: the customer's contact names them.

## Consequences

- This replaces the consequence in decision 0174 that addresses go as text unless Quo takes an address property, and narrows its "second contacts are their own contacts" to second contacts with a number of their own. The rest of decision 0174 stands.
- Customers like those two go to Quo as one contact each, naming their second contact, with nothing on **Alerts**.
- The dry run prints the name of a matching Quo contact, as Quo has it, beside its ID.
- A customer with a name, company or role over 100 characters shows shortened in Quo, with "…".
- A contact Quo keeps answering 500 waits on **Alerts** for the owner instead of being retried for good.
