---
title: Data model
summary: The records the database holds across all nine business areas, as built in Phase 1, with a diagram of the main records and what each one is for.
audience: [owner, developer]
visibility: internal
status: current
updated: 2026-12-29
tags: [data-model, database, phase-1]
related: [docs/decisions/0175-quo-contacts-after-the-probe.md, docs/decisions/0168-current-and-previous-records-and-the-catalog-on-the-vehicle-screen.md, docs/decisions/0144-recording-payments-and-stripe-pay-links.md, docs/decisions/0145-matching-tap-to-pay-payments.md, docs/decisions/0142-quiet-hours-by-trigger.md, docs/decisions/0141-the-day-of-a-job.md, docs/decisions/0140-push-notifications-in-the-control-app.md, docs/decisions/0136-the-reminder-and-the-review-request.md, docs/decisions/0135-quo-status-from-the-services-that-hold-the-secrets.md, docs/decisions/0134-text-parts-counted-by-encoding.md, docs/decisions/0133-texting-through-quo.md, docs/decisions/0105-the-website-on-cloudflare-pages.md, docs/decisions/0103-service-levels-for-interior-work-and-level-3-by-quote.md, docs/decisions/0094-how-the-availability-check-places-and-shares.md, docs/decisions/0077-linking-vehicles-to-the-catalog.md, docs/decisions/0079-approval-list.md, docs/decisions/0076-catalog-screens-in-the-control-app.md, docs/reference/vehicle-catalog.md, docs/reference/vehicle-classification.md, docs/decisions/0071-vehicle-facts-per-model-year-and-source.md, docs/decisions/0073-classification-per-model-year.md, docs/decisions/0061-staff-authorized-per-service.md, docs/decisions/0056-scheduling-rules-are-settings.md, docs/decisions/0059-quoted-price-is-price-of-record.md, docs/decisions/0062-arrival-and-departure-by-one-tap.md, docs/reference/pricing.md, docs/reference/pricebook-changes.md, docs/reference/returning-customers.md, docs/reference/payments.md, docs/reference/bookkeeping-gnucash.md, docs/decisions/0033-pricebook-versions-and-line-snapshots.md]
---

# Data model

This page describes the database as the Phase 1 code builds it. The models live in the Django apps under `app/`, one app per area, and the code is the authority: if this page and the code disagree, the code is right and this page needs fixing. The tables exist, but the screens to fill them and the import that loads them come later in Phase 1 and in later phases.

## The main records

```mermaid
erDiagram
    Customer ||--o{ SecondContact : "has"
    Customer ||--o{ Address : "has"
    Customer ||--o{ Consent : "gave"
    Customer ||--o{ Vehicle : "owns"
    Customer ||--o{ Appointment : "books"
    VehicleClass ||--o{ SizeVariant : "is split into"
    VehicleModel ||--o{ VehicleModelYear : "has facts in"
    VehicleModel ||--o{ ModelYearSize : "has a box volume in"
    VehicleModel ||--o{ ModelYearClassification : "is classed by"
    VehicleModel ||--o{ ModelOverride : "is overridden by"
    VehicleModel ||--o{ ReviewDecision : "is settled by"
    ClassificationChange ||--o{ ClassificationEffect : "changed"
    VehicleModel ||--o{ ModelApproval : "is approved by"
    ClassificationRule |o--o{ ModelYearClassification : "gives"
    VehicleClass ||--o{ ModelYearClassification : "is given to"
    VehicleModel |o--o{ Vehicle : "is the model of"
    VehicleClass ||--o{ Vehicle : "prices"
    SizeVariant |o--o{ Vehicle : "sizes"
    SizeVariant |o--o{ Price : "sizes"
    Vehicle ||--o{ Appointment : "worked on in"
    Address ||--o{ Appointment : "is the place of"
    Appointment ||--o{ AppointmentLine : "is priced by"
    Appointment ||--o{ Payment : "is paid by"
    Appointment ||--o{ Assignment : "is staffed by"
    StaffMember ||--o{ Assignment : "works"
    StaffPayout |o--o{ Assignment : "settles"
    PricebookVersion ||--o{ Price : "holds"
    Service ||--o{ Price : "is priced by"
    VehicleClass ||--o{ Price : "sets"
    PricebookVersion |o--o{ AppointmentLine : "was the source of"
    PricebookVersion ||--o{ Quote : "prices"
    Quote ||--o{ QuoteLine : "is priced by"
    Quote |o--o| Appointment : "is booked as"
    Promotion |o--o{ AppointmentLine : "discounts"
    Customer ||--o{ CustomerPriceRule : "has its own pricing in"
    CustomerPriceRule |o--o{ AppointmentLine : "discounts"
    Payment ||--o{ Refund : "is returned by"
    Customer ||--o{ GiftCard : "buys"
    GiftCard |o--o{ Payment : "pays part of"
    ExportBatch |o--o{ Payment : "exported"
```

## Customers and vehicles

The `customers` and `vehicles` apps.

- **Customer** holds a name, company, mobile number, email, where the customer came from, notes, **Request Google review** (on unless they already left one, decision 0163), and **Keep out of Quo** (off unless a manager keeps the customer and their second contacts out of Quo's contacts, decision 0174). Some imported customers have no number; they are kept.
- **Second contact** holds another person's own name and number on a customer's record, such as a spouse. A booking under that number matches the customer. See [../reference/returning-customers.md](../reference/returning-customers.md).
- **Address** holds a service address: its parts, coordinates, county, Google place ID, and how and when it was verified (a Google place, the Census geocoder, a Google address search, or a location set by hand, with who set it; decisions 0090 and 0092). It stores its tax jurisdiction, with a flag and a note when it took its county's rate or has no rate. Changing a part of a verified address clears its verification (decision 0090). An imported address keeps an import key naming the Baserow customer it came from. An address outside the service area that the owner has allowed is marked as an approved out-of-area address. An address the customer no longer uses is marked Previous (its active flag off): it stays on its jobs but is left out of booking and quiet matching (decision 0168).
- **Consent** holds one answer to a text consent question: appointment texts, which from 2026-11-18 also cover one review request after the service, or follow-up, kept for answers recorded before then and no longer collected (decision 0108); yes or no, the number, where it was given (web form, phone, text reply or import) and the wording version, with the exact words shown for an answer from the website ([data/consent-wording.yaml](../../data/consent-wording.yaml)). Answers are never edited. A STOP reply adds a "no", so the latest answer counts and the whole history stays. See [../reference/text-messages.md](../reference/text-messages.md).
- **Vehicle class** is a group of vehicles that share prices, with its settings: what its size variant measures (seat rows, cab style or none; doors for the retired car class), whether customers book it online or ask for a quote, its photo card's caption, example models and photo, and whether it is pending: made for a pricebook draft and not offered until `apply_size_classes` publishes it (decision 0083). Each class also records its price basis: the fixed price list, the only one built, which leaves room for another way of pricing, such as per foot of length (decision 0060). There are eight size-based classes, Motorcycles among them (decisions 0072 and 0082), and the four retired body-type classes, listed in [data/vehicle-classes.yaml](../../data/vehicle-classes.yaml).
- **Size variant** is one size within a vehicle class, such as "two doors" or "three rows", with the number used in the price matrix's size column. A class with no size variants, such as motorcycles, has a single price per service.
- **Vehicle model** is a make and model a customer picks, such as Toyota RAV4, over a range of model years, with its vehicle type (car, truck or van, or motorcycle), a flag set when the booking form asks the size for any of its model years, and where it came from (EPA, NHTSA or the owner). The vehicle data import fills these and never changes one whose source is the owner ([../reference/vehicle-catalog.md](../reference/vehicle-catalog.md), decision 0071).
- **Model-year facts** are one source's facts about one model year of a vehicle model: the EPA size classes, drives, body styles, cab styles, seat rows and the source's vehicle types as lists, and passenger and luggage volume, GVWR, curb weight, length, width, height and wheelbase as a lowest and highest value across the source's rows, with the source's own ids, how the source's rows spread across each fact (for the majority rule, decision 0074), and when the record was first and last seen. Each source (EPA, vPIC, the Canadian specifications, the third-row list or the owner) has its own record, so no source overwrites another, and no import touches the owner's.
- **Model-year size** is one model year's box volume in cubic feet, from the median trim's length, width and height, or, with no dimensions, the nearest measured model year's, which it names. `classify_vehicles` and `apply_size_classes` save it each time they apply the rules (decision 0082).
- **Vehicle data import run** records one run of the vehicle data import for one source: start, end, whether it was a dry run, its counts and its result.
- **Classification rule** is one rule of the ordered list that classifies model years: a position, a name, its conditions on stored facts, the vehicle class it gives, whether it is active, and, for a launch rule, the entry in data/size-classes.yaml it was made from, so an unedited one follows the file (decisions 0060 and 0074, [../reference/vehicle-classification.md](../reference/vehicle-classification.md)). Classification rules, model overrides, review queue decisions and model approvals are **archived**, not deleted, when the scheme they belong to is replaced: an archived record keeps the date it was archived, stays for history and is no longer used (decision 0083).
- **Model override** is the owner's vehicle class for a vehicle model, for all its years or a range of them, which beats every rule. It fixes the size variant, always asks it, or leaves it to the facts, and records who set it, when, and a note.
- **Review queue decision** is the owner's answer to one model year in the review queue: a vehicle class with its size fixed, always asked or from the facts, or the photo cards, with who decided, when and a note. A model override beats it; it beats the rules (decision 0076).
- **Model-year classification** is a model year's vehicle class and size variant, or that the size is asked, as the rules, overrides and decisions were last applied, with the rule, override or decision behind it, or the year whose class it takes while the EPA has not published it (decision 0075). One waiting in the review queue has the reasons, the kind of each for filtering, and a suggested class and size, and keeps an earlier class while it waits (decision 0073).
- **Classification change** logs each change to classification, from the control app or a `classify_vehicles` run: its kind, a sentence saying what it was, who made it and when, and the model it was for. Each **classification effect** is one model year it changed, with its class and size before and after, so a model's screen shows every change that reached it (decision 0076). Its kinds include `link_vehicles` runs, a vehicle taking the catalog's class, and approvals (decision 0077).
- **Model approval** is the owner's approval of one year range of a vehicle model on the approval list: the years, the class, size and "how" line as approved, who approved it and when, and a note. A later change that alters the range clears it, with when and which change (decision 0079). The approvals given for the body-type classes were archived when the list started over (decision 0083).
- **Vehicle** belongs to a customer, with year, make, model, color, vehicle class and size variant, and the catalog model `link_vehicles` links it to (decision 0077). A per-vehicle override, such as for a lifted vehicle, marks the class and size variant as set by hand, with who set them, when and a note; it beats the model override and the rules. It is named with its color wherever it is listed or picked, as in "2019 Honda Accord, silver" (decision 0067). A vehicle recorded with no year that took its model's newest generation's class is flagged so the year is confirmed at its next visit (decision 0083). Any of those may be missing on older records. The vehicle is kept and its missing details are listed to fill in. A size variant counts as missing only when the class has size variants. A vehicle the customer no longer has is marked Retired (its active flag off): it stays on its jobs but is left out of quiet matching and the booking form (decisions 0101 and 0168). A vehicle added in the control app, or whose year, make or model change there, takes its class and size from the catalog and is linked to its catalog model (decision 0168).

**Vehicle classes and size variants are records, not choices in code.** Adding, renaming or retiring one is done in the database and needs no code change or migration. A new class gets its prices in the next pricebook version. Nothing is deleted: a retired class or size variant is kept for history, cannot be priced again, and every past job keeps the name and size it was booked under.

## Pricebook and promotions

The `pricebook` and `promotions` apps. Prices are loaded from [data/price-matrix.csv](../../data/price-matrix.csv) by the `load_pricebook` command and never written in code. The pricing engine in `pricebook/pricing.py` is the only code that works out a price (decision 0059).

- **Pricebook version** is a numbered state of the pricebook: a draft while the owner edits it, then published with an effective date. A published version, and everything in it, can never be changed or deleted; a change is a new draft that becomes the next version (decision 0033).
- **Service** holds a service's name, kind (main service, add-on, maintenance plan or custom line), description, whether customers can book it online, whether it is on the price list, and its default crew size. Past services such as PPF Removal are kept off the price list.
- **Price** is one cell of the price matrix in one version: a service's price and one-person service hours, to three decimal places (setup and breakdown not included, decision 0058) for a vehicle class and, where it matters, a size variant of that class. A class with no size variants, or a service that ignores size, has one price per class.
- **Derived price rule** prices a service as a percentage of another for the same vehicle class and size variant, and gives it a percentage of that service's one-person hours, exact. Quarterly Maintenance is 80% of the Full Detail price with 100% of its hours, and Monthly Maintenance 50% with 75% (decision 0161), stored as rules rather than prices, so a Full Detail change moves both. See [../reference/pricing.md](../reference/pricing.md).
- **Condition level** holds each of the three condition levels with the percentage it adds, in each version, and whether it is booked by quote (Level 3), with no price. The same percentage adds to the main service's price and to its service time (decisions 0065 and 0103).
- **Condition service** names a service that takes a condition level in a version: Full Detail and Interior Only (decision 0103). Every other service has none.
- **Add-on fit** names an add-on and a service it goes with in a version (decision 0106). An add-on goes only with the services listed for it; the versions published before 2026-11-18 list every add-on with every main service and maintenance plan, the rule they were published with.
- **Pricing rules** holds a version's two-person time factor, service-time rounding and full-day threshold, which counts one-person time on site.
- **Quote** is a priced job issued by the server before booking, the price of record (decision 0059): the service, vehicle class, size variant, condition level, add-ons, promotions and crew size asked for; the pricebook version; the total before tax; the tax line for its service address: the taxable amount, the jurisdiction, the state and local rates, each tax, their sum and a flag when the rate needs checking (decision 0090); the total; the one-person service hours; and the setup, service, breakdown and time-on-site minutes, with the full-day flag; and whether the owner priced it by hand, for a quote request or a job at a level booked by quote, which no pricebook change re-prices (decision 0103). A **quote line** holds each priced line. A quote never changes once issued, and its lines become an appointment's lines exactly when it is booked.
- **Promotion** is a named offer, such as Friends & Family, Multi-Vehicle or a seasonal offer. It is a percentage off, a dollar amount off, a fixed price, or a free voucher. A **voucher** must have a code; its dollar value comes off the job as a promotion line, never more than the job's price (decision 0054). It can have dates, a promo code, a website banner, and the services it applies to. A percentage or dollar promotion with both dates, at least one service and no promo code applies by itself to every price set while it runs, on the website and in the control app; the `on_website` field decides nothing (decision 0189). Its change history, services included, gives its terms on any past day.
- **Customer price rule** is a customer's own price for some services, such as a grandfathered price (decision 0171): its customer, a name shown on the job's line, its kind (percentage off, amount off or set price) and value, the services it covers (a set price covers exactly one), all of the customer's vehicles or chosen ones, optional start and end dates, a note, who added it and when. Its change history includes its services and vehicles. A rule used on a job is never deleted, only ended. Quote and appointment lines of kind "customer pricing" link to the rule that gave them.

## Appointments

The `appointments` app.

- **Appointment** is one job: a customer, a vehicle, a service address and a start (arrival) time, with its status (requested, booked, completed or canceled), where it came from (website, owner or import), crew size, its setup, service and breakdown minutes as booked (decision 0056), the drive from the home base in minutes, worked out at booking and marked when it is an estimate (decision 0091), the quote it was booked from, preferred payment method, and its calendar key, from which its Jobs calendar events' IDs are made, with the job event's ID once written (decision 0098). A price typed after tax keeps the total typed (`typed_total`, decision 0177), for the cent the two taxes' rounding can leave; its tax is never stored. Its change history's reason is text of any length: what changed, the price and time before and after, and the reason (decision 0188). A website booking has a reference the customer is given, such as "B7K4M9P2". A **test record** flag, also on customers, marks records from the smoke test or a test number: kept off the Jobs calendar and deleted by `delete_test_records` (decision 0100). A canceled job keeps who canceled (the customer or Dixie Detail), the user who pressed the button and when; the notice given is the time from then to its start. These are empty on jobs canceled before they were kept and on imported canceled jobs (decision 0095). Each job is **confirmed** or **unconfirmed** (decision 0112): a new customer's website booking starts unconfirmed, with the reason (waiting for a text reply, or call to confirm), and a confirmed job keeps how it was confirmed (known customer, booked in the control app, text reply, or marked by a manager), when, by whom and an optional note. Jobs from before confirmations were recorded are confirmed, with how and when empty. Its total before tax is the sum of its lines, and its time on site the sum of its three times. Imported jobs may have no times. **Don't ask for a review**, set by a manager, means the job sends no review request (decision 0136). The morning drive refresh records where the drive was last measured from (the home base, a start point or the previous job), when, and a note when it changed by more than the setting. **Arrived** and **Departed** each keep their time, how they were recorded (from the notification, on the job screen, edited or automatic) and, from a job-screen tap with location allowed, the distance from the job's address in meters; never coordinates. A **visit time edit** logs each change by hand to either, with the time before and after, who and when (decision 0141). **Paid** is when its balance was paid in full, empty while anything is owed (decision 0144). **Don't use customer pricing for this job**, set by a manager with a reason, keeps the customer's pricing rules off the job; a website booking re-quoted with them keeps the **website quote**; and **customer pricing pending** marks a flagged website booking whose customer has rules, until the match is settled (decision 0171).
- **Appointment line** is the line snapshot (decision 0033). Each priced item on a job is copied onto the appointment when it is booked, from its quote: the description, amount, one-person service hours, the vehicle class name and size variant (number and label) as booked, the condition level, and the pricebook version it came from. A later pricebook change, or renaming or retiring a vehicle class or size variant, cannot alter it. One appointment has several lines: a main service, its add-ons, the condition adjustment, any promotion or customer pricing line (decision 0171), and any of these:
  - an **on-site adjustment**, when the final price differs from the list price, always with a reason;
  - a **no charge** line, when a job is given as a gift, with a reason, bringing the total to zero;
  - a **custom line**, such as Misc Services, at a price the owner sets.
- **Recurring series** ties repeating Monthly or Quarterly Maintenance visits for one vehicle together.
- **Match flag** records a difference in name, address or vehicle between a website booking and the customer it was quietly matched to (decision 0034): both versions, the address or vehicle the booking added, the record's addresses or vehicles it is compared with, whether it is about identical vehicles told apart by color (decision 0067), and which of the four actions the owner chose, with a note of what it did, who and when (decision 0101). A website booking's appointment also keeps how matching placed it: the name and vehicle as typed, whether it matched, and the address, vehicle and consent records the booking added.
- **Repricing decision** logs the owner's choice for a booked job when a pricebook version is published: keep the booked price, use the new price, or a custom amount, with both amounts; and, where the version changes the job's service time, take the new time or keep the booked time, with the old and new time on site (decision 0161).

## Billing and sales tax

The `billing` app. Every amount of money is an exact decimal (decision 0047).

- **Payment** is money, or goods in a trade, received for an appointment: the method, the amount toward the job, the tip, when it was paid, a reference such as a check number, Stripe's fee and the net for a Stripe payment, with its Stripe charge ID, and who recorded it. A job paid two ways, or in parts, has a payment for each, except an imported payment split between two methods whose amounts were never recorded: it is one payment with a split method (decision 0066). An imported payment keeps an import key naming its Bookkeeping row. A gift card or other prepayment is a payment recorded before the job. An imported tip can be negative: the Baserow history recorded a short payment that way; a new payment's tip never is, and a short payment leaves a balance (decision 0144). A trade must say what goods were received, and its amount is their value. See [../reference/payments.md](../reference/payments.md).
- **Gift card** is a dollar balance sold in advance, sales tax included, with a code such as DD-7KQ4-M9XP, the buyer, an optional recipient and the sale: when, how the buyer paid, its reference, who sold it and, for a Tap to Pay sale, Stripe's fee and net, with the Stripe charge pointing to the card. Its balance is the amount sold less the gift-card payments made from it, plus any refund of one, which goes back onto the card. Paying with a card uses as much of the balance as the bill needs and never takes it below zero, so the rest of the bill becomes a second payment by another method. A void records who, when, the reason, the balance it released and how that went back to the buyer, if it did, with an export batch of its own; a voided card has no balance. Gift cards keep change history. The one imported gift-card job has a gift-card payment with no card (decisions 0054 and 0146).
- **Payment methods** are card, Cash App Pay, Cash App to the owner's $cashtag, Venmo, PayPal, cash, bitcoin, check, trade and gift card. Check and trade are owner-only and never offered on the website (decision 0053).
- **There is no invoice record.** A job's receipt, which is also its invoice, is worked out from the job, its lines, tax and payments each time it is opened (decision 0190).
- **Refund** holds an amount returned on a payment, the tax refunded, the reason, who recorded it, and Stripe's refund ID for one made in Stripe (decision 0144).
- **Stripe charge** is one successful Stripe payment: its charge, PaymentIntent and Checkout session IDs, whether it came from a pay link, Tap to Pay or elsewhere, the amount, Stripe's fee and the net, the method and wallet, the card's brand and last four digits, when it was paid, whether it arrived before the launch, the payment it became once matched, refunds that came before it was, and when and why it was set aside as not for a job here (decision 0145).
- **Stripe event** is the ID of each Stripe webhook event handled, so one sent again is handled once.
- **Pay link** is a job's short code, one per job, for its payment link and its receipt page (decision 0190), with the last Checkout session made for it, its amount and when it expires (decision 0144), and when the customer last came back from paying with a balance still showing, so Stripe gone quiet shows on Alerts (decision 0156).
- **Card wait** is a job waiting for a Tap to Pay payment: who started it and when, the balance then, when it ends, and the payments passed over as not this one (decision 0145).
- **Payment settings** is one row: the days before an unpaid job goes on Alerts, with change history.
- **Tax jurisdiction** is a state, a county's unincorporated area or a city, with the Department of Revenue's situs code and its county. A state outside Tennessee, such as Georgia, is one jurisdiction with the per-state rate.
- **Tax rate** is a jurisdiction's state and local rates from a start date. A rate found changed waits for the owner's approval and is used only once approved; a rejected one is kept. A job is taxed at the approved rate in effect on the day of service. Rates keep their change history.
- **Tax boundary** is a Tennessee jurisdiction's area from the state's data, as a GeoJSON polygon with its bounding box, used to match an address's coordinates to its jurisdiction (decision 0090). See [../reference/sales-tax.md](../reference/sales-tax.md).

## Locations and outside calls

The `geo` app.

- **Location settings** is a single record, with change history: the home base (the owner's home, where drive times start), Google's daily caps, the drive-time estimate's road factor and speed, how long drive times are cached, and the tax sourcing rule.
- **API usage** counts the calls made to Google Place Details, Google Text Search, Google Routes and the Census geocoder per Pacific day, with the calls refused at a cap (decision 0091).
- **Drive time** caches a drive time from Google by its two points and the hour of the day. Estimates are never cached.

## Scheduling

The `scheduling` app. Every scheduling rule is a setting (decision 0056), seeded from [data/booking-rules.yaml](../../data/booking-rules.yaml) the first time it is read. See [../reference/scheduling-and-calendars.md](../reference/scheduling-and-calendars.md).

- **Scheduling settings** is a single record, with change history: the lead time in hours or days (decision 0158), the website and control app scheduling windows, each in days or months (decision 0172), setup and breakdown minutes for one person, the time-on-site rounding, the minimum buffer before a second job and the rounding of its start, the Time Off buffer, how often Time Off is copied and when its copy counts as old, and the time-to-leave buffer added to the drive time for the Drive to job block (decision 0098), and the default staff member assigned to every new booking (decision 0107).
- **Open weekday** is one weekday's record, with change history: open or closed, its Open and Close times and its Latest start; the first job starts every half hour from Open to the Latest start (decision 0158). A day holds at most two jobs, of any services, fixed in the code; the Shared service record is gone.
- **Date exception** is one entry of [Closed days](../reference/closed-days.md): a date or a range closed all day, every year if it repeats, or one date open with different hours and its own Latest start; with a private reason, a note for customers and change history. It replaces the unused day closure record.
- **Time Off event** is the local copy of one event that blocks time: an event on the Dixie Detail Time Off calendar, or one added to the Jobs calendar by hand, and which of the two. It is all day over a range of dates, or timed; a repeating event has one copy per visit. It keeps the event's title, Google event ID and link. The calendar sync replaces the copies at each check (decision 0098), except Time Off that is over, which stays for the schedule (decision 0167).

## Public API

The `publicapi` app keeps what the website sends and is given ([../reference/public-api.md](../reference/public-api.md), decisions 0099 and 0100).

- **Verified place** is an address picked on the website and looked up by the server: its parts, location, county, tax jurisdiction and the owner's approved out-of-area address it matched, if any. Only places in the service area are kept; the website refers to one by a random token.
- **Web quote** wraps a pricebook quote issued to the website: its unguessable number, when it expires, its place, and the vehicle as the customer entered it (year, make and model, or a photo card) with the answer to the size question.
- **Quote request** is a job the site can't price: the customer, the service address, the vehicle as typed with its class, size and the vehicle record matching gave it, the service or "Not sure", the condition level and add-ons wanted (decision 0103), the description, the preferred days; for one sent while the website couldn't reach the server, the website's request id, the address as typed when it couldn't be checked and any problem noted (decision 0105); its status (new, price sent, booked, declined, done or canceled) and when it closed, the owner's hand-priced quote with who priced it and when, the crew checked when it was priced, assigned when it is booked (decision 0107), the reason when declined, the job booked from it, and when its photos were deleted and how many.
- **Quote photo** is one cleaned JPEG: its random file name, size, the upload session it came in and the request it belongs to.
- **Upload session** lets photos upload one by one before a request is sent, for 6 hours after a Turnstile check.
- **Time request** is an offline "request a time" form replayed by Cloudflare: the website's request id, the customer, address (or, when Google's suggestions were down, the address as typed, kept unchecked), preferred time, what was entered, the total and pricebook version the customer saw, the quote it was priced at on arrival, whether the price differs, any problem, its status, the vehicle record matching gave it, who booked or declined it and why, and the job booked from it.
- **Second vehicle request** is a returning customer's website booking on a day they already have a job: its reference, the website quote, the customer, address, vehicle, the time picked, the payment method, that day's other job, its status (new, booked or declined), who decided and why, and the job booked from it (decision 0101).
- A request's own address or vehicle, when matching found none on the record, waits there inactive until the request is booked; how matching placed the request is kept on it for the review flags raised then.
- **Rate count**, **smoke test pass**: the abuse controls' own records, deleted after a day.

## Calendar sync

The `calendars` app keeps the Google Calendar sync's own records (decision 0098). None is ever read back into an appointment.

- **Sync task** is one link waiting to be pushed to the Jobs calendar: an appointment's events or a closed date's. It holds when it is due, a version raised by each later change, the worker's claim, the number of tries and Google's last error.
- **Calendar event** is one event the app wrote to the Jobs calendar: its ID, whether it is a job, a Drive to job block or a Closed day, its link, and a fingerprint of what was written, so the check can tell an edit made in Google from a change on its way.
- **Calendar flag** is something on a calendar for the owner: Time Off over a booked job, an event added to Jobs by hand, or a Jobs event put back after an edit in Google. It holds the job or event, what happened, and whether it is open, kept, cleared or seen, with who and when.
- **Sync state** is a single record: when the Time Off copy, the Jobs check, the nightly full check and the worker last ran, with Google's last error.
- **Rule override** logs a manager booking a job off hours, outside the scheduling rules, or with an add-on that doesn't go with its service (decision 0106): the job, whether it was booked, moved, had its services changed or had an add-on outside the rules, the start it was booked for, the rules broken as the alert named them, the reason, who and when (decisions 0094 and 0096). The job's page lists each one. Overrides logged before the action and start were kept have them filled in from the job's change history.
- **Settings change** records one save of the scheduling settings that left booked jobs outside the new rules. Each **affected job** holds one such job, the rules it now breaks, and the owner's choice: kept as booked, rescheduled or canceled, with who and when.

## Staff

The `staff` app.

- **Staff member** is the owner or a helper, with a phone number, a control app account if they have one (which can't be deleted while it is linked, decision 0166), a flat pay per job, and where their drive times start, with its point from the Census geocoder; without one they start at the home base (decision 0141). Every helper has a pay type: family helper, the only one in use, or employee, which is planned. The owner has none.
- **Assignment** puts a staff member on a job. Their per-job pay is copied when they are assigned, so a later change to it does not alter past jobs. The owner can override the pay for one job. An assignment of someone not yet authorized for the job's services, for training, records the reason (decision 0061).
- **Staff payout** is money paid to a helper, settling one or more assignments. An imported payout keeps an import key. It keeps the helper's pay type from when it was made, and the pay type sets its GnuCash account: Professional Services for a family helper. An employee's wages account and payroll are a later decision (decision 0053).

## Bookkeeping, messages and marketing

The `bookkeeping`, `messaging` and `marketing` apps.

- **Export batch** is one GnuCash export. Payments, refunds and staff payouts point to the batch that exported them, so nothing is exported twice. Bitcoin, trades and the imported gift-card prepayment are listed for manual entry instead. Gift card sales point to their batch too. See [../reference/bookkeeping-gnucash.md](../reference/bookkeeping-gnucash.md).
- **Message template** holds the editable wording of one automated text and the consent it needs.
- **MessageTemplate** holds the wording of each automated text, by key, as a manager edits it in the control app, with its change history; the rules each must follow are in `data/message-templates.yaml` (decision 0133).
- **Message** is the outbox and the log of every text sent or received, with its number, wording, kind (such as "confirmation request" or "STOP reply"), status (queued, sent, delivered, failed, not sent or received), an outgoing text's parts and encoding (GSM-7 or UCS-2, decision 0134), the reason one failed or wasn't sent, Quo's message ID, its own idempotency key, a fingerprint of its details for the duplicate check, its times, and the customer and appointment it belongs to. A received reply that needs someone carries when it was marked done and Quo's link to the conversation (decision 0133). A text the scheduler queued has a schedule key, unique with its job and kind, so it is queued once (decision 0136). An outgoing text records its trigger, what caused it: the customer right then, someone in the control app, or the scheduler, which with its template's rule decides quiet hours (decision 0142).
- **OptOut** is one row per number that texted STOP or another opt-out keyword, cleared by START or UNSTOP (decision 0162); while it is active nothing is sent to the number. **WebhookDelivery** keeps the ID of each Quo webhook delivery handled, for 7 days, so a repeat is handled once (decision 0133). **QuoStatus** is one row of what the services holding the Quo secrets last saw, for the control app's Texts screen: the calendar worker's check of the key (whether it has one, the result, its time and when it last worked) and the public service's webhook signature checks (when one last verified, when one last failed and why). Only times, yes or no and short reasons; never a secret, a number or a text's words (decision 0135).
- **Text schedule** is one row of the scheduled texts' switches and timing: the reminder on or off and its time, and the review request on or off, its delay after completion, the time it waits until in quiet hours, and the days between two to one customer, with change history (decision 0136). **Preparation note** holds each of the reminder's five preparation notes, by key, as a manager edits it, with change history; which services each covers is in `data/message-templates.yaml`.
- A **review request** is a Message of that kind, queued once per job by the scheduler (decision 0136). Whether a review followed isn't recorded.
- **Push subscription** is one device's browser that a staff member turned notifications on for: the push service's address, the browser's public key and auth secret for encrypting to it, a name such as "Chrome on Android", and when it was last notified or refused. It is removed when the push service reports it gone. **Push preference** is what one person is notified of: new appointments, appointment changes, new action items, the morning digest and its time, today's job alerts and customers' texts, and the day of their last digest (decision 0148). A **pending push** waits for the calendar worker to send it, already cut to the first name, service and date; it is deleted once sent. A **notification log** entry records each push queued for a person and how it went (sent to how many devices, or why not delivered), and each decision not to send one, with the reason; one with nobody to tell has no person, and one that went to the managers because the job's staff have no account says why (decision 0166). It is kept 30 days (decision 0148). **Announced** keeps the key of each action item on Alerts announced while it lasts, so it is announced once; **notifier state** is one row with when notifications began and the worker's key check (decision 0140). A **job alert** records each job's time-to-leave, Arrived and Departed push once queued, so each goes once (decision 0141).
- **Campaign** is a set of follow-up texts sent to chosen customers with follow-up consent, with one **campaign recipient** per customer. No campaign is sent while follow-up consent isn't collected (decision 0108); a marketing consent may come with Phase 6.

## Customer contacts in Quo

The `contacts` app (decision 0174, [../reference/customer-contacts-in-quo.md](../reference/customer-contacts-in-quo.md)). None of it is ever read back into a customer record, and none of it holds a name, number, email or address, except a match's other contact while it waits.

- **Contact change** marks a customer to look at again. PostgreSQL triggers on customers, second contacts, addresses and vehicles write it, for any change a Quo contact shows, from any path; it has no link to the customer, so a deleted customer's row stays until Quo is told.
- **Quo contact** is one per customer and per second contact the system pushes, by key (`customer:12`, `second-contact:5`): its Quo contact ID, whether the owner linked a contact already in Quo (with that contact's own source and externalId, to give back), the Quo IDs and value hashes of the properties it created, a hash of what it last sent and of what it holds now, its status (waiting, in Quo, needs your choice, kept out, failed, being removed), the last error, the tries and when to try next, how many writes in a row Quo answered with a server error and when the worker gave up on it ([decision 0175](../decisions/0175-quo-contacts-after-the-probe.md)), and what the last send left out and why.
- **Quo match** is one choice for the owner on **Alerts**: a Quo contact the system didn't make with the same number or email (with that contact's details while it waits, cleared on decision, and whether Quo keeps it read-only), or two records here with one number (their keys, and which one Quo shows). The choice, who and when stay.
- **Removed Quo contact** is the Quo ID of a contact the system made and has since deleted, or found deleted in Quo, so it is never taken for a match ([decision 0175](../decisions/0175-quo-contacts-after-the-probe.md)).
- **Quo contacts state** is one row the calendar worker writes: when it last ran, the setting and whether it has the key as it sees them, the last push and error, and the nightly check.

## Rules that apply to every record

- **Phone numbers** are stored as 10 digits, with no formatting or country code. A number typed in any common format is reduced to its digits when it is saved or searched for, and the database refuses anything else (decision 0049).
- **Times** are stored in UTC and shown in Eastern time (decision 0048).
- **Money** is stored as exact decimals, never floating point (decision 0047).
- **Change history.** Every change to the pricebook, promotions, customers, their second contacts and addresses, vehicles, appointments and their lines, and the scheduling settings, weekdays, shared services and date exceptions, and staff members, keeps the earlier version: who changed it, when, and the old values. This is done with django-simple-history (decision 0050). The one exception is a job removed as created by mistake: it is deleted with its lines, staff assignments, flags, rule overrides, settings-change listings, change history and the quotes nothing else uses, as if it never existed. A job with a payment, an invoice or a paid helper can't be removed (decision 0095).
- **Imported records** keep the id of the Baserow row they came from, on customers, vehicles and appointments, and an import key on addresses, payments and helper payouts, so the import could be re-run before the launch (decision 0051). Imported payments and payouts belong to the export batch "Already in GnuCash: Baserow import" (decision 0066).
- **Nothing is deleted from under a job.** A customer, vehicle, address, service, promotion or pricebook version that a job refers to cannot be deleted.

## Planned: records decided but not built yet

Everything above describes the code as it is. This section is the exception: it describes records the owner decided on 2026-10-17 that the code does not have yet. Each will move into the sections above, in the present tense, when it is built.

- **Staff authorization** links one staff member to one service they may perform: every active service, add-ons included, but not history-only services or custom lines. The staff page and the service page both edit these records, with their change history. Managers (staff with the owner role, so only the owner today) are authorized for every service without a record, so a new service starts with only managers authorized (decisions 0061 and 0069).

## What is not built yet

- Every screen of the control app, the Django admin and sign-in.
