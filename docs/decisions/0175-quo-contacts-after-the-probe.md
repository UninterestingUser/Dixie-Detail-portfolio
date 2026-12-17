---
id: 175
title: "Quo contacts after the probe: addresses as an address, nothing too long, and giving up on server errors"
summary: "After the probe: addresses go as type address on one line, values are capped before sending, contact writes stop after 3 server errors over a day, and contacts are found only by search."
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

# 0175: Quo contacts after the probe: addresses as an address, nothing too long, and giving up on server errors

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

## Decision

1. **Addresses as an address.** Every address goes as a property of type `address`, on one line. The fallback to text labeled Address, and the remembered address type, are dropped.
2. **Nothing Quo will refuse.** Lengths are checked before sending. The first name, last name, company and role are cut to at most 100 characters at the end of a word, ending with "…". A `sourceUrl` longer than 200 characters is left out, and the reason is kept on the contact and shown on **Admin, Contacts in Quo**.
3. **Giving up on server errors.** A create, change or delete of a contact or a property that Quo answers with 5xx is tried 3 times, 8 hours apart. Then the contact is marked Failed with Quo's reason and "Given up after 3 tries", and one **System** item, "Contacts not sent to Quo", goes on **Alerts** for all such contacts. It is tried again when the customer changes, or when a manager taps **Try again** on **Admin, Contacts in Quo**. The nightly repair leaves those tries spread over the day. Repeating a create is safe because of the 409.
4. **Search only.** A contact is found by `GET /contacts/search`, by externalId, number or email. Nothing uses the contact list: not the push, the nightly repair, the dry run or the probe.

## Alternatives considered

- **Keep trying a 500 forever, as the texts do.** A value Quo won't take would be sent every 6 hours without end, and the owner would see only a quiet "Failed". Rejected.
- **Give up at the first 500.** A real outage at Quo would mark many contacts Failed at once. Rejected: three tries over a day ride out an outage.
- **Cut long names without marking the cut.** The owner couldn't tell from the phone that a name is shortened. Rejected: "…" says so.
- **Keep the probe's list of contacts by source.** It used the list, which answers 500. Removed.

## Consequences

- This replaces the consequence in decision 0174 that addresses go as text unless Quo takes an address property. The rest of decision 0174 stands.
- A customer with a name, company or role over 100 characters shows shortened in Quo, with "…".
- A contact Quo keeps answering 500 waits on **Alerts** for the owner instead of being retried for good.
