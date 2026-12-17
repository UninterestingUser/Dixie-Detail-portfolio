---
title: Customer contacts in Quo
summary: How customers and second contacts are pushed one way to Quo's contacts, what each contact holds, when it is sent, how a match with a contact already in Quo waits for the owner, and what Quo's API allows.
audience: [owner, staff, developer]
visibility: internal
status: current
updated: 2026-12-17
tags: [quo, contacts, phone, integrations]
related: [docs/decisions/0174-customer-contacts-in-quo.md, docs/reference/text-messages.md, docs/reference/control-app.md, docs/reference/configuration.md, docs/architecture/integrations.md, data/integrations.yaml, data/configuration.yaml, app/contacts/content.py, app/contacts/quo_target.py, app/contacts/sync.py]
---

# Customer contacts in Quo

Quo is the business phone. A customer who calls or texts shows there as a bare number unless the owner added them as a contact by hand. With the setting `QUO_CONTACTS_SYNC` on, the system keeps every customer and second contact as a contact in Quo, so a call or text shows who it is, their addresses and their vehicles ([decision 0174](../decisions/0174-customer-contacts-in-quo.md)).

The push is one way, from the database to Quo. Nothing is ever read from Quo into a customer record. The setting is off by default, and nothing is sent to Quo's contacts until the owner turns it on.

## What each Quo contact holds

The system makes one Quo contact per customer and one per second contact. A contact's content is built once, from the customer record, by `app/contacts/content.py`, apart from the code that sends it to Quo (`app/contacts/quo_target.py`), so another address book, such as Google Contacts, could later take the same content.

A customer's Quo contact holds:

- the first name, last name and company;
- the mobile number, as a phone-number property labeled Mobile, or none when the customer has no number;
- the email, when there is one;
- each current address, on one line, such as "123 Main St, Calhoun, TN 37309", as text labeled Address (see [the address type](#how-quo-stores-an-address));
- the current vehicles, as one text property labeled Vehicles, named as the control app names them and joined with semicolons, such as "2019 Toyota RAV4, silver; 2015 Honda Accord".

A second contact's Quo contact holds their name, split into first and last at the last space; the role "Spouse of Pat Example" (their relationship and the customer's name), or "Second contact for Pat Example" when no relationship is recorded; the customer's company; their own number; and the customer's current addresses and vehicles. It has no email.

Every contact the system makes has the source `dixie-detail`, the externalId `customer:<id>` or `second-contact:<id>`, and the customer's page in the control app as its source URL: the tailnet name in `DJANGO_ALLOWED_HOSTS`, under Quo's limit of 200 characters, or none when there is no tailnet name.

Previous addresses and retired vehicles are left out. Test records are never sent.

## What the system manages on a Quo contact

The system manages only the fields above and the properties it created, whose Quo property IDs it keeps. It never changes or removes anything else on a Quo contact: numbers, emails, properties, a customer's role or notes the owner added in Quo all stay. A change made in Quo to a field the system manages is overwritten the next time that customer changes here.

## When the system pushes a contact

Any change that alters what a contact holds marks the customer waiting: a customer, second contact, address or vehicle added, edited, switched between current and previous or retired, moved to another customer, or removed. PostgreSQL triggers mark it, so every path counts: any control app screen, a website booking, quiet matching, a **Customer matches** choice, the importer, a bulk update and the Django admin. A change to anything a contact doesn't show, such as notes, marks nothing.

The calendar worker, the only service with `QUO_API_KEY`, looks every 30 seconds. It works out each waiting customer's contacts and compares each with a hash of what it last sent, so only a real change goes to Quo, within a minute. It sends a few contacts each pass, at most four requests a second, which leaves room for texts under Quo's limit of 10 a second.

- **Retries.** A failure is tried again after 1 minute, then 2, 4 and so on, at most every 6 hours, and the customer page says why it failed.
- **Nightly repair.** Every night at 3 AM Eastern the worker looks at every customer again, and any contact whose current content differs from what it last sent goes again. Failed contacts are retried then too.
- **A lost answer.** When Quo's answer to a create is lost, the create is repeated. Quo refuses a second contact with the same source and externalId (409), and the system then finds its own contact by externalId and links it. When an answer to adding a property is lost, the system lists the contact's properties before adding any again.
- **Deleted in Quo.** An update that gets 404 makes the contact again, after a fresh search for matches.
- **Deleted here.** When a customer or second contact is deleted here, or becomes a test record, the Quo contact the system made is deleted. A contact the owner chose to link is unlinked, given back its own source and externalId, and left in Quo with everything on it.

## Matches with a contact already in Quo

The owner always decides. Before creating a contact, or adding a number or email to one, the worker searches Quo for contacts the system didn't make with the same number or email. A match holds that contact back and puts an item on **Alerts**, under **Customer matches**, showing both versions side by side: name, company, numbers and emails. The owner picks:

- **Link and update**: the system takes over that Quo contact, sets its source and externalId, and fills in the fields and properties it manages, keeping everything else on it. A number or email the contact already has is not added twice.
- **Create a separate contact**: Quo then holds two contacts with that number, and the item says so.
- **Keep out of Quo**: the customer page's **Keep out of Quo** switch turns on, and nothing is sent for that customer or their second contacts until it is turned off.

A match that Quo keeps read-only, because it comes from Google Contacts, the phone's own contacts or another integration, offers only the last two. The system tells a read-only contact by its source: `google-people`, `google`, `device`, `microsoft`, `outlook`, or any source starting `openphone-`, such as `openphone-hubspot`.

Two records here with the same number, such as a second contact whose number is another customer's mobile, also go to **Alerts**, as "Records share a number", and the owner picks which one Quo shows. The others still go to Quo, without the number. A new record that joins the group asks again.

A match the owner already decided never comes back as a new item. The other Quo contact's details are kept only while the match waits, and cleared once the owner decides. Only a manager decides.

## The control app

- **The customer page** has a **Quo** section with one line for the customer and their second contacts: "In Quo, updated" and the date; "Waiting to be sent"; "Needs your choice", linking to the **Alerts** item; "Kept out of Quo"; or "Failed" with the reason. It also has the **Keep out of Quo** switch, which only a manager can change; each change goes in the customer's history.
- **Admin, Contacts in Quo** shows the setting, the last push, the nightly check, and how many contacts are waiting, failed or need a choice, from the row the calendar worker publishes, as the **Texts** screen does. It warns when the worker hasn't reported for 10 minutes, has no Quo key, or has the setting off while the control app has it on.

## Turning it on

The owner runs these in the calendar worker's container, which has the Quo key, on the production host:

1. `docker compose exec calendar-worker python manage.py sync_quo_contacts --probe --hold 120` makes one contact for the first number in `TEST_PHONE_NUMBERS`, with every kind of field above and invented details. It reads the contact back, prints what Quo stored, tries a second create with the same externalId, finds it by externalId, number and email, counts the workspace's contacts by source, and deletes it. With `--hold`, it waits that many seconds first, to look for the contact named Probe in the Quo app on the phone. The probe sends no customer's details, so it runs with the setting off.
2. `docker compose exec calendar-worker python manage.py sync_quo_contacts --dry-run` reports, as counts and customer IDs, the contacts to create, the matches that will go to **Alerts**, the records with no number, the test records skipped and the customers kept out. It searches Quo, which only reads, and changes nothing.
3. Set `QUO_CONTACTS_SYNC=on` in `.env` and restart the stack.
4. `docker compose exec calendar-worker python manage.py sync_quo_contacts` runs the first push and reports the counts and the customer IDs waiting for a choice. The worker would do the same within minutes; the command does it in one go.

Nothing the command or the worker prints or logs is a name, number, email or address: only counts, customer IDs and Quo's short reason for an error, with anything like a number or an email taken out.

## What Quo's API allows

Checked against Quo's API reference for version 2026-03-30 on 2026-12-17. The probe confirms what the reference leaves open.

| Question | Answer |
| --- | --- |
| Contact fields | `POST /contacts` takes `firstName` (required), `lastName`, `company`, `role`, `source`, `sourceUrl` and `externalId`; `PATCH /contacts/{id}` changes them; `DELETE /contacts/{id}` answers 204. Numbers, emails and everything else are properties. |
| Properties | `POST /contacts/{id}/properties` with a `type`, a `name` (the label, such as Mobile) and a `value`, answered with the property's ID; `PATCH` and `DELETE` by property ID; `GET` lists them 50 at a time with `nextCursor`. The type can't be changed. The reference gives phone-number, email, string, date, boolean and number as examples, with no full list. |
| An address | The 2026-03-30 reference lists no address type. The older v1 reference had an Address custom field, but custom field definitions can't be made through the API. The worker tries one address as type `address`; if Quo refuses it, every address goes as text labeled Address, and the worker remembers which. |
| Finding a contact by externalId | Yes: `GET /contacts?externalId=…&source=…`, up to 50 values with `[in]`, paged by `after` and `nextCursor`. |
| Searching by number or email | `GET /contacts/search` with `phoneNumber` or `email` (or `[in]` with up to 50 values) and `include=properties`. It returns at most 50 contacts and has no further pages, so the dry run splits any batch that fills 50. Search has no externalId filter. |
| A duplicate | A create with the same `source` and `externalId` as an existing contact is refused with 409. |
| Who sees an API contact | A contact made with an API key is shared with the whole workspace. Quo's guide to API contacts says one shows in the Quo app, in its contact list and search, only once there is a conversation with its number. The probe's `--hold` shows how it looks on the Pixel today. |
| Read-only contacts | Contacts synced from an integration, such as Google Contacts, are read-only in Quo. The API has no read-only flag; the source shows where a contact came from. |
| Length limits | `sourceUrl` at most 200 characters. The 2026-03-30 reference gives no limit for the names, company, role, externalId or a property's value; v1 limited `externalId` to 75 characters and `source` to 72. The probe tries a 201-character `sourceUrl` and a 300-character role. |
| Rate limit | 10 requests a second per key, with no daily quota; over that, Quo answers 429. |

## Google Contacts

Quo's Google Contacts integration copies from Google to Quo only, by hand, and contacts it brings are read-only in Quo. Pushing customers to Google Contacts may come later as a second target, from the same content ([decision 0174](../decisions/0174-customer-contacts-in-quo.md)).
