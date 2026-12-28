---
title: Text messages and consent
summary: The automated texts and how they are sent (mode, consent, STOP, quiet hours), customers' replies and the carrier's keywords, the one consent texts need, its exact wording, and the carrier registration answers.
audience: [owner, staff, developer]
visibility: internal
status: current
updated: 2026-12-27
tags: [texting, sms, consent, compliance, quo]
related: [docs/decisions/0169-an-advance-reminder-for-jobs-booked-well-ahead.md, docs/decisions/0165-how-each-customer-agreed-to-texts.md, docs/decisions/0162-the-carriers-keywords.md, docs/decisions/0160-launch-readiness.md, app/control/consent_views.py, docs/decisions/0151-business-number-ported-before-the-re-registration.md, docs/decisions/0144-recording-payments-and-stripe-pay-links.md, docs/decisions/0143-one-formatter-per-placeholder.md, app/messaging/placeholders.py, docs/decisions/0142-quiet-hours-by-trigger.md, docs/decisions/0141-the-day-of-a-job.md, docs/decisions/0139-reply-stop-to-stop-texts-and-stop-on-needs-you.md, docs/decisions/0138-the-owners-placeholder-names.md, docs/decisions/0137-vehicle-placeholders.md, docs/decisions/0136-the-reminder-and-the-review-request.md, app/messaging/scheduled.py, docs/decisions/0135-quo-status-from-the-services-that-hold-the-secrets.md, app/messaging/status.py, docs/decisions/0134-text-parts-counted-by-encoding.md, docs/decisions/0133-texting-through-quo.md, app/messaging/outbox.py, app/messaging/webhooks.py, docs/operations/texting-through-quo.md, docs/decisions/0112-confirming-bookings-from-new-customers.md, app/appointments/confirmation.py, data/consent-wording.yaml, docs/reference/public-api.md, data/message-templates.yaml, docs/decisions/0026-carrier-registration-timing.md, docs/decisions/0108-one-text-consent.md, docs/decisions/0030-two-text-consents.md, docs/decisions/0007-quo-phone-and-texts.md]
---

# Text messages and consent

The business uses Quo (formerly OpenPhone) for one number that handles calls, the owner's own texts and the automated texts. The automated texts and the replies to them are built (Phase 4, Step 1, [decision 0133](../decisions/0133-texting-through-quo.md)), and live since 2026-12-09, when the new carrier registration was approved. US carriers deliver automated texts only from a business registered with its message types, so consent and registration rules come first. This page is not legal advice; the consent wording deserves a quick professional check.

## Registration status (2026-12-19)

- The Quo account is on the Starter plan, which includes the API and webhooks. It was opened on a new number, and the business number (423) 380-9120 is now ported to it ([decision 0151](../decisions/0151-business-number-ported-before-the-re-registration.md)).
- **The new registration is approved,** and `TEXTS_MODE` has been `live` since 2026-12-09. It used the [answers below](#quo-registration-answers), once the launch on 2026-12-07 had put the consent checkbox on the live site.
- An approved registration can't be edited (Quo, 2026-11-25): a change means removing it and submitting a new one ($19.50), and outbound texts to US numbers stop during the 2 to 5 business days of review. Set `TEXTS_MODE` to `off` for that time, so new bookings fall back to call to confirm.
- The first plan was to port the business number only after registration was approved ([decision 0026](../decisions/0026-carrier-registration-timing.md)); the owner ported it before the launch instead.
- Setmore's own reminders are off.

Quo's guide says most approvals take 24 to 48 hours and some 20 days or more. Fees: $19.50 once, $1.50 a month, $15 to resubmit after a rejection.

## One consent: texts about a booked job

Every text is about a job the customer booked ([decision 0108](../decisions/0108-one-text-consent.md)). The booking, quote request and offline request forms have one checkbox, unchecked by default, not required to submit, placed next to the submit button. The answer is recorded as appointment-text consent.

| Consent | Covers |
| --- | --- |
| Appointment texts | Confirmations, reminders, arrival updates, payment links, receipts, replies about the job, and one review request after the service |

There are no promotional texts for now. A separate marketing consent may come back with Phase 6. Until 2026-11-18 the forms had a second checkbox, for follow-up texts ([decision 0030](../decisions/0030-two-text-consents.md)); the answers already recorded keep that kind, but it is no longer collected.

Each consent is recorded with how the customer answered (its source: the website checkbox, in person or on the phone, a yes by text, or a STOP or START keyword), when they agreed, when it was recorded and the wording version ([decision 0165](../decisions/0165-how-each-customer-agreed-to-texts.md)). An answer from the website is also recorded with the exact words shown: the wording lives in [data/consent-wording.yaml](../../data/consent-wording.yaml) by version, the public API serves the current version to the form, and the server records the words of the version sent back, never words from the browser ([public-api.md](public-api.md#consent-is-recorded-with-its-exact-wording)). A wording change is a new version in that file. Every message starts with "Dixie Detail:" and carries opt-out wording where required.

## Consent wording

The wording below is version 2026-11-25, the current version in [data/consent-wording.yaml](../../data/consent-wording.yaml); the file is the source the website and the server use.

**The checkbox:** a bold first line, a line break, then the consent wording.

> **Send my confirmation and reminders by text message.**\
> I agree to receive text messages from Dixie Detail about my appointment at the number I provided, including confirmations, reminders, arrival updates, payment links, receipts and a review request after the service. Message frequency varies. Message and data rates may apply. Reply STOP to opt out or HELP for help. Consent is not a condition of purchase. See our Privacy Policy and Text Message Terms.

"Privacy Policy" and "Text Message Terms" link to the two published pages. The server records the first line, a line break and the wording together. Version 2026-11-18 had the same wording without the first line; answers given under it keep that version and its words.

**In person, on the phone or by text,** the owner asks this, word for word, and records the answer in the customer's record. Existing customers who already text with the business are asked too: a text conversation alone is not consent, and every consent recorded in the control app is a yes to this question.

> Is it okay if we text you at this number about your appointment, like confirmations, reminders and a review request afterward? You can reply STOP at any time.

The question is `phone_question` in [data/consent-wording.yaml](../../data/consent-wording.yaml), with its own version; `tools/check_docs.py` checks it matches the words above. In the control app ([decisions 0160](../decisions/0160-launch-readiness.md) and [0165](../decisions/0165-how-each-customer-agreed-to-texts.md)):

- **Record consent,** under **Texts** on a customer's screen, shows the question with its version, the customer's number with a call button, and **Copy wording**, which copies the question word for word to paste into the existing text conversation in Quo, so what is texted is the version recorded. The form asks:
  - **How did they agree?** (required): "Said yes in person or on the phone" or "Replied yes by text". There is no "existing customer" or "prior texting" choice.
  - **When they agreed:** now by default; it can be set earlier, never in the future. It is kept apart from when the answer was recorded.
  - **Note** (optional), such as "Quo thread".

  **Save: they said yes** records appointment-text consent with that method as its source, when they agreed, the note, the number, the question's words and version, when it was recorded and who recorded it. **They said no** records a no the same way ("Said no in person or on the phone", "Replied no by text"). A new answer adds a row and never changes an earlier one. A number that texted STOP stays stopped after a yes: the page says so, and only the customer's START clears it.
- **The customer page** shows the consent status, and beside it the latest answer's method, when they agreed, the wording version and the note; then every answer, with who recorded it.
- **Recorded by mistake:** for an answer entered wrongly, such as on the wrong customer, a manager opens **Recorded by mistake?** under the consent history, gives a reason (required) and taps **Mark mistake**. Nothing is deleted: a row is added with granted no, the source "Recorded by mistake", the reason and their name. The customer page then says "No answer recorded", not "Their latest answer is no", and START never gives consent back from it. Only the latest answer, and only one recorded in the control app, can be marked.
- **A YES from a customer with no text consent:** see [Replies from customers](#replies-from-customers).
- **Ask for consent,** a filter on Customers with its count, lists every customer with a booked job from today on and no appointment-text consent on record (no answer, or a latest answer of no), the soonest job first. Each has a call button and "Record answer", which opens the page above and comes back to the list.

## The automated texts

A manager edits each text's wording in the control app, on **More, Texts**, in **Wording**, with a preview and the change history; a text keeps the words it was queued with, so an edit changes only texts queued after it. The starting wording, and the rules the wording can't change, are in [data/message-templates.yaml](../../data/message-templates.yaml), changed only by a pull request ([decisions 0133](../decisions/0133-texting-through-quo.md) and [0134](../decisions/0134-text-parts-counted-by-encoding.md)):

- Every text starts with "Dixie Detail:" and fits in two text parts with long details, counted for the encoding it will use. In GSM-7, the standard text alphabet, a text is 160 characters in one part or 153 a part, and { } [ ] ~ ^ \ | and the euro sign take two places each. One character outside it, such as an emoji, sends the whole text as UCS-2: 70 in one part or 67 a part, an emoji taking two.
- Saving makes curly quotes, apostrophes and dashes plain (' " -), which phones and word processors often type, and the preview lists each change. Any other character outside GSM-7, such as an emoji, is kept, with a warning and the part count.
- Every text is made plain the same way again just before it is queued, the filled-in details included, such as a street name from Google with a curly apostrophe. Letters never change: é and ñ, which are in GSM-7, stay, and a name with letters outside it stays as written and the text goes as UCS-2. A real text is never blocked or shortened for its length; it goes in as many parts as it takes. Each text records its parts and encoding, shown in the job's text list.
- The confirmation request, the booking confirmation, the reminder and the early reminder end with "Reply STOP to stop texts." ([decision 0139](../decisions/0139-reply-stop-to-stop-texts-and-stop-on-needs-you.md)); saving refuses the old "Reply STOP to opt out." and names the new line. The replies to HELP and START keep their own words; neither has the STOP-line rule. An unconfirmed job's reminder and early reminder have "Reply YES to confirm." before it, and the length check counts it.
- Each text may use only its own placeholders, in braces; the edit screen lists them ([decision 0138](../decisions/0138-the-owners-placeholder-names.md)). Each placeholder has one formatter (`app/messaging/placeholders.py`, [decision 0143](../decisions/0143-one-formatter-per-placeholder.md)). A real text, the **Text wording** preview and the two-part check all use it, so the preview reads exactly as the text will:

  | Placeholder | Gives | Format | Example |
  | --- | --- | --- | --- |
  | `{service}` | The job's main services | Main services only, never add-ons; two main services joined with " + " | "Full Detail", "Full Detail + 1-Step Paint Correction" |
  | `{date}` | The job's day | The weekday and the short month (Jan, Feb, … Dec, no period), Eastern | "Thursday, Dec 3" |
  | `{time}` | The arrival time | Hour and minutes with AM or PM, Eastern | "8:00 AM" |
  | `{eta}` | The expected arrival (On my way) | Now plus the drive, rounded up to 5 minutes; hour and minutes with no AM or PM | "8:05" |
  | `{street}` | The street only, never the town, ZIP or unit | A typed street is recased only when it is all lowercase or all capitals (below); a street from Google is as Google wrote it | "100 Sample Rd" |
  | `{price}` | The estimate total with tax, the amount due in the payment link, or everything received, tips included, in the receipt | Always with cents, half a cent rounded up | "$250.00", "$1,234.56" |
  | `{phone}` | The business number | Area code in parentheses, from `data/business.yaml` | "(423) 380-9120" |
  | `{customer_name}` | The customer's first name | Recased only when all lowercase or all capitals (below). Left out when the record has none: "Hi {customer_name}," reads "Hi," | "Pat" |
  | `{staff_name}` | The first name of whoever tapped On my way | The first word of their name, recased only when all lowercase or all capitals | "Kris" |
  | `{make}`, `{model}`, `{vehicle}` | The job's vehicle (below) | As the catalog writes them, never recased | "Toyota", "RAV4", "2019 Toyota RAV4" |
  | `{prep}` | The job's preparation notes (the reminder and the early reminder) | As written on **More, Texts** | "Empty the cup holders." |
  | `{payment_link}` | The job's short pay link (the payment link text, [decision 0144](../decisions/0144-recording-payments-and-stripe-pay-links.md)) | On the business's own domain, never Stripe's Checkout address | "https://api.dixiedetail.com/pay/7KQ4M9XP" |
  | `{receipt}` | The job's receipt page (the receipt, [decision 0190](../decisions/0190-receipts-sent-by-hand-from-one-page.md)). The receipt's wording must keep it | On the business's own domain, with the pay link's code | "https://api.dixiedetail.com/receipt/7KQ4M9XP" |
  | `{method}` | How the job was paid (the receipt) | Each method once, in the customer's words, joined with "and" | "card", "cash and Venmo", "Cash App, PayPal and card" |
  | `{tip}` | The tips on the job (the receipt) | "including a" and the amount with cents; left out, with the comma before it, when there was none | "including a $15.00 tip" |
  | `{review}` | The Google review link (the review request) | The setting `GOOGLE_REVIEW_URL` | "https://g.page/r/…/review" |

  **Typed values** (`{customer_name}`, `{staff_name}` and a typed `{street}`) are left exactly as entered unless the whole value is lowercase or all capitals. Then they are title cased:
  - "pat" and "PAT" read "Pat", "o'brien" reads "O'Brien" and "MCDONALD" reads "McDonald";
  - "DeShawn" stays "DeShawn";
  - "100 SAMPLE RD NE" reads "100 Sample Rd NE": a street's short words keep their usual form (St, Rd, Ave, Dr, Ln, Ct, Blvd, Hwy, N, S, E, W, NE, NW, SE, SW, PO, US, SR), an ordinal stays "1st", and "of" and "the" stay lowercase inside it.

  An address picked from Google's suggestions is never recased, nor are the catalog's make and model names.

  **The sample job** that the preview and the two-part check use is built from realistic worst cases and goes through the same formatters:
  - a long street, "10450 Old Long Example Mountain Road NE";
  - the longest main service in `data/services.yaml`;
  - "2024 Mercedes-Benz Sprinter 2500 High Roof";
  - the longest weekday;
  - "10:30 AM" and "$1,234.56";
  - the short pay link and the receipt's link;
  - a receipt paid three ways ("Cash App, PayPal and card") with a $123.45 tip.

  A test checks that this job, booked and sent for real, reads exactly as the preview.

  `{customer_name}`, `{make}`, `{model}` and `{vehicle}` are allowed in every text tied to a job, which is all but the replies to HELP and START. The old names (`{day_and_date}`, `{arrival}`, `{total}`, `{business_phone}`, `{preparation}`, `{staff_first_name}`, `{first_name}`, `{review_link}`) are refused on save with the new one named, such as "{arrival} is now {time}."
- Every text tied to a job (all but the replies to HELP and START) may name the job's vehicle ([decision 0137](../decisions/0137-vehicle-placeholders.md)):
  - `{make}`, such as "Toyota";
  - `{model}`, such as "RAV4";
  - `{vehicle}`, the year, make and model as on the booking, such as "2019 Toyota RAV4".

  `{vehicle}` uses whatever is known. An unknown make or model reads "vehicle", so a text never shows a blank. A job with more than one vehicle would read "vehicles". Saving warns when `{make}` and `{model}` are side by side and suggests `{vehicle}`, which reads better when a part is missing. The two-part check counts a long sample vehicle.
- Every one needs appointment-text consent except the replies to HELP and START, which answer the customer's own text, and its quiet-hours rule is fixed (the table below and [Quiet hours by trigger](#quiet-hours-by-trigger)).

Saving refuses wording that breaks any of these. The carrier registration quotes the texts as samples ([below](#quo-registration-answers)), so keep changes close in meaning.

| Text | When | Quiet hours |
| --- | --- | --- |
| Confirmation request | At booking, for a new customer's website booking with text consent ([below](#the-confirmation-request)) | Goes at once: the customer caused it |
| Booking confirmation | At booking for a known customer's website booking; after a new customer replies YES; for every booking made in the control app (one for a whole series) | Goes at once from a website booking or a YES; waits from the control app |
| Change notice | When a booked job's date, time, services or address change in the control app, unless Text customer is off (Move, Reprice) or "Don't text customer" is ticked (Edit) | Waits |
| Cancellation notice | When a job is canceled as "Customer canceled" or "Dixie Detail canceled"; one text for a series visit canceled with the visits after it. Nothing for "Created by mistake" | Waits |
| Reply to HELP | When a customer texts HELP, only while its switch on **More, Texts** is on (off by default). The carrier already sends its own reply to HELP ([below](#the-carriers-keywords)) | Goes at once |
| Reply to START | When a customer texts START or UNSTOP, only while its switch on **More, Texts** is on (off by default). The carrier already sends its own reply | Goes at once |
| Reminder | The evening before each booked job, at 5 PM (a setting), queued by the scheduler ([below](#the-reminder-and-the-review-request)) | Waits; none is queued in quiet hours |
| Early reminder | 5 days before each booked job that got its date at least 14 days ahead, at 5 PM (settings), queued by the scheduler ([below](#the-reminder-and-the-review-request)) | Waits; none is queued in quiet hours |
| Review request | 2 hours after a job is marked completed (a setting), once, at most one to a customer in 90 days ([below](#the-reminder-and-the-review-request)) | Waits until 10 AM (a setting) |
| On my way | A tap on On my way, from the time-to-leave notification or the job screen (decision 0141); once per job, a second asks first | Go at once |
| Payment link | A tap on **Text link** on the job's payment screen: "Dixie Detail: Your total today is $250.00. Pay securely here: https://api.dixiedetail.com/pay/7KQ4M9XP", the balance then and the job's short link ([payments.md](payments.md#the-pay-link-and-the-qr-code)) | Goes at once |
| Receipt | Never by itself: a tap on **Text** under **Send receipt** on a job, each time ([decision 0190](../decisions/0190-receipts-sent-by-hand-from-one-page.md)): "Dixie Detail: Thank you! We received $265.00 on Thursday, Dec 3 for your Full Detail. Your receipt: https://api.dixiedetail.com/receipt/7KQ4M9XP" ([payments.md](payments.md#receipts)) | Goes at once |

The booking confirmation and the change notice give the service, the day and date, the arrival time, the street only (no town, ZIP or unit) and the estimate total with tax:

> Dixie Detail: Your Full Detail is booked for Thursday, Dec 3, arriving at 8:00 AM, at 100 Sample Rd. Estimate $250.00. Reply here with questions. Reply STOP to stop texts.

The scheduling rules have an arrival time, not a window, so the texts give the time the customer picked. There is no "time for your next detail" text and no promotional text.

## The reminder and the review request

A scheduler in the calendar worker queues these, and the early reminder, every 5 minutes ([decision 0136](../decisions/0136-the-reminder-and-the-review-request.md)). The outbox's checks ([below](#how-a-text-is-sent)) still run before each one goes. Each has a key unique to its job in the database, so the scheduler never queues one twice, however often it runs. A manager turns each on or off and sets its timing on **More, Texts**, with change history; the times must be outside quiet hours.

**The reminder.**
- **When:** from 5 PM Eastern (the reminder time) on the evening before, for every booked job the next day.
- **Content:** the service, the day and date, the arrival time, the street, and the job's preparation notes:
  > Dixie Detail: Reminder: your Full Detail is tomorrow, Monday, Dec 7, arriving at 8:00 AM, at 100 Sample Rd. Please have the car where we can reach water and power. Reply STOP to stop texts.
- **Booked or moved late:** a job booked, or moved to its time, after that day's reminder time gets none; its booking confirmation or change notice has just gone.
- **Moved to another day:** the job gets its reminder the evening before the new day, and one queued for the old time isn't sent.
- **Quiet hours:** none is queued in quiet hours, and one held past midnight isn't sent, so a reminder never says "tomorrow" on the day itself.
- **Unconfirmed jobs:** only a job that isn't confirmed yet has "Reply YES to confirm." in its reminder, before the STOP line; a confirmed job's reminder never has it. A YES confirms the job as for the confirmation request ([below](#the-confirmation-request)).

**The early reminder.** A job booked well ahead also gets a text a few days before, so the customer has time to change it ([decision 0169](../decisions/0169-an-advance-reminder-for-jobs-booked-well-ahead.md)). The day-before reminder still goes.
- **When:** at the reminder time (5 PM Eastern), 5 days before the job, for every booked job that day whose lead time is at least 14 days. A manager changes the days, the lead time and the switch on **More, Texts**, with change history. The days must be 2 or more, and the lead time more than the days.
- **Lead time:** from when the job got its date to that date. Booking the job sets its date, and so does moving it to another day; a new time on the same day doesn't. A job booked 30 days ahead gets one; one booked 13 days ahead doesn't; one moved 20 days ahead to a new day gets one. Maintenance series visits count like any other job, each from when the series was booked.
- **Content:**
  > Dixie Detail: Just a heads-up, your Full Detail is coming up on Monday, Dec 7, arriving at 8:00 AM, at 100 Sample Rd. Need to change it? Call or text (423) 380-9120. Reply STOP to stop texts.
- **Once per start:** running the scheduler again never queues a second. A job moved to another day is checked again for its new day.
- **Quiet hours:** none is queued in quiet hours.
- **Not sent, with the reason on the job's Texts:** when the early reminder is switched off; when the job is no longer booked or its time has passed; when it was moved after the text was queued; when it is tomorrow or sooner; or when it no longer qualifies, such as a job moved away and back, whose date was set again too recently.
- **Unconfirmed jobs:** "Reply YES to confirm." goes before the STOP line, and a YES confirms the job.

**Preparation notes.** The `{prep}` placeholder gives the job's notes, edited by a manager on **More, Texts**, in **Wording**, with a preview of the whole reminder and the change history.
- **The five notes:** Full Detail, which Monthly and Quarterly Maintenance use too; Interior Only; Exterior Only; Paint Correction, for 1-Step and 2-Step; and a general note for every other main service, such as Motorcycle Detail, and any added later. [data/message-templates.yaml](../../data/message-templates.yaml) lists which services each note covers.
- **Which notes a job gets:** add-ons change nothing. A job with two main services gets both notes.
- **Checked on save:** a note is checked like wording. Its punctuation is made plain, it can't use braces, and the whole reminder, for an unconfirmed job with long details and this note, must fit in two parts. That leaves a note about 55 characters with the starting wording. Where the early reminder's wording uses `{prep}`, it must fit in two parts with the note too.
- **Starting notes:** placeholders, marked on the screen until replaced.

**The review request.**
- **When:** queued when a job is marked completed, and sent 2 hours later. If that falls in quiet hours it waits until 10 AM.
- **Content:** it gives the Google review link in `GOOGLE_REVIEW_URL`:
  > Dixie Detail: Thanks for choosing us today! If you have a minute, a Google review helps a small business a lot: https://g.page/r/CZe2__zuD68oEBM/review
- **How often:** once per job, and at most once to a customer in 90 days, so a monthly maintenance customer isn't asked every month.
- **Never sent for:** a canceled job, a job marked booked again, a job with **Ask for a review** off, or a customer with **Request Google review** off ([decision 0163](../decisions/0163-request-google-review-per-customer.md)).
- **Old jobs:** a job completed, or started, more than 2 days ago gets none, so marking an old job completed asks no one.
- **The customer's switch:** the customer page has **Request Google review**, on by default, that only a manager changes. Turn it off for a customer who already left a Google review: none of their jobs gets a review request, the scheduler queues none, the send-time check stops any that was queued, and turning it off stops one already queued.
- **The job's switch:** each job's **Texts** has **Ask for a review**, on by default, that only a manager changes. On, the review request follows the rules above; unchecked, none is sent, and unchecking stops one already queued. It is grayed out and unchecked when the customer's switch is off, review requests are off, the customer has no mobile number, or the customer was asked within the 90 days before this job's request would go: 2 hours after the job's end, or after its completion once it is completed, not today ([decision 0164](../decisions/0164-the-review-box-follows-the-jobs-timeline.md)). Its description says why none will be sent. Once the job is completed it says what happened: the request is queued for a time, was sent at a time, or wasn't sent and why, or none was queued because the job was completed too late.

## How a text is sent

Every outgoing text is first a queued message in the database (the outbox), written with the booking, change or cancellation that causes it. The calendar worker sends the due ones every few seconds through Quo's API, from the business number in `QUO_FROM_NUMBER`. Before each send it checks, in order, and records the first that stops the text as its reason, shown on the job's page:

1. **The mode,** the setting `TEXTS_MODE`: `off` sends nothing; `test`, the default, sends only to the numbers in `TEST_PHONE_NUMBERS`; `live` sends to every customer who passes the rest. The control app shows the mode on **More, Texts**, and a banner on every screen while it isn't live.
2. **STOP:** nothing goes to a number that texted STOP (or another opt-out keyword) until it texts START or UNSTOP.
3. **Consent:** the customer's latest appointment-text answer is yes. The replies to HELP and START need none.
4. **Still wanted:** a confirmation request only while its job is unconfirmed; a booking confirmation or change notice only while its job is booked and still ahead; a cancellation notice only while its job is canceled; a reminder only on the evening before, for the job's time as queued, while it is booked and reminders are on; an early reminder only for the job's start as queued, before the day before, while it is booked, still qualifies, and early reminders are on; a review request only while its job is completed, its **Request Google review** is checked, the customer's **Request Google review** is on, review requests are on, and the customer had none sent in the last 90 days; a payment link only while its job isn't canceled and is owed something; a receipt only while its page exists.
5. **No duplicate:** the same kind of text for the same job goes once, unless its details changed. The receipt is the exception: someone sends each one, and may send it again.
6. **Quiet hours,** 8 PM to 8 AM Eastern (the settings `TEXTS_QUIET_START` and `TEXTS_QUIET_END`), by what caused the text and its template's rule ([decision 0142](../decisions/0142-quiet-hours-by-trigger.md), [below](#quiet-hours-by-trigger)).

Quo has no way to tell a send it has seen before, so the worker never simply repeats one: it records each attempt before calling Quo, and after a timeout or a server error it asks Quo whether a text with the same words went to the number since the attempt, and records it as sent if so. Quo allows 10 calls a second; a rate-limited send is tried twice more at once, then waits, 30 seconds doubling up to 15 minutes, for 8 tries in all, and then fails. A text Quo refuses fails with Quo's reason, such as "A2P 10DLC registration not approved". Quo's webhook then reports each text delivered, failed or undelivered.

### Quiet hours by trigger

Each outgoing text records what caused it, its trigger, shown on the job's **Texts** as "Caused by: …" ([decision 0142](../decisions/0142-quiet-hours-by-trigger.md)):

- **The customer, right then:** their website booking, which queues the confirmation request or, for a known customer, the booking confirmation; their YES reply, which queues the booking confirmation; their HELP or START, with that reply's switch on.
- **Someone in the control app:** a booking, change or cancellation made there, a quote, offline or second-vehicle request a manager books, On my way, and **Resend**.
- **The scheduler:** the reminder, the early reminder and the review request.

Each template's rule, `quiet_hours` in `data/message-templates.yaml`, is fixed. It decides with the trigger:

| Rule | Texts | In quiet hours |
| --- | --- | --- |
| `wait` | Change notice, cancellation notices, reminder, early reminder, review request, updated estimate | Waits until they end, whatever caused it |
| `customer` | Confirmation request, booking confirmation | Goes at once when the customer caused it; otherwise waits |
| `send` | Reply to HELP, reply to START, On my way, payment link, receipt | Goes at once |

So a new customer who books at 9 PM gets the confirmation request at once and can reply YES, and the booking confirmation for that YES goes at once too. The same booking confirmation from a booking a manager makes in the control app at 9 PM waits until 8 AM. A text the customer caused counts as "right then" for an hour: one that didn't go within an hour of being queued, because the calendar worker was stopped, waits for quiet hours to end. **Resend** is caused by staff, so a resent booking confirmation or change notice waits too.

A text that failed or wasn't sent has **Resend** on the job's page. A text still queued 30 minutes after it was due, quiet hours not counted, goes on **Alerts**, under **System**: usually the calendar worker is stopped, or the Quo key is missing or refused. The control app holds neither Quo secret, so the Texts screen shows what the services that hold them recorded: the calendar worker's check of the key every 15 minutes, and whether each webhook delivery's signature verified. A reading gone stale goes on **Alerts** too ([decision 0135](../decisions/0135-quo-status-from-the-services-that-hold-the-secrets.md)). Text bodies are customer data: they are kept in the database and shown in the control app, never written to a log or the repository. The setup is in [../operations/texting-through-quo.md](../operations/texting-through-quo.md).

## Replies from customers

Quo sends each reply to the business number to the public API's webhook ([public-api.md](public-api.md#quos-webhook-post-webhooksquo)), which keeps it as a received message on the customer's record and acts on it:

| The customer texts | What happens |
| --- | --- |
| HELP | Saved on the customer's record. The carrier sends its own standard reply. The system's **Reply to HELP** goes too, at once, only while its switch is on ([below](#the-carriers-keywords)). It goes on **Alerts**, under **Messages**, as "Replied HELP", with **Done**, and **Open in Quo** on its detail, in case they need a person ([decision 0148](../decisions/0148-notification-settings-and-one-way-to-notify.md)). |
| STOP, STOPALL, UNSUBSCRIBE, CANCEL, END or QUIT | Every consent the number's customers have is withdrawn, recorded with when and the keyword as its source ("Text keyword", "Replied STOP"), and nothing more is sent to the number. The carrier sends its own opt-out confirmation, and the system never answers: nothing may follow it. It goes on **Alerts**, under **Messages**, as "Replied STOP" with **Done**; tapping it shows the customer, their next appointment, **Open in Quo** and the call and text buttons, since a customer may mean "cancel my appointment" ([decision 0139](../decisions/0139-reply-stop-to-stop-texts-and-stop-on-needs-you.md)). CANCEL's item is "Texted CANCEL": it says they opted out of texts by texting CANCEL and may mean an appointment, and shows their next booked job, so the owner knows to call. The system treats every one only as a text opt-out and never cancels anything. |
| START or UNSTOP | The opt-out is cleared, and each of the number's customers has appointment-text consent recorded as given again, with when and the keyword as its source, since the carrier delivers texts again from then on. A follow-up consent comes back only if a keyword withdrew it. The carrier sends its own reply; the system's **Reply to START** goes too, at once, only while its switch is on. It goes on **Alerts**, under **Messages**, as "Replied START", with **Done** ([decision 0162](../decisions/0162-the-carriers-keywords.md)). |
| YES, Y or CONFIRM, in any case, punctuation ignored ("yes!", "Y.", "Confirm") | The soonest unconfirmed job for the number is confirmed, recorded as confirmed by text reply, and its booking confirmation is queued. A second unconfirmed job stays as it is until the next YES. But when none of the number's customers has appointment-text consent, the app never texted them, so the YES most likely answers the consent question the owner texted by hand: no job is confirmed, and it goes on **Alerts**, under **Messages**, for everyone and with a push, as "Replied YES". Its **Record consent** button opens Text consent with "Replied yes by text" and the reply's time filled in; the owner checks it and presses Save, which takes it off ([decision 0165](../decisions/0165-how-each-customer-agreed-to-texts.md)). |
| Anything else, or a YES with no job to confirm | **Alerts** lists it under **Messages** as "Customer replied", with **Done**; tapping it shows the words, the customer and **Open in Quo**, for people with **SMS text notifications** on, who also get a push ([decision 0148](../decisions/0148-notification-settings-and-one-way-to-notify.md)). Answer from the Quo app, then tap **Done**. The system never answers free text. It is saved on the customer's record either way. |

### The carrier's keywords

Quo support confirmed on 2026-12-08 that the carrier sends its own automated reply, in standard wording that can't be changed, when a customer texts one of these as a single-word reply ([decision 0162](../decisions/0162-the-carriers-keywords.md)). The list is in [data/message-templates.yaml](../../data/message-templates.yaml), under `carrier_keywords`.

| Kind | Keywords | The carrier's reply | The system's own reply |
| --- | --- | --- | --- |
| Help | HELP | Its standard help reply | **Reply to HELP**, only with its switch on |
| Opt-out | STOP, STOPALL, UNSUBSCRIBE, CANCEL, END, QUIT | Its standard opt-out confirmation | Never: nothing may follow the opt-out confirmation |
| Opt-in (resubscribe) | START, UNSTOP | Its standard resubscribe reply | **Reply to START**, only with its switch on |

- **Only the whole text counts:** exactly one of these words, in any letter case, with only spaces around it. "stop", "Stop" and " STOP " are keywords; "Please stop by at 9", "Stop." and "cancel my appointment" are ordinary texts, which go on **Alerts** as "Customer replied" and change nothing. The system's consent so always matches what the carrier will deliver.
- **The switches** are on **More, Texts**, in **Timing**, under **Keyword replies**, and only a manager changes them. Both are off by default, existing installs included, since the carrier already answers: with a switch on, the customer gets two replies. Off, nothing is sent; the record and the **Alerts** item still happen. On, one reply, sent at once. The screen notes that the system never answers an opt-out keyword.
- **Every keyword is saved** on the customer's record and goes on **Alerts**, whatever the switches say and whatever the **SMS text notifications** setting.

Quo's help center gave its opt-out and resubscribe wording as (support.quo.com, "Opt-out", read 2026-11-25):

| Keywords | Quo's reply |
| --- | --- |
| STOP, STOPALL, UNSUBSCRIBE, CANCEL, END, QUIT | You have successfully been unsubscribed. You will not receive any more messages from this number. Reply START to resubscribe. |
| START, UNSTOP | You have successfully been re-subscribed to messages from this number. Reply HELP for help. Reply STOP to unsubscribe. Msg&Data Rates May Apply. |

Quo's opt-out covers every Quo number on the account. A text Quo refuses because the number opted out with Quo, for example by replying STOP to another of the account's numbers, isn't sent, and the number is recorded as having texted STOP.

## The confirmation request

A website booking from a number that matches no customer with a completed job holds its time but starts unconfirmed ([decision 0112](../decisions/0112-confirming-bookings-from-new-customers.md), [booking-flow.md](booking-flow.md#confirming-a-new-customers-booking)). With text consent, the booking queues this text:

> Dixie Detail: Please confirm your {service} on {date} at {time}. Reply YES to confirm, or call or text (423) 380-9120 to change it. Reply STOP to stop texts.

For example, "Dixie Detail: Please confirm your Full Detail on Thursday, Dec 3 at 8:00 AM. Reply YES to confirm, …". The service is the job's main service, and the day and time are in Eastern time.

- **A reply of YES, Y or CONFIRM** confirms the soonest unconfirmed job for that number, as above, and sends the booking confirmation.
- **A confirmation request that can't go,** because texts are off or in test mode, the number replied STOP, there is no consent, or Quo refuses it, and **one Quo reports undelivered,** puts the job on **Alerts** at once as "Call to confirm", with the call links and **Mark confirmed** (review finding H1).
- **A queued request whose job is no longer unconfirmed,** because it was canceled or a manager marked it confirmed first, is not sent.

Without text consent nothing is queued: the job goes on **Alerts** as "Call to confirm".

## What registration needs

- The legal name exactly as on the EIN letter, including "LLC", and the address the IRS has on file.
- A live website showing business details and contact information.
- Consent wording next to the submit button of every form that collects a phone number, linking to the privacy policy.
- A point of contact using the owner's personal cell number, not a VoIP number, and an email at the business domain if possible.
- The message types to be sent, below. No promotional type.

## Quo registration answers

The answers for the registration form, as of 2026-11-18 ([decision 0108](../decisions/0108-one-text-consent.md)), with the opt-in for existing customers added on 2026-12-08 ([decision 0165](../decisions/0165-how-each-customer-agreed-to-texts.md)). They replace the earlier drafts in the doc "Dixie Detail: Privacy Policy, Text Terms and Quo Registration Answers".

**How you use text messaging:**

> Dixie Detail LLC is a mobile car detailing business in southeast Tennessee. We text customers who book a detailing appointment and agree to receive texts. Messages include booking confirmations, requests to confirm a new booking, appointment reminders with preparation details, arrival updates on the day of service, payment links and receipts, replies to customer questions, and one review request after the service. We do not send marketing or promotional texts. Customers can reply STOP at any time to opt out.

**How customers opt in:**

> Customers opt in on our website when they book an appointment or request a quote. The form has one unchecked checkbox next to the submit button stating that they agree to receive text messages from Dixie Detail about their appointment, including confirmations, reminders, arrival updates, payment links, receipts and a review request after the service; that message frequency varies; that message and data rates may apply; and that they can reply STOP to opt out or HELP for help, with links to our Privacy Policy and Text Message Terms. Checking the box is not required to book. Customers who book by phone, and existing customers, are asked the same consent question in person, by phone, or by text in their existing conversation with our business number: "Is it okay if we text you at this number about your appointment, like confirmations, reminders and a review request afterward? You can reply STOP at any time." Only a yes to that question counts; an earlier conversation alone is never treated as consent. We record each answer in the customer record with how it was given (in person or by phone, or by text reply), when, the exact wording and its version, and who recorded it. Consent is not a condition of purchase.

**Message types to select:** appointment confirmations and reminders, customer care, payment and receipt notices, and review requests. Not promotional.

**Sample messages:** the booking confirmation, confirmation request, reminder, "on my way", payment link and review request templates in [data/message-templates.yaml](../../data/message-templates.yaml), as they are now in the control app, in **Wording** on **More, Texts**: only the confirmation request, booking confirmation and reminder carry the STOP line, "Reply STOP to stop texts." (decisions 0133 and 0139). The "time for your next detail" sample is dropped. The confirmation request sample:

> Dixie Detail: Please confirm your Full Detail on Thursday, Dec 3 at 8:00 AM. Reply YES to confirm, or call or text (423) 380-9120 to change it. Reply STOP to stop texts.

The consent checkbox wording does not change for it: "confirmations" already covers a request to confirm (decision 0112).

**HELP reply:** the carrier's standard help reply, which it sends by itself and which can't be changed (Quo support, 2026-12-08, [decision 0162](../decisions/0162-the-carriers-keywords.md)). The system's own **Reply to HELP** is off by default; if the owner turns it on, it follows the carrier's reply:

> Dixie Detail: How can we help? Reply here or call (423) 380-9120 or email support@dixiedetail.com. Message and data rates may apply. Reply STOP to opt out.

**Opt-out reply:** the carrier's standard opt-out confirmation, which can't be customized (Quo support, 2026-12-08). The system sends nothing after it, and an opt-out keyword goes on **Alerts** so someone calls about any booked job, CANCEL above all ([decision 0139](../decisions/0139-reply-stop-to-stop-texts-and-stop-on-needs-you.md)).

## Published policy pages

- Privacy Policy: https://dixiedetail.com/privacy-policy/
- Text Message Terms: https://dixiedetail.com/sms-terms/

Both are linked in the footer and open to search engines. The new website carries both pages at the same addresses as the old one, in effect since the launch on 2026-12-07.
