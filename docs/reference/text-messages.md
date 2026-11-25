---
title: Text messages and consent
summary: Which automated texts the system sends, the one consent they need, the exact consent wording, automatic STOP and HELP replies, the carrier registration plan and its answers.
audience: [owner, staff, developer]
visibility: internal
status: current
updated: 2026-11-25
tags: [texting, sms, consent, compliance, quo]
related: [docs/decisions/0112-confirming-bookings-from-new-customers.md, app/appointments/confirmation.py, data/consent-wording.yaml, docs/reference/public-api.md, data/message-templates.yaml, docs/decisions/0026-carrier-registration-timing.md, docs/decisions/0108-one-text-consent.md, docs/decisions/0030-two-text-consents.md, docs/decisions/0007-quo-phone-and-texts.md]
---

# Text messages and consent

The business uses Quo (formerly OpenPhone) for one number that handles calls, the owner's own texts and the automated texts. Automated texts are built in Phase 4. US carriers will not deliver automated texts until the business and its message types are registered, so consent and registration rules come first. This page is not legal advice; the consent wording deserves a quick professional check.

## Registration status (2026-11-19)

- The Quo account is open on a new number on the Starter plan, which includes the API and webhooks.
- Carrier registration has **not** been submitted. It is submitted once, for every message type, with the answers below. The booking form with its consent checkbox is public on the staging site, so the owner can start it now (an owner action for Phase 4 in [../overview/roadmap.md](../overview/roadmap.md#owner-actions-still-open)); the address given to the reviewers is the staging site until launch.
- The business number (423) 380-9120 stays with its current VoIP provider. It is ported to Quo only after registration is approved, because Quo blocks texts from unregistered numbers and registration does not carry over from the old provider. The owner weighed porting early on 2026-10-13 and chose to wait.
- Setmore keeps sending its own reminders until launch.

Quo's guide says most approvals take 24 to 48 hours and some 20 days or more. Fees: $19.50 once, $1.50 a month, $15 to resubmit after a rejection.

## One consent: texts about a booked job

Every text is about a job the customer booked ([decision 0108](../decisions/0108-one-text-consent.md)). The booking, quote request and offline request forms have one checkbox, unchecked by default, not required to submit, placed next to the submit button. The answer is recorded as appointment-text consent.

| Consent | Covers |
| --- | --- |
| Appointment texts | Confirmations, reminders, arrival updates, payment links, receipts, replies about the job, and one review request after the service |

There are no promotional texts for now. A separate marketing consent may come back with Phase 6. Until 2026-11-18 the forms had a second checkbox, for follow-up texts ([decision 0030](../decisions/0030-two-text-consents.md)); the answers already recorded keep that kind, but it is no longer collected.

Each consent is recorded with its date, source (web form or phone) and the wording version. An answer from the website is also recorded with the exact words shown: the wording lives in [data/consent-wording.yaml](../../data/consent-wording.yaml) by version, the public API serves the current version to the form, and the server records the words of the version sent back, never words from the browser ([public-api.md](public-api.md#consent-is-recorded-with-its-exact-wording)). A wording change is a new version in that file. Every message starts with "Dixie Detail:" and carries opt-out wording where required.

## Consent wording

The wording below is version 2026-11-25, the current version in [data/consent-wording.yaml](../../data/consent-wording.yaml); the file is the source the website and the server use.

**The checkbox:** a bold first line, a line break, then the consent wording.

> **Send my confirmation and reminders by text message.**\
> I agree to receive text messages from Dixie Detail about my appointment at the number I provided, including confirmations, reminders, arrival updates, payment links, receipts and a review request after the service. Message frequency varies. Message and data rates may apply. Reply STOP to opt out or HELP for help. Consent is not a condition of purchase. See our Privacy Policy and Text Message Terms.

"Privacy Policy" and "Text Message Terms" link to the two published pages. The server records the first line, a line break and the wording together. Version 2026-11-18 had the same wording without the first line; answers given under it keep that version and its words.

**On the phone,** the owner asks this and records the answer in the customer's record:

> Is it okay if we text you at this number about your appointment, like confirmations, reminders and a review request afterward? You can reply STOP at any time.

## Automatic replies

| When a customer texts | Reply |
| --- | --- |
| STOP | Dixie Detail: You are unsubscribed and will receive no more texts from us. Reply START to resubscribe. |
| HELP | Dixie Detail: For help, call or text (423) 380-9120 or email [business email]. Message and data rates may apply. Reply STOP to opt out. |
| START | Dixie Detail: You are resubscribed to appointment texts. Message frequency varies. Message and data rates may apply. Reply STOP to opt out, HELP for help. |

## The automated messages

Six automated texts, each with a template the owner edits in the control app. Every one needs appointment-text consent. Seed wording is in [data/message-templates.yaml](../../data/message-templates.yaml).

1. Booking confirmation, sent immediately. A new customer's website booking gets the confirmation request below instead.
2. Confirmation request, for a new customer's website booking (below).
3. Reminder with preparation details: water, power and where to park the vehicle.
4. "On my way", sent with one tap from the time-to-leave alert.
5. Payment link at completion, then a receipt.
6. One review request with the Google review link, after the service.

There is no "time for your next detail" text and no promotional text.

## The confirmation request

A website booking from a number that matches no customer with a completed job holds its time but starts unconfirmed ([decision 0112](../decisions/0112-confirming-bookings-from-new-customers.md), [booking-flow.md](booking-flow.md#confirming-a-new-customers-booking)). With text consent, the booking stores this text as a queued outgoing message (`Message`, kind "confirmation request", status queued); nothing sends it until Phase 4's sender is built:

> Dixie Detail: Please confirm your {service} on {day, date} at {time}. Reply YES to confirm, or call or text (423) 380-9120 to change it. Reply STOP to opt out.

For example, "Dixie Detail: Please confirm your Full Detail on Thursday, December 3 at 8:00 AM. Reply YES to confirm, …". The service is the job's main service, and the day and time are in Eastern time. The code is `app/appointments/confirmation.py`.

**For Phase 4,** the sender and the reply handling will work this way:

- **A reply of YES, Y or CONFIRM,** in any case and with punctuation ignored ("yes!", "Y.", "Confirm"), confirms the soonest unconfirmed appointment for that number, recorded as confirmed by text reply (`confirmation.confirm(…, ConfirmedHow.TEXT_REPLY)`). The words are `CONFIRMING_REPLIES` in that file.
- **Any other reply** goes on "needs you" as a message to read, and confirms nothing. STOP, HELP and START keep their automatic replies above.
- **A confirmation text that can't be delivered** puts the job on "needs you" at once, so someone calls instead.
- **A queued request whose job is no longer unconfirmed,** because it was canceled or a manager marked it confirmed first, is not sent.

Without text consent nothing is queued: the job goes on "needs you" as "Call to confirm".

## What registration needs

- The legal name exactly as on the EIN letter, including "LLC", and the address the IRS has on file.
- A live website showing business details and contact information.
- Consent wording next to the submit button of every form that collects a phone number, linking to the privacy policy.
- A point of contact using the owner's personal cell number, not a VoIP number, and an email at the business domain if possible.
- The message types to be sent, below. No promotional type.

## Quo registration answers

The answers for the registration form, as of 2026-11-18 ([decision 0108](../decisions/0108-one-text-consent.md)). They replace the earlier drafts in the doc "Dixie Detail: Privacy Policy, Text Terms and Quo Registration Answers".

**How you use text messaging:**

> Dixie Detail LLC is a mobile car detailing business in southeast Tennessee. We text customers who book a detailing appointment and agree to receive texts. Messages include booking confirmations, requests to confirm a new booking, appointment reminders with preparation details, arrival updates on the day of service, payment links and receipts, replies to customer questions, and one review request after the service. We do not send marketing or promotional texts. Customers can reply STOP at any time to opt out.

**How customers opt in:**

> Customers opt in on our website when they book an appointment or request a quote. The form has one unchecked checkbox next to the submit button stating that they agree to receive text messages from Dixie Detail about their appointment, including confirmations, reminders, arrival updates, payment links, receipts and a review request after the service; that message frequency varies; that message and data rates may apply; and that they can reply STOP to opt out or HELP for help, with links to our Privacy Policy and Text Message Terms. Checking the box is not required to book. Customers who book by phone are asked for verbal consent, which we record in the customer record. Consent is not a condition of purchase.

**Message types to select:** appointment confirmations and reminders, customer care, payment and receipt notices, and review requests. Not promotional.

**Sample messages:** the booking confirmation, confirmation request, reminder, "on my way", payment link and review request templates in [data/message-templates.yaml](../../data/message-templates.yaml). The "time for your next detail" sample is dropped. The confirmation request sample:

> Dixie Detail: Please confirm your Full Detail on Thursday, December 3 at 8:00 AM. Reply YES to confirm, or call or text (423) 380-9120 to change it. Reply STOP to opt out.

The consent checkbox wording does not change for it: "confirmations" already covers a request to confirm (decision 0112).

## Published policy pages

- Privacy Policy: https://dixiedetail.com/privacy-policy/
- Text Message Terms: https://dixiedetail.com/sms-terms/

Both are linked in the footer and open to search engines. The new website must carry both pages at the same addresses, copied from the live text.
