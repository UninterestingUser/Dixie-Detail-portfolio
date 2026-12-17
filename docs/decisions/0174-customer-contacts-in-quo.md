---
id: 174
title: "Customer contacts pushed one way to Quo, with every match left to the owner"
summary: "Customers and second contacts are pushed one way to Quo's contacts, each its own contact; nothing is read back; any match with a contact already in Quo waits for the owner. Google Contacts not now."
date: 2026-12-17
area: integrations
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-12-17
supersedes: []
superseded_by: []
related: [docs/reference/customer-contacts-in-quo.md, docs/reference/control-app.md, docs/reference/configuration.md, docs/architecture/integrations.md, data/integrations.yaml, data/configuration.yaml, site/src/pages/privacy-policy.md, app/contacts/sync.py, app/contacts/migrations/0002_change_triggers.py, docs/decisions/0133-texting-through-quo.md]
---

# 0174: Customer contacts pushed one way to Quo, with every match left to the owner

**Status:** accepted · **Date:** 2026-12-17 · **Area:** integrations

## Context

Quo is the business phone. A customer who calls or texts shows there as a bare number unless the owner added them by hand, so the owner answers without knowing who it is, where they live or what they drive. The customer records are in PostgreSQL, which is the single source of truth. Quo's API (version 2026-03-30, the version the texts use since [decision 0133](0133-texting-through-quo.md)) can create and update contacts with the same key, `QUO_API_KEY`.

Some customers are already contacts in Quo: added by hand by the owner, or synced from Google Contacts, which Quo keeps read-only. Quo's Google Contacts integration copies one way, from Google to Quo.

## Decision

1. **One-way push.** The system pushes customers and second contacts from the database to Quo's contacts. Nothing is ever read from Quo into a customer record. The setting `QUO_CONTACTS_SYNC` turns it on; it is off by default.
2. **What is sent.** A customer's contact holds the name, company, mobile number labeled Mobile, email, current addresses on one line and current vehicles on one line. A second contact's holds their name, a role naming the customer, the customer's company, their own number and the customer's addresses and vehicles, with no email. Each carries the source `dixie-detail`, an externalId (`customer:<id>` or `second-contact:<id>`) and the customer's control app page. Test records are never sent. The details are in [customer-contacts-in-quo.md](../reference/customer-contacts-in-quo.md).
3. **Second contacts are their own contacts.** A spouse who calls from their own number shows as themselves, with the role saying whose second contact they are, rather than as a second number on the customer's contact.
4. **Only what the system made is the system's.** It manages only those fields and the properties it created. Anything else on a Quo contact stays, and a change made in Quo to a managed field is overwritten at the customer's next change here.
5. **Collisions always wait for the owner.** Before creating a contact, or adding a number or email to one, the worker searches Quo. A contact the system didn't make with the same number or email holds the record back on **Alerts**, both versions side by side, until the owner links it, creates a separate contact, or keeps the customer out of Quo. A read-only match can't be linked. Two records here with the same number also wait, and the owner picks which one Quo shows. A decided match never comes back.
6. **Every path marks a change.** PostgreSQL triggers on customers, second contacts, addresses and vehicles mark the customer, so bulk updates, cascades, the importer and the Django admin count as much as the screens. The calendar worker sends within a minute, paced, retries with backoff, and repairs drift every night from a hash of what it last sent.
7. **Google Contacts not now.** A contact's content is built apart from the code that sends it to Quo, so Google Contacts could be added later as a second target. Not now: the owner reads calls and texts in Quo, which is where the names are needed; Quo's Google integration copies only by hand and makes its contacts read-only, so it couldn't carry the system's contacts into Quo anyway; and a Google push would need a new Google API scope and a second set of collisions with the owner's own Google contacts.

## Alternatives considered

- **Two-way sync.** Reading names and numbers edited in Quo back into customer records would make Quo a second source of truth, and a typo made on the phone would reach invoices and texts. Rejected: the database stays the only source.
- **Linking or merging matches automatically.** Matching by number alone would merge a customer into a contact the owner made for someone else on a shared family number, or overwrite a contact synced from Google. Rejected: the owner always decides.
- **The second contact's number on the customer's contact.** Simpler, but a call from the spouse would show the customer's name. Rejected.
- **Django signals instead of triggers.** Signals miss `QuerySet.update()`, which quiet matching and the importer use, and would need every future bulk path to remember the sync. Rejected.
- **Pushing through Google Contacts.** Quo's integration is one way, by hand, and read-only in Quo. Rejected for now, as above.

## Consequences

- Calls and texts from customers show their names, addresses and vehicles in Quo once the owner turns the setting on, after the probe and the dry run.
- A customer's details are kept with the business phone provider, so the Privacy Policy now says so.
- The first push may put many matches on **Alerts**, one per customer already in Quo or sharing a number; the dry run counts them first.
- Quo's 2026-03-30 reference lists no address property type, so addresses go as text unless Quo takes an address property, which the worker tries once and remembers.
- Quo's guide says an API contact shows in the Quo app only once there is a conversation with its number, so a customer who has never called or texted may not be listed on the phone until they do.
