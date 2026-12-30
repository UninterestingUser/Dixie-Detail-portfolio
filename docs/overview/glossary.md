---
title: Glossary
summary: The exact meaning of every business and technical term used in the Dixie Detail documentation, so people and AI use each word one way.
audience: [owner, staff, developer]
visibility: internal
status: current
updated: 2026-12-29
tags: [glossary, terms]
related: [docs/decisions/0140-push-notifications-in-the-control-app.md, docs/reference/pricing.md, docs/architecture/system-overview.md]
---

# Glossary

Terms are grouped by subject and listed alphabetically within each group. Use these words exactly; do not swap in synonyms.

## Services and pricing terms

**Add-on.** A service that can only be added to another service, and only to the services listed for it in the pricebook version (decision 0106): Carpet Extraction and Seat Extraction, priced by seat rows alone, with Full Detail or Interior Only; and Headlight Restoration, one price, with Full Detail, Exterior Only or a paint correction. Add-ons are not affected by the condition level. See [../reference/pricing.md](../reference/pricing.md#which-add-ons-go-with-which-service).

**Condition level.** The customer's choice of how dirty the vehicle's interior is, called a service level on the website, for Full Detail and Interior Only only. Level 1 is preselected and adds nothing; Level 2 adds 10% to the base price and the service time; Level 3 has no price and is quoted by hand. The price adjustment is rounded to the whole dollar; the extra time is not rounded until the job's service time is. Every other service has no condition level. See [../reference/pricing.md](../reference/pricing.md).

**Derived price rule.** A pricebook rule that prices one service as a percentage of another for the same vehicle class and size variant, with a percentage of its hours. Quarterly Maintenance (80% of the Full Detail price, 100% of its hours) and Monthly Maintenance (50% of the price, 75% of the hours) are derived price rules.

**Estimate.** The price shown before the job, built from the pricebook. The final price is confirmed on site.

**Full day flag.** A job whose one-person time on site is 8 hours or more (7 or more one-person service hours). The control app flags it for a second person, and the customer's estimate card says "full day" instead of hours.

**Line.** One priced item on an appointment: the service, the condition adjustment, each add-on, a promotion, an on-site adjustment, a no-charge line or a custom line.

**Line snapshot.** The copy of each line (service, price, hours, condition, promotion) stored on an appointment when it is booked, so later pricebook changes cannot alter it. See [../reference/pricebook-changes.md](../reference/pricebook-changes.md).

**Maintenance plan.** Monthly Maintenance or Quarterly Maintenance, priced at 50% or 80% of the Full Detail price and booked only by the owner.

**Misc Services.** An owner-only custom line for a one-off job, at a price the owner sets.

**No-charge line.** A line, with a reason, that brings a job's total to zero when the owner gives the job as a gift. A no-charge job has no payment.

**One-person service hours.** The service time in the price matrix, measured for one person working alone. Setup and breakdown are not included. Called "one-person hours" before 2026-10-17, when the hours still included them.

**On-site adjustment.** A price change the owner enters at the job, always with a reason. The customer's receipt shows it as "Adjustment", without the reason.

**Price basis.** How a vehicle class is priced. Every class uses the fixed price list, the only basis built; another, such as per foot of length, could be added for a class later.

**Price matrix.** The owner's table of 90 prices and one-person service hours, stored in [data/price-matrix.csv](../../data/price-matrix.csv). It is the only source of prices.

**Pricebook.** The price matrix plus its rules (condition levels, maintenance percentages, add-ons, promotions) as stored in the database and edited in the control app.

**Pricebook draft.** A pricebook version still being edited. Once published, a version and its prices never change; the next change is a new draft.

**Pricebook version.** A numbered, published state of the pricebook with an effective date.

**Pricing engine.** The one module on the server that works out every price, line and service time from the pricebook. Nothing else does price arithmetic.

**Promotion.** A named sale, such as "Christmas Sale 20%", with a first and last day, a percentage or dollar amount off, and the services it covers. It is priced into every booking made while it runs and appears on a job as its own line ([decision 0189](../decisions/0189-promotions-apply-by-the-day-a-price-is-set.md)).

**Push notification.** A notice from the control app on a staff member's phone or computer, even when the app is closed: a new website booking, a new action item or the 7 AM summary. It shows only a customer's first name, the service and the date. Each person turns them on per device on **More, Notifications** ([decision 0140](../decisions/0140-push-notifications-in-the-control-app.md)).

**Quote.** The server's record of a priced job before booking: its inputs, lines, totals, pricebook version, tax rate, service time and time on site. It never changes once issued. A booking refers to the quote, and its lines become the appointment's line snapshot. See [../reference/pricing.md](../reference/pricing.md).

**Service time.** The time spent working on the vehicle, without setup and breakdown. The price matrix holds one-person service time; two people take 75% of it, rounded to the nearest 15 minutes. The pricing engine returns service time.

**Box volume.** A model year's length × width × height ÷ 1,728, in cubic feet, from the median trim's dimensions: a rough measure of a vehicle's bulk, not its cargo space. A model year with no dimensions takes the nearest measured model year's. The size-based vehicle classes are set by it (decisions 0082 and 0083).

**Size variant.** One size within a vehicle class, numbered in the price matrix's size column (1, 2 or 3 at launch) and also called "seat rows". What it measures depends on the vehicle class: seat rows for Small, Medium, Large and Full-size, cab style for pickups. A class can have none, such as Motorcycles, and then has a single price per service.

**Voucher.** A free promotional offer with a code and a dollar value. It is a kind of promotion and appears on a job as a promotion line.

**Vehicle class.** A group of vehicles that share prices. There are eight, set by size (decisions 0082 and 0083): Small; Medium; Large; Full-size; Full-size Vans, booked by quote; Light Pickups; Full-size Trucks; Motorcycles. Classes are records the owner can add, rename or retire without a code change; a retired class, such as the body-type classes Coupes & Sedans, Crossovers & Wagons, Midsize SUVs and Fullsize SUVs & Minivans, stays for history and is never offered or priced again. See [data/vehicle-classes.yaml](../../data/vehicle-classes.yaml).

**Pickup line.** The box volume, 760 cubic feet, that splits pickups: a Light Pickup under it, a Full-size Truck at or over it. A pickup with no box volume keeps the class its EPA label gives (decision 0083). A model that is a pickup in any model year is a pickup in all of them (decision 0085). See [data/size-classes.yaml](../../data/size-classes.yaml).

**Smoothing.** Giving a run of up to six model years between two runs of one class that class, so a model does not flip class for a year or two at a size line (decision 0083).

**Vehicle data refresh.** The monthly reload of the vehicle catalog from the EPA, NHTSA vPIC and the Canadian specifications, followed by classification, on the first Sunday of each month. It adds models and model years and updates facts, but holds in the review queue any class or size change to a model with an override, an approval or customers' jobs (decision 0081). See [../operations/monitoring.md](../operations/monitoring.md).

**Vehicle model.** A make and model a customer picks, such as Toyota RAV4, over a range of model years. A vehicle class applies to a vehicle model. Its vehicle type is "car, truck or van" or "motorcycle"; motorcycles are in the same year, make and model lists, labeled, and in the Motorcycles class. Each of its model years gets a vehicle class from the classification rules. See [../reference/vehicle-catalog.md](../reference/vehicle-catalog.md).

**Classification rule.** One rule of the ordered list that gives a model year its vehicle class: conditions on stored facts, such as "box volume at least 580 and under 700 cubic feet", and the class it gives. The first rule whose conditions all hold wins. See [../reference/vehicle-classification.md](../reference/vehicle-classification.md).

**Model override.** The owner's vehicle class for a vehicle model, or some of its years, which beats every rule, such as the 2022 to 2026 Audi Q4 e-tron to Medium. A **vehicle override** is the same for one customer's vehicle, such as a lifted truck, and beats both.

**Nameplate.** A vehicle customers know by its own name, such as the Santa Fe Sport, that the EPA files under another base model, such as the Santa Fe. The catalog splits these out with [data/vehicle-names.yaml](../../data/vehicle-names.yaml), which also lists the other spellings of one vehicle, such as "GLE-Class" for the GLE.

**Photo card.** One card per vehicle class, with the class name, a caption, a few example models and a picture (a placeholder until the owner adds one), that a customer picks from when their vehicle is not in the catalog, such as a pre-1984 classic. There are eight; the Full-size Vans card, "Ask for a quote", leads to a quote request.

**Approval list.** The control app's **Approvals** screen, where the owner approves the class of each year range of every model in the job history, the spot-check list in [data/approval-spot-checks.yaml](../../data/approval-spot-checks.yaml) and every model near a size line. It started over when the size-based classes were applied. A later change that alters an approved range clears its approval (decisions 0079 and 0083).

**Differences screen.** The control app's **Differences** screen, listing each customer's vehicle whose own class or size differs from the catalog's, with three choices: keep the imported class as the vehicle's own override, take the catalog's, or give every vehicle of the model that class (decision 0077).

**Customer alias.** A customer's name for a vehicle the catalog files under another name or make, such as "Chevrolet 2500" for the Silverado HD, in [data/vehicle-names.yaml](../../data/vehicle-names.yaml). It may hold only for some model years, as a "Dodge Ram" is the Ram 1500 only from 2011 (decision 0080).

**Trim words.** The words, such as "LE", "XLT" or "Crew Cab", that `link_vehicles` may leave off the end of a customer's model name when it links the vehicle to the catalog, listed in [data/vehicle-names.yaml](../../data/vehicle-names.yaml).

**Review queue (vehicles).** The model years no classification rule settles cleanly, waiting for the owner: no rule matches, the trims straddle a rule's threshold, two sources disagree, or the monthly vehicle data refresh held a class change to a model the owner relies on. They do not go live until the owner settles them: a **review queue decision** (accept the suggested class, pick another, or send it to the photo cards), a rule or a model override. Not the same as the returning-customer match flags.

**Third-row list.** [data/third-row-seating.yaml](../../data/third-row-seating.yaml), the owner-approved list of which crossovers and midsize SUVs have a third row always, optionally or never, by model year. Optional is asked in the booking form.

## Booking and scheduling terms

**Arrival time.** The time the crew arrives and setup starts. It is the start time the customer picks.

**Booking flow.** The seven-step process on the website that ends in a confirmed appointment. See [../reference/booking-flow.md](../reference/booking-flow.md).

**Breakdown time.** The time after the service to pack up, 30 minutes for one person divided by the number of people on the job. A scheduling setting.

**Crew.** The one or two people working a job. Two people take 75% of the one-person service time, and split setup and breakdown between them.

**Estimate card.** The running total shown beside the booking steps on a desktop, and as a bar at the bottom of a phone screen.

**Home base.** The address drive times start from, normally the owner's home. A setting.

**Jobs calendar.** The Google calendar "Dixie Detail Jobs", written only by the system. An edit made to it in Google is reset at the next sync.

**Scheduling setting.** One of the rules that decide which days and start times are open, such as working hours, minimum notice or jobs per day. Launch values are in [data/booking-rules.yaml](../../data/booking-rules.yaml); the live values are in the database, changed on the control app's **More → Schedule** screen. See [../reference/scheduling-and-calendars.md](../reference/scheduling-and-calendars.md).

**Setup time.** The time before the service to unpack and get ready, 30 minutes for one person divided by the number of people on the job. A scheduling setting.

**Start time.** A time a job can begin, offered online from that weekday's list of start times (8:00, 8:30 and 9:00 AM at launch). The start time is the arrival time.

**Placed start.** The earliest start for a later job on a day that already has one: the earlier job's end plus the drive between the two addresses, at least 30 minutes, rounded up to the next quarter hour (decisions 0093 and 0094). The availability check offers it beside the day's start times.

**Rule override.** A manager booking or moving a job outside the scheduling rules in the control app, after a warning naming each rule broken, with a reason that is logged with the job. The website can never override (decision 0094).

**Date exception.** One entry of the Closed days list: a date or a range closed all day, or a date open with different hours, set on the control app's **More → Schedule** screen ([closed-days.md](../reference/closed-days.md)).

**Quote request.** What a customer sends for a job the website can't price, a vehicle in a class booked by quote such as Full-size Vans: the vehicle, the service or "Not sure", a description, the address and optional photos. It is not an appointment and holds no time; the owner replies with a price. See [../decisions/0099-quote-requests-with-photos.md](../decisions/0099-quote-requests-with-photos.md).

**Offline request.** A "request a time" form the website held while the server was offline, replayed by Cloudflare when it came back, priced on arrival and flagged if the price differs from what the customer saw. It is not an appointment.

**Booking request.** A website booking the server keeps as a request, with the quote the customer saw, instead of booking it: the number has a job that day, or is past a confirmation cap. The owner approves or declines it, and the customer is never told why (decision 0113).

**Unconfirmed job.** A booked job the customer hasn't confirmed yet: a new customer's website booking, which holds its time while it waits for a text reply or a call. Yellow in the control app and on the Jobs calendar until confirmed (decision 0112).

**Known customer.** A customer with at least one completed job. Their website bookings are confirmed at once (decision 0112).

**Time Off calendar.** The Google calendar "Dixie Detail Time Off", written by the owner. An all-day event closes that day for booking; a timed event blocks only its own time.

**Time on site.** How long the crew is at the customer's address: setup + service time + breakdown, rounded to the nearest 15 minutes. The Jobs calendar event and the estimate card show time on site.

**Time-to-leave alert.** A push notification to the staff on a job at its drive time plus 10 minutes before the arrival time, with On my way and Directions ([decision 0141](../decisions/0141-the-day-of-a-job.md)).

## Customer terms

**Approved out-of-area address.** An address outside the five counties that the owner has allowed to book. It is charged no Tennessee sales tax.

**Consent.** A customer's recorded permission to receive texts about a booked job: appointment texts, which include one review request after the service. Follow-up consent, a second kind collected until 2026-11-18, is kept on past records only (decision 0108). See [../reference/text-messages.md](../reference/text-messages.md).

**Match flag.** A difference in name, address or vehicle between a booking and the customer it was quietly matched to, waiting for the owner to choose one of four actions. See [../reference/returning-customers.md](../reference/returning-customers.md).

**Quiet matching.** Linking a website booking or request to an existing customer by mobile number, without showing the customer anything. A difference from the record raises a match flag, listed under Matches. See [../reference/returning-customers.md](../reference/returning-customers.md).

**Matches.** The website bookings whose name, address or vehicle differs from the customer record they were matched to, each with the four actions: update the record, keep the record, add alongside, or move the booking to a new customer. A group on **Alerts**, called Customer matches before [decision 0182](../decisions/0182-alerts-requests-and-money.md), and a list under **More → Matches** in the control app (decision 0156). Called the review queue before; not the same as the vehicle review queue.

**Second vehicle request.** The first kind of booking request: a returning customer's website booking on a day they already have a job. Since decision 0113 it is called a booking request, which also covers bookings past a confirmation cap.

**Alerts.** The control app list, opened by the bell on every screen, of only what needs a decision, each one an **action item**, one per job at most, in six groups, most urgent first: Confirm, Requests, Messages, Matches, Payments and System (decisions 0107 and 0156). New bookings and staffing are not on it. Called "needs you" before 2026-12-03. Not the same as today's job alerts, the time-to-leave, Arrived and Completed notifications.

**Action item.** One thing on **Alerts** that needs a decision, such as a job to call and confirm or a quote request to price. It clears itself once handled. The notification setting **New action items** announces each new one.

**Second contact.** A second person with their own name and number on a customer's record, such as a spouse, who can book under that record.

**Service address.** The address where the job is done. It sets the sales tax rate and the drive time.

## Money and bookkeeping terms

**Check.** A payment by paper check, an owner-only payment method. It posts to the business checking account in GnuCash.

**Gift card.** A dollar balance sold in advance, with sales tax included, identified by a code such as DD-7KQ4-M9XP and recording the buyer and any recipient. The balance is money owed until it is used, can be spent across several jobs, and never goes below zero. See [../reference/payments.md](../reference/payments.md).

**Gift cards outstanding.** The total balance left on gift cards not voided: what the business owes on them, a liability, kept in GnuCash as Liabilities:Gift Cards Outstanding and shown on **Price, Gift cards**.

**Void (gift card).** Ending a gift card, by a manager with a reason. It releases the balance left, recording whether and how that went back to the buyer; what the card already paid stays on its jobs.

**Jurisdiction.** The city or county whose local sales tax rate applies to a service address.

**Multi-split CSV.** The GnuCash import format the system exports: a row with a date starts a transaction, and the rows below it are its other splits. See [../reference/bookkeeping-gnucash.md](../reference/bookkeeping-gnucash.md).

**Negative tip.** How the imported Baserow history records a short payment: the shortfall is a tip below zero, and the job's lines keep the full price. A new payment never has one: a short payment leaves a balance ([decision 0144](../decisions/0144-recording-payments-and-stripe-pay-links.md)).

**Owner-only payment method.** Check or trade: accepted by the owner case by case and never offered on the website. See [../reference/payments.md](../reference/payments.md).

**Pay link.** A job's short payment link on the business's own domain, such as `https://api.dixiedetail.com/pay/7KQ4M9XP`. Opening it makes a Stripe Checkout session for the balance then, so it never expires; it is texted or shown as a QR code ([decision 0144](../decisions/0144-recording-payments-and-stripe-pay-links.md)).

**Payment screen.** The control app screen for a job's bill and payments, opened by Completed, Today's **Take payment** or a job's **Payment** button: the balance, Tap to Pay, the pay link and QR code, and recording a payment by hand ([../guides/taking-payments.md](../guides/taking-payments.md)).

**"Paid" button.** Now **Record payment** on the payment screen, which records cash, Venmo, PayPal, Cash App to the $cashtag, Bitcoin, and the owner's checks and trades.

**Prepayment.** A payment recorded before the job, so the appointment shows as already paid. The one imported gift-card job is a prepayment.

**Sales Tax Payable.** The GnuCash liability account that holds collected sales tax until it is remitted.

**Split payment.** A job paid with two methods, recorded as one payment for each method. A partial payment is one that leaves part of the balance owed.

**Tap to Pay matching.** Confirming which job a Tap to Pay payment from Stripe's app was for: **Tap to Pay** waits 2 hours for a payment of at least the balance and offers it; nothing is matched without a tap ([decision 0145](../decisions/0145-matching-tap-to-pay-payments.md)).

**Unmatched Stripe payment.** A Stripe payment not on a job yet, usually a Tap to Pay payment, listed with suggested jobs; after the launch, one still unmatched 24 hours later goes on **Alerts**.

**Trade.** A job paid in goods instead of money, an owner-only payment method. The goods and their value are recorded; the value is the payment amount. Trades are left out of the GnuCash export and entered by hand.

## Staff terms

**Assignment.** A staff member on a job, with the flat pay for that job.

**Authorization.** The record that a staff member may perform a service. Managers are authorized for every service. A manager can assign someone not yet authorized, for training, with a reason. See [../reference/control-app.md](../reference/control-app.md).

**Family helper.** A helper who is a member of the owner's family. Family helpers are paid a flat amount per job as professional services, on the owner's accountant's advice; it is the only pay type in use.

**Helper.** A person other than the owner who works jobs, paid a flat amount per job. Each helper has a pay type: family helper or employee (planned).

**Helper pay.** The flat amount a helper earns per job. Each helper has a usual amount, copied onto each assignment, which the owner can override for one job. Its GnuCash account comes from the helper's pay type: Professional Services for a family helper; an employee's wages account is a later decision.

**Manager.** A staff member who can assign staff, book outside the scheduling rules and is authorized for every service. Only the owner today.

**Staff payout.** Money paid to a helper that settles one or more assignments.

## System terms

**Baserow id.** The id of the Baserow row an imported customer, vehicle or appointment came from. It was kept so the import could be re-run before the launch without making duplicates.

**Change history.** The earlier versions of a record, with who changed it and when, kept for the pricebook (promotions included), customers, vehicles and appointments.

**Control app.** The private web app the owner and staff use to run the business, served by the core app and reachable only over Tailscale.

**Core app.** The Django application on the home server that holds the business logic, the REST API, the control app and the scheduled jobs.

**Deploy key.** A read-only GitHub key that lets the server pull the repository. It is stored in Bitwarden and loaded only for a pull.

**Healthchecks check.** A monitor on Healthchecks.io that emails the owner when the server stops checking in.

**Machine account.** The Bitwarden Secrets Manager identity the server uses to read secrets. Its access token is the one secret the server stores, encrypted.

**Model-year facts.** One source's facts about one model year of a vehicle model, such as the EPA's size classes and volumes for the 2019 Toyota RAV4, kept as lists and as lowest and highest values across the source's rows. Each source, and the owner, has its own record. See [../reference/vehicle-catalog.md](../reference/vehicle-catalog.md).

**Private door.** The control app's entrance: Caddy on 127.0.0.1:8000, published to the tailnet with `tailscale serve`.

**Public API.** The part of the core app the internet can reach, under `/api/public/v1/`: the pricebook, the vehicle lists and lookup, addresses, quotes, open times, bookings, quote requests and offline requests. See [../reference/public-api.md](../reference/public-api.md).

**Public door.** Caddy's port 8080 inside the Docker network, reached only by the Cloudflare Tunnel, answering only `/health`, `/api/public/` and the short pay link `/pay/` and its code.

**Backup host.** The former home server, which keeps the backup server's repository on its RAID, prunes it, runs the weekly restore test and can take over production if the production host dies. It has no Bitwarden access (decisions 0126 and 0127).

**Backup server.** restic's rest-server on the backup host, append-only: the production host can add snapshots but never delete one (decision 0127).

**Production host.** The dedicated mini PC that runs the stack and nothing else (decision 0128).

**Requests-only mode.** The website's mode while online booking is paused with `ops/site-mode.sh requests`: customers get the request form (decision 0129).

**Restic snapshot.** One encrypted backup made by restic: the database dump or the quote request photos, stored on the backup server every hour and on Backblaze B2 every night.

**Test record.** A customer or appointment marked test, made by the smoke test or from a number on the test-number list. It stays off the Jobs calendar and is deleted by `delete_test_records`.

**Turnstile.** Cloudflare's check that a website form was sent by a person, run on every booking and quote request.

**Tailnet.** The owner's private Tailscale network, which every staff device joins.

**Tunnel.** The Cloudflare Tunnel: an outbound-only connection from the server to Cloudflare that carries public requests in without opening a port.
