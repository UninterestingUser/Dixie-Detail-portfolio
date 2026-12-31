---
title: Roadmap and phase status
summary: The eight build phases, what each delivers, the test that ends it, and where the project stands now.
audience: [owner, staff, developer]
visibility: internal
status: current
updated: 2026-12-30
tags: [roadmap, phases, status]
related: [docs/decisions/0151-business-number-ported-before-the-re-registration.md, docs/decisions/0136-the-reminder-and-the-review-request.md, docs/decisions/0133-texting-through-quo.md, data/phases.yaml, docs/operations/phase-0-foundations-runbook.md, docs/operations/phase-1-core-data-runbook.md, docs/operations/phase-2-vehicle-catalog-runbook.md, docs/operations/phase-3-scheduling-and-website-runbook.md, docs/operations/phase-4-texts-alerts-and-payments-runbook.md, docs/operations/phase-5-launch-runbook.md, docs/decisions/README.md]
---

# Roadmap and phase status

The booking path ships first because it earns money; the back-office features follow once real data is flowing. Each phase becomes a GitHub milestone, and each task an issue. A phase ends when the owner runs its test and it passes. The structured list is in [data/phases.yaml](../../data/phases.yaml).

## Where the project stands (2026-12-19)

**Phase 0 is complete** (2026-10-14). The server runs the stack under systemd, the control app answers over Tailscale, the public health page answers through the Cloudflare Tunnel, nightly backups reach the RAID and Google Drive, both Healthchecks.io checks are green, and the restore test passed.

**Phase 1 is complete.** The owner ran the acceptance test on 2026-10-18 and every item passed: the pricebook in the app matches the price matrix cell for cell, five random customers and every booked job check out against Baserow, and the restore test passes with real data. How the phase was run, step by step, is kept in the historical [Phase 1 runbook](../operations/phase-1-core-data-runbook.md). Phase 1 built:

- The data model for all nine areas, with change history ([../architecture/data-model.md](../architecture/data-model.md)).
- The pricebook load (`load_pricebook`), the pricing engine, time on site, the quote record and pricebook versioning ([../reference/pricing.md](../reference/pricing.md)).
- The Baserow and Setmore import (`import_baserow`), run as in [../operations/importing-baserow.md](../operations/importing-baserow.md); it ran for the last time on launch day.
- The control app, installable on the Pixel and signed into over the tailnet address, with screens for customers and vehicles, the schedule and jobs, staff authorization and assignment, and the pricebook with drafts and publishing ([../reference/control-app.md](../reference/control-app.md)).

The returning-customer review queue, listed for Phase 1 in the first plan, moved to Phase 3 with quiet matching, because flags are raised only by website bookings. Phase 3 built it.

**Phase 2 is complete** (2026-10-29). The owner switched the catalog to the size-based vehicle classes and the new price book with `apply_size_classes` on 2026-10-28, worked through the booked-job review, the differences screen and the approval list, spot-checked every class in catalog search, and passed the backup and restore test the same day. How the phase was run, step by step, is kept in the historical [Phase 2 runbook](../operations/phase-2-vehicle-catalog-runbook.md). Phase 2 built, by pull request:

- **Step 1, the vehicle data import** (#33): `import_vehicle_data` loads the catalog from the EPA, NHTSA vPIC and the Canadian specifications, with each source's facts kept per model year ([../reference/vehicle-catalog.md](../reference/vehicle-catalog.md), decision 0071).
- **Step 2, classification** (#34, with the first dry run's fixes in #35): ordered rules and overrides give each model year a vehicle class and size variant, with a preview, a review queue and the `classify()` lookup the booking form will use; nameplates and one name per vehicle; Motorcycles are a vehicle class with Motorcycle Detail at $100 ([../reference/vehicle-classification.md](../reference/vehicle-classification.md), decisions 0072 to 0074).
- **Step 3, the catalog screens** (#36): lookup with a test price, model and vehicle overrides, the rules with a preview before each change applies, class settings, the review queue and each model's history, with the second dry run's fixes (decisions 0075 and 0076).
- **Step 4, customers' vehicles** (#37, with the first link dry run's fixes in #38): `link_vehicles` links customers' vehicles to the catalog without guessing, the differences screen settles each vehicle whose class differs, the two imported motorcycle jobs get their class and service, and the approval list holds the job history and a spot-check list (decisions 0077 to 0080).
- **Step 5, the monthly refresh** (#39, with deploy.sh enabling and checking every timer in #40): `dixie-vehicle-refresh.timer` refreshes the vehicle data on the first Sunday of each month, watched by Healthchecks.io, and never changes the class or size of a model with an override, an approval or customers' jobs without the owner (decision 0081).
- **The size-based vehicle classes** (the vehicle size report in #41, rules and dry run in #42, the switch in #43, and fixes from the apply dry runs in #44 to #46): cars, wagons, crossovers, SUVs, minivans and vans are classed by box volume into Small, Medium, Large, Full-size and Full-size Vans, pickups into Light Pickups and Full-size Trucks by a 760 cubic foot line, and `apply_size_classes` switched the catalog and published the new price book in one step (decisions 0082 to 0086).

**Phase 3 is complete** (2026-11-19). The owner booked test jobs on the Pixel through the staging site and each estimate matched his own math, approved the design, deleted the test records, and passed the backup and restore test with Phase 3's tables (122 of 122, plus the quote photos). How the phase was run, step by step, is kept in the historical [Phase 3 runbook](../operations/phase-3-scheduling-and-website-runbook.md). Phase 3 built, by pull request:

- **Step 0, the server incident follow-ups** (#48), and **Step 0b, backups that ride out a slow Google Drive** (#49, docs follow-up #50): the restore test never exits silently or leaves a restic lock, each new kernel is tested before it becomes the default, and the backup retries a slow Drive (decisions 0087 to 0089).
- **Step 1, addresses, sales tax and drive times** (#51, with #53 for addresses the Census geocoder can't match): verified addresses, the service area, Tennessee rates by boundary with a morning check, and traffic-aware drive times, with every Google call counted and capped ([../reference/sales-tax.md](../reference/sales-tax.md), decisions 0090 to 0092).
- **Step 2, scheduling settings and the availability check** (#54, follow-ups #55 and #56): the settings screen with change history, the one availability check, the manager override with its reason on the job, the schedule views and canceling a job (decisions 0093 to 0097).
- **Step 3, the Google Calendar sync** (#57): the Jobs calendar mirrored through a queue and the calendar worker, Time Off read into the availability check, and a nightly full check ([../reference/scheduling-and-calendars.md](../reference/scheduling-and-calendars.md), decision 0098).
- **Step 4, the public API** (#58): services and prices, vehicle lookup, addresses, quotes, open times, bookings, quote requests with photos and offline requests ([../reference/public-api.md](../reference/public-api.md), decisions 0099 and 0100).
- **Step 5, website bookings in the control app** (#59, follow-up #60): quiet matching with its review queue, staff assignment, and screens for quote requests, offline requests and second vehicles (decisions 0101 and 0102).
- **Step 6, the website on staging** (service levels for interior work in #61, the site inputs in #63, the site in #65, follow-ups #66 and #67, the faster homepage in #69): the Astro site with every current address, the booking flow with its estimate card, quote requests with photos, and the request a time form Cloudflare holds while the server can't be reached ([../reference/website-and-seo.md](../reference/website-and-seo.md), [../reference/booking-flow.md](../reference/booking-flow.md), decisions 0103 and 0105).
- **Step 7, the changes from acceptance testing** (A in #68, B in #70, C in #71, D in #72): add-on rules, the default staff, one text consent, the website's wording and layout, the Service Area map, reviews kept in the control app, unavailable days grayed out and one website payment list (decisions 0106 to 0110).
- Side tasks: cloudflared pinned (#52), CI pinned to Ubuntu 24.04 (#62), and the vehicle class pictures left out of the portfolio copy (#64, decision 0104).

The class photo cards carried over from Phase 2 show their pictures. The possible future vehicle classes in [data/vehicle-classes.yaml](../../data/vehicle-classes.yaml) (Oversized Vans & Trucks, RVs priced by the foot, Boats by quote) are still not built; any class set to be booked by quote uses the quote request form with no new code.

**Phase 4 is complete** (2026-12-02). The owner ran a test job on the Pixel from booking to paid: the confirmation request and a YES reply, the evening-before reminder, the time-to-leave push, On my way, Arrived and Departed, payment by gift card and Tap to Pay, the refunds, and the review request, with every text going only to a test number. How the phase was run, step by step, is kept in the historical [Phase 4 runbook](../operations/phase-4-texts-alerts-and-payments-runbook.md). A pay link payment and the receipt text weren't tested; with few jobs and other ways to pay, they are left for the first real job paid that way. `TEXTS_MODE` stayed `test` and `PAYMENTS_LIVE` off until the launch. The business number (423) 380-9120 is ported to Quo ([decision 0151](../decisions/0151-business-number-ported-before-the-re-registration.md)). Phase 4 built, by pull request:

- **Step 1, texting through Quo** (#108, with the wording edited on the Texts screen; follow-ups #109 and #110): the outbox, `TEXTS_MODE`, consent and STOP, quiet hours, the webhook, YES confirming a new customer's job, and the booking texts; text parts counted by encoding; Quo's status on the Texts screen ([../reference/text-messages.md](../reference/text-messages.md), decisions 0133 to 0135).
- **Step 2, the scheduled texts** (#111; follow-ups #112 to #114): the evening-before reminder with the preparation notes, one review request after a completed job, the vehicle placeholders, the owner's placeholder names, and the opt-out line with STOP replies on **Alerts** (decisions 0136 to 0139).
- **Step 3, push notifications** (#115): Web Push in the control app, turned on per device, with first name, service and date only on the lock screen (decision 0140).
- **Step 4, the day of a job** (#117; follow-ups #118 and #119): the morning drive refresh, the time-to-leave push, On my way, Arrived and Departed with the time-on-site report; quiet hours by what caused a text; one formatter per placeholder (decisions 0141 to 0143).
- **Step 5, payments** (#120): the payment screen, short Stripe pay links texted or shown as a QR code, Stripe's webhook, matching Tap to Pay payments, receipts, refunds and unpaid jobs ([../reference/payments.md](../reference/payments.md), decisions 0144 and 0145).
- **Step 6, gift cards** (#121): selling, redeeming across jobs, each card's history, the total outstanding and a manager's void (decision 0146).
- **Acceptance follow-ups:** the Stripe API pinned to 2025-08-27.basil (#124, decision 0147), notification settings per person with every notification through one function (#125, decision 0148), and call and text buttons that open Quo on Android (#126, decision 0149). The close also makes `delete_test_records` remove what Phase 4 adds for test records (decision 0150).
- Side tasks: the bold first line on the text consent checkbox (#107), and the booking calendar opening on the month of the first open day (#116).

**Phase 5 is complete** (2026-12-19). The business has run on the new system since the launch on 2026-12-07: `dixiedetail.com` serves the new site, the final import is done, and `PAYMENTS_LIVE` has been on since that day. Quo approved the new carrier registration, and texts have been live since 2026-12-09. The first week's daily checks were clean and nothing needed the rollback plan. How the phase was run, step by step, is kept in the historical [Phase 5 runbook](../operations/phase-5-launch-runbook.md). Phase 5 built, by pull request:

- **Launch readiness** (#136, with the launch-check fix in #138): only `dixiedetail.com` indexed, redirects from the old WordPress addresses, the final import's change report, text consent by phone and `ops/launch-check.sh` (decision 0160).
- **Texts:** the carrier's keywords (#146, decision 0162), how each customer agreed to texts (#149, decision 0165), the review-request switch per customer (#147, with #148; decisions 0163 and 0164), and the advance reminder (#155, decision 0169).
- **Customer records and pricing:** Current switches, address suggestions and catalog classes on the customer record (#153, decision 0168), payments recorded by amount received (#159, decision 0170), and customer pricing rules (#161, decision 0171).
- **Schedule and staff:** the staff account link (#150, decision 0166), Time Off and closed dates on every schedule view (#151, decision 0167), and separate website and control app booking windows (#163, decision 0172).
- **Upkeep:** the weekly tax-rate check (#169, decision 0173) and the Wrangler update (#168).
- **Customer contacts in Quo** (#171, with the probe's findings in #172): a one-way push of customers and second contacts ([../reference/customer-contacts-in-quo.md](../reference/customer-contacts-in-quo.md), decisions 0174 and 0175).
- **Before the launch:** the control app's five tabs, Check availability, the Price and Alerts tabs, business hours and two jobs a day (#128 to #134, decisions 0152 to 0158), the Small/Medium line (#135, decision 0159), and Monthly Maintenance hours with the two-person crew factor (#137, decision 0161).
- Side tasks: the final-import test's clock (#144), the home map view and booking flow wording (#145), and the import guide's host (#157).

**Phase 6, the back office, is next,** after the [after-launch list](#the-after-launch-list-before-phase-6). Its first steps, changing a booked job at its agreed prices, [promotions](#promotions-first-in-phase-6), [receipts](#receipts-in-phase-6) and [closed days](#closed-days-in-phase-6), are built.

Phase 1 started with two carry-overs from Phase 0, both done: `DEPLOY_REMOTE` and `DEPLOY_BRANCH` are in the server's `.env` and `ops/deploy.sh` works (confirmed by the owner 2026-10-17; the deploy key secret was renamed from `DEPLOY_KEY` to `DEPLOY_SSH_KEY` on 2026-10-13), and the restore test passed on 2026-10-14. Two more were done in the documentation migration on 2026-10-13: `BWS_SERVER_URL` is in `.env.example` and every script that calls `bws` uses it, and the secret names in `.env.example` and [data/configuration.yaml](../../data/configuration.yaml) match what the scripts fetch.

## Owner actions still open

Answers and checks only the owner can give, including those carried over from Phases 1 to 5. The list is kept in [data/phases.yaml](../../data/phases.yaml) under `owner_actions_open`.

| When | Action |
| --- | --- |
| From 2027-01-06 (30 days after the launch) | **WordPress.** First check where dixiedetail.com is registered. If it is registered with the WordPress host, move the registration first. Keep the full WordPress backup in the private folder, then cancel the hosting. Until then, the rollback to WordPress in the [launch procedure](../operations/launch.md#rolling-back) still works |
| After its last booked job | **Setmore.** Cancel it, and keep its final contact export with the launch-day import files |
| From 2027-01-06 | **Baserow.** Keep the final export in the private launch-day imports folder, and make Baserow read-only or stop it, as part of the backup host's review ([below](#the-after-launch-list-before-phase-6)) |
| Open | Ask the accountant about Georgia sales and income tax for the out-of-area customer (decision 0037), and how Tennessee sources sales tax for a mobile service ([sales-tax.md](../reference/sales-tax.md); review item M1) |
| Now that the launch is done | Raise Grok Bot's GitHub token to read and write for Contents and Pull requests |
| The booked job on 2026-11-28 | Attach the vehicle to the job when the customer says what it is, then settle its price on the booked-job review |
| Each vehicle's next visit | Confirm the year of each customer vehicle flagged "year needed", which took its model's newest generation's class (decision 0083) |
| Open | Run the power test of the two hosts and the UPS ([building-the-production-host.md](../operations/building-the-production-host.md#13-the-power-test)). The move to the production host is done |
| Open | Confirm the Venmo and Cash App accounts are business profiles ([payments.md](../reference/payments.md)) |
| The first real job paid that way | Test a pay link and the receipt text: they weren't tested in Phase 4, and the business has other ways to take payment if one fails ([payments.md](../reference/payments.md)) |
| Open | Check that `QUO_FROM_NUMBER` is the business number now that it is ported to Quo, and send a test text from the Texts screen ([texting-through-quo.md](../operations/texting-through-quo.md)) |
| After the deploy of decision 0161 | Run `load_pricebook` and publish its draft, Monthly Maintenance at 75% of the Full Detail hours and two people at 75% ([decision 0161](../decisions/0161-monthly-maintenance-hours-and-two-person-crew-factor.md)), with an effective date. On the review, take the new time or keep the booked time for each booked job it lists ([pricebook-changes.md](../reference/pricebook-changes.md#publishing-the-monthly-hours-and-the-crew-factor-of-2026-12-04)) |
| Unscheduled | The companion Android app, watching the Arrived and Departed distances, and, last of all in the project, the move to the current Stripe API (see the later add-ons below) |
| Ongoing | Keep the server on the pinned kernel until a newer one passes the test in [updating-the-kernel.md](../operations/updating-the-kernel.md). Filing the Launchpad bug is optional |
| Open | Confirm the licenses of the five service page photos, believed to be royalty-free stock. The vehicle class pictures are renders the business holds no license for (the owner's decision, [decision 0104](../decisions/0104-portfolio-copy-leaves-out-unlicensed-pictures.md)); the original SVG drawings are kept outside the repository as a swap |
| Always | Reviews live only in the control app's Reviews screen ([decision 0109](../decisions/0109-reviews-kept-in-the-control-app.md)). They never go in data files, fixtures or the portfolio copy |

## The after-launch list, before Phase 6

The open items of the review fixes runbook's Part C. They come before Phase 6. The list is kept in [data/phases.yaml](../../data/phases.yaml) under `after_launch_list`.

- **The backup host's security and configuration review,** with Baserow made read-only or stopped.
- **The owner reads the public API and booking code** (review item H5).
- **The accountant's answers** on Georgia tax and Tennessee sourcing (review item M1).
- **Picture licenses:** replace the vehicle class pictures and confirm the five service page photos (review item L5).
- **What to simplify:** whether the vehicle data refresh goes yearly, whether the tax boundaries simplify after M1, and less reference prose in the docs.
- **Grok Bot's GitHub token** raised to read and write.
- **The power test** of the two hosts and the UPS; optionally, the UPS shutdown delay recorded in the build guide.

The companion Android app and, last of all, the Stripe API upgrade are under [Later add-ons](#later-add-ons-not-scheduled).

## Promotions, first in Phase 6

Built in Phase 6, Step 2 ([decision 0189](../decisions/0189-promotions-apply-by-the-day-a-price-is-set.md)): the Promotions screen under More, promotions priced into every booking made while they run, sale prices on the booking page, the Promotion chips on Price & book, the booking screen and Reprice, Custom price on the booking screen, and a command for the jobs priced with a sale the old way. The steps are in [../guides/running-a-promotion.md](../guides/running-a-promotion.md).

## Receipts, in Phase 6

Built in Phase 6, Step 3 ([decision 0190](../decisions/0190-receipts-sent-by-hand-from-one-page.md)): one receipt page for each job, which is also its invoice, sent by hand from the job by text, email or QR code. Nothing goes by itself, and a paid job's pay link opens its receipt. The steps are in [../guides/taking-payments.md](../guides/taking-payments.md#send-the-receipt). Since [decision 0203](../decisions/0203-receipts-emailed-through-gmail.md) the control app can email the receipt itself, laid out as an invoice, once the owner connects Gmail.

## Closed days, in Phase 6

Built in Phase 6, Step 4 ([decision 0192](../decisions/0192-closed-days-as-ranges-with-a-note-on-the-website.md)): ranges, yearly repeats and a customer note on the Closed days list, an alert with Move for each booked job on a closed day, the note on the website, and the public listings to update by hand. How it works is in [closed-days.md](../reference/closed-days.md).

## Where the plan review of 2026-10-17 lands

Before Phase 1 Step 3 the owner reviewed the plan and agreed ten changes, recorded as decisions 0056 to 0062 in the [decision index](../decisions/README.md). Each lands in the phase that builds it; all of them are built:

| Where | What |
| --- | --- |
| Phase 1 Step 3 | Service hours without setup and breakdown in the pricebook load, the quote record, time on site, and room in the pricing engine for another price basis (built) |
| Phase 1 Step 5b | Staff authorization per service, its two screens, and assigning staff from the qualified list (built) |
| Phase 2 | Vehicle classification rules as data, with overrides, a preview and vehicle class settings (built) |
| Phase 3 | The scheduling settings screen, the availability check, the calendar sync and conflict rules, and staff assignment for website bookings (the default staff, decision 0107) (built) |
| Phase 4 | Arrival and departure taps (built in Step 4, decision 0141) |

## The phases

| Phase | What gets built | Done when | Status |
| --- | --- | --- | --- |
| 0. Foundations | Accounts, the server stack (Docker, PostgreSQL, Caddy, tunnel), Tailscale access, backups, monitoring, the repository | A backup has been restored successfully and the server answers through the tunnel | Done (2026-10-14) |
| 1. Core data and control app | The data model for all nine areas; screens for customers, vehicles, pricebook, appointments and staff; the Baserow import; pricebook versioning | The pricebook in the app matches the price matrix cell for cell, and the imported history is searchable | Done (2026-10-18) |
| 2. Vehicle catalog | EPA and NHTSA import (with vPIC's Canadian specifications), owner-editable classification rules with a preview, overrides, vehicle class settings, size-variant flags, review queue, monthly refresh | The owner approves the class for every model in the job history and a spot-check list | Done (2026-10-29) |
| 3. Scheduling and website | Scheduling settings screen, the availability check, Google Calendar sync and conflict rules, staff assignment for website bookings, sales tax, booking API, quiet customer matching with its review queue (moved from Phase 1), the Astro site with the estimate card on a staging address (carrier registration, planned here, starts now and is carried into Phase 4) | The owner completes test bookings on the phone, estimates match the owner's own math, and the design is approved | Done (2026-11-19) |
| 4. Texts, alerts and payments | Quo messages, STOP and HELP handling, sending the queued confirmation requests and confirming a job from a YES reply (decision 0112), time-to-leave alerts, arrival and departure taps, Stripe links and Tap to Pay matching, "paid" buttons, invoices and receipts | One test appointment runs from booking through reminder, payment by every method and review request | Done (2026-12-02) |
| 5. Launch | Redirects from WordPress, DNS cutover, Search Console check, Setmore retired | Old links redirect, a real customer books, and Setmore is switched off | Done (2026-12-19) |
| 6. Back office | Promotions (built), then the GnuCash export, sales tax reports, marketing campaigns, staff records and pay | A month's export imports cleanly into GnuCash and matches the bank deposits | Next |
| 7. Bitcoin | BTCPay Server, the Lightning decision, automatic Bitcoin invoices, a GnuCash bitcoin account | A test Bitcoin invoice marks its appointment paid | Planned |

## Why the database covers everything from Phase 1

The data model is designed for all nine business areas in Phase 1 (customers, appointments, pricebook, billing, history, promotions, staff, bookkeeping, marketing), so later phases add screens without restructuring stored data. See [../architecture/data-model.md](../architecture/data-model.md).

## Later add-ons, not scheduled

- **A companion Android app.** A small native app, installed directly rather than from the Play Store, that records Arrived and Departed without a tap by Android geofencing ([decision 0062](../decisions/0062-arrival-and-departure-by-one-tap.md)'s later option), and takes Tap to Pay itself with Stripe's Terminal SDK, so a card payment carries its job and needs no matching.
- **Arrived and Departed distances in use.** Watch the distances that job-screen taps record on real jobs, to see whether they are useful and how large a geofence should be ([decision 0141](../decisions/0141-the-day-of-a-job.md)).
- **The offline replay Worker's KV lists.** Deferred, the owner's choice. The Worker makes about 576 of Workers KV's 1,000 free list operations a day, so Cloudflare's "Workers KV 50% of daily limit" emails continue. The fix is to list KV once per 5-minute run and record a daily KV budget in the Worker's guide. Until then there is a risk: if lists reach the daily limit, replay fails until the next UTC day.
- **Customer contacts in Google Contacts.** Maybe later, as a second target beside Quo ([../reference/customer-contacts-in-quo.md](../reference/customer-contacts-in-quo.md)).
- **The Stripe API's current major release.** Last of all in the project, move from 2025-08-27.basil, checking every field the code reads ([decision 0147](../decisions/0147-stripe-api-version-2025-08-27-basil.md)).
