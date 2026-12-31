---
title: Decision records
summary: The index of every settled decision about the Dixie Detail system, with links to the record that explains each one.
audience: [owner, staff, developer]
visibility: internal
status: current
updated: 2026-12-30
tags: [decisions, index]
related: [docs/CONVENTIONS.md, docs/templates/decision-template.md]
---

# Decision records

Each decision has its own file with the context, the decision, the alternatives considered and the consequences. Numbers are permanent identifiers in the order decisions were recorded. A changed decision gets a new record that supersedes the old one; old records are never rewritten. How to add one is in [../CONVENTIONS.md](../CONVENTIONS.md#decision-records).

Records 0001 to 0028 were first kept as rows in a single table (`docs/decisions.md`); they were split into files on 2026-10-13 with their original numbers. Records 0029 to 0044 capture decisions made during planning and Phase 0 that had not yet been written down. Records 0045 to 0052 set the conventions Phase 1 builds on. Records 0053 and 0054 add owner-only payment methods, helper pay types, gift cards and vouchers found in the job history. Record 0055 sets how percentage promotions round. Records 0056 to 0062 come from the owner's plan review of 2026-10-17, before Phase 1 Step 3: scheduling settings, calendar sync, service times, the quoted price, vehicle classification rules, staff authorization and arrival taps. Record 0063 keeps the working repository private and publishes a rewritten public copy as a portfolio. Record 0064 lets the app read the repository's data/ folder, mounted read-only. Record 0065 makes the condition level lengthen the service time. Record 0066 sets how imported payments are kept out of the GnuCash export. Record 0071 sets how the vehicle catalog keeps each source's facts per model year (Phase 2 Step 1). Records 0072 and 0073 add the Motorcycles class and set how classification is applied per model year (Phase 2 Step 2), and record 0074 adds nameplates, one name per vehicle and majority voting after the owner's first dry run. Records 0075 and 0076 come from the owner's second dry run and the catalog screens (Phase 2 Step 3). Records 0077 to 0079 link customers' vehicles to the catalog without guessing, give the two imported motorcycle jobs their class and service, and set up the approval list (Phase 2 Step 4); record 0080 holds the fixes from the owner's first `link_vehicles` dry run. Record 0082 classes cars, wagons, crossovers, SUVs and minivans by measured size, after the vehicle size report, and supersedes the body-type classes and cars priced by doors. Record 0083 applies the size-based classes in one step with the new price book, adds vans before pickups, a pickup line and smoothing, and starts the approval list over; records 0084 to 0086 hold the fixes from the owner's first `apply_size_classes` dry run. Records 0087 and 0088 follow the server incident of 2026-11-03: restic never writes into a pipe, and a new kernel must pass the gosu test before it becomes the GRUB default. Record 0093 records the owner's confirmation of the quarter-hour rounding, and record 0094 the choices made building the availability check (Phase 3, Step 2). Records 0095 and 0096 follow the owner's first use of Step 2: canceling and removing jobs, booking off hours inline, calendar-style schedule views and the customer list. Record 0103, from the owner's rules of 2026-11-14 before Phase 3, Step 6, limits condition levels to Full Detail and Interior Only and books Level 3 by quote, changing records 0013 and 0065. Record 0104 leaves the website's unlicensed vehicle class pictures out of the public portfolio copy. Record 0105 sets how the website is built on Cloudflare Pages (Phase 3, Step 6): prices from the API at build time, a baked-in price table, and the offline piece. Records 0106 to 0108 are the owner's Phase 3 acceptance changes of 2026-11-18: add-ons go only with the services listed for them and Headlight Restoration becomes one, a default staff member on every new booking with a "needs you" list of decisions only (changing 0061 and 0101), and one text consent instead of two (superseding 0030). Records 0109 and 0110 are the owner's acceptance changes of 2026-11-19: the website's reviews kept in the control app and read through the public API, and one website list of payment methods with one Cash App. Records 0111 to 0118 come from the review of 2026-11-21: the portfolio built from an include list, confirming new customers' bookings, offline requests and address lookups, and dependency updates with container hardening (0116 to 0118: the Worker deployed without an edited file, hardened containers with the database started without gosu, and Dependabot with a maintenance list). Record 0119 moves the website to Astro 7, changing 0105's choice of version. Record 0120 moves to Pillow 13 and lets only the four accepted image decoders read a quote request photo. Records 0121 and 0122 follow up the review: the servers' Ubuntu 26.04 and its uutils `timeout`, Node 24, and how Dependabot's pull requests are reviewed and merged. Records 0123 to 0125 are the review's task B1: a separate public service and a photo sandbox, a sign-in lockout, and a stack that restarts itself, deploys in place and keeps the tunnel to Caddy. Records 0126 to 0129 are the review's task B2: the backup host's own two credentials, hourly backups to an append-only backup server and nightly to Backblaze B2 (superseding 0070 and 0089), production on a dedicated host, and a requests-only switch. Record 0132 drops left-out decisions from the public copy's index, adding to 0111.

## Open points

- **0037:** the Georgia tax treatment awaits the accountant's confirmation.

## All decisions

| # | Date | Area | Decision | Status |
| --- | --- | --- | --- | --- |
| [0001](0001-postgresql-and-django.md) | 2026-10-07 | stack | PostgreSQL and Django for the database, API and control app | accepted |
| [0002](0002-astro-on-cloudflare.md) | 2026-10-07 | stack | Astro static website on Cloudflare's free plan | accepted |
| [0003](0003-built-in-scheduling.md) | 2026-10-07 | scheduling | Build scheduling into the core app and retire Setmore | accepted |
| [0004](0004-home-server-hosting.md) | 2026-10-07 | hosting | Business data on the owner's home server | accepted |
| [0006](0006-two-google-calendars.md) | 2026-10-07 | calendar | Two Google Workspace calendars: Jobs and Time Off | accepted |
| [0007](0007-quo-phone-and-texts.md) | 2026-10-07 | phone | Quo for calls and texts, porting the business number after registration | accepted |
| [0008](0008-stripe-and-manual-payments.md) | 2026-10-07 | payments | Stripe for cards and Cash App Pay; a "paid" button for the rest; no deposit | accepted |
| [0009](0009-bitcoin-later-phase.md) | 2026-10-07 | payments | Bitcoin automation moves to its own phase after launch | accepted |
| [0010](0010-gnucash-stays.md) | 2026-10-07 | bookkeeping | GnuCash stays the general ledger, fed by an export | accepted |
| [0011](0011-price-matrix-supersedes-website.md) | 2026-10-07 | pricing | The price matrix supersedes every price on the old website | accepted |
| [0012](0012-maintenance-priced-from-full-detail.md) | 2026-10-07 | pricing | Maintenance plans are priced as a share of Full Detail | superseded in part by [0161](0161-monthly-maintenance-hours-and-two-person-crew-factor.md) |
| [0013](0013-condition-levels.md) | 2026-10-07 | pricing | Three condition levels add 0%, 10% or 20% | superseded |
| [0014](0014-cars-priced-by-doors.md) | 2026-10-07 | pricing | Cars are priced by doors, not seats | superseded |
| [0015](0015-crossover-three-row-price.md) | 2026-10-07 | pricing | Crossovers & Wagons gain a three-row price | superseded |
| [0016](0016-size-from-vehicle-data.md) | 2026-10-07 | booking | Derive the size variant from vehicle data; ask only when needed | superseded |
| [0017](0017-two-person-crew-time.md) | 2026-10-07 | crew | Two people take 60% of the one-person time | superseded in part by [0161](0161-monthly-maintenance-hours-and-two-person-crew-factor.md) |
| [0018](0018-monthly-maintenance-two-person-default.md) | 2026-10-07 | crew | Monthly Maintenance defaults to a two-person crew | accepted |
| [0019](0019-second-person-flag-at-8-hours.md) | 2026-10-07 | crew | Flag a second person at 8 one-person hours | accepted |
| [0020](0020-arrival-times-and-notice.md) | 2026-10-07 | booking | Arrival at 8:00, 8:30 or 9:00 AM, closed Sundays, two days' notice | accepted |
| [0021](0021-one-job-per-day.md) | 2026-10-07 | booking | One job per day, except two Monthly Maintenance jobs | superseded by [0056](0056-scheduling-rules-are-settings.md) |
| [0022](0022-second-monthly-job-timing.md) | 2026-10-07 | booking | Timing of the second Monthly Maintenance job | superseded by [0056](0056-scheduling-rules-are-settings.md), [0093](0093-quarter-hour-rounding-confirmed.md) and [0158](0158-business-hours-booking-policies-and-two-jobs-a-day.md) |
| [0023](0023-time-to-leave-alert.md) | 2026-10-07 | alerts | Time-to-leave alert at drive time plus 10 minutes | accepted |
| [0024](0024-google-maps-platform.md) | 2026-10-07 | maps | Google Maps Platform for address suggestions and drive times | accepted |
| [0025](0025-sales-tax-by-service-address.md) | 2026-10-07 | tax | Sales tax added on top at the service address's rate | accepted |
| [0026](0026-carrier-registration-timing.md) | 2026-10-08 | texting | Submit text registration when the new booking form is public | superseded |
| [0029](0029-vehicle-data-from-epa-and-nhtsa.md) | 2026-10-07 | vehicles | Vehicle data from EPA FuelEconomy.gov and NHTSA vPIC | superseded |
| [0030](0030-two-text-consents.md) | 2026-10-07 | texting | Two separate text consents: appointment and follow-up | superseded |
| [0031](0031-website-design-direction.md) | 2026-10-10 | website | Website design direction: red base, navy accent, familiar sections kept | accepted |
| [0032](0032-address-validation-with-places.md) | 2026-10-10 | booking | Booking addresses validated with Google Places Autocomplete | accepted |
| [0033](0033-pricebook-versions-and-line-snapshots.md) | 2026-10-11 | pricing | Pricebook versions with line snapshots on every appointment | accepted |
| [0034](0034-quiet-customer-matching.md) | 2026-10-11 | customers | Returning customers matched quietly by phone number | accepted |
| [0035](0035-gnucash-account-mapping.md) | 2026-10-11 | bookkeeping | GnuCash account mapping and booked-when-paid | accepted |
| [0036](0036-baserow-import.md) | 2026-10-11 | migration | One-time import from Baserow, with Setmore filling gaps | accepted |
| [0037](0037-approved-out-of-area-addresses.md) | 2026-10-11 | tax | Approved out-of-area addresses, with no Tennessee tax | accepted |
| [0039](0039-healthchecks-monitoring.md) | 2026-10-12 | monitoring | Healthchecks.io for outside monitoring | accepted |
| [0043](0043-workstation-git-over-https.md) | 2026-10-13 | security | Workstation Git over HTTPS with the GitHub CLI keyring | accepted |
| [0044](0044-documentation-as-code.md) | 2026-10-13 | documentation | Documentation lives in the repository as Markdown and YAML | accepted |
| [0046](0046-control-app-django-htmx.md) | 2026-10-14 | control-app | Control app screens are Django pages with htmx, mobile-first and installable; Django admin for superusers only | accepted |
| [0047](0047-money-as-exact-decimals.md) | 2026-10-14 | pricing | Money is stored as exact decimals, never floating point | accepted |
| [0048](0048-times-utc-shown-eastern.md) | 2026-10-14 | scheduling | Times are stored in UTC and shown in Eastern | accepted |
| [0049](0049-phone-numbers-ten-digits.md) | 2026-10-14 | customers | Phone numbers are stored as 10 digits | accepted |
| [0050](0050-change-history-simple-history.md) | 2026-10-14 | stack | django-simple-history records changes to the pricebook, customers, vehicles and appointments | accepted |
| [0051](0051-baserow-ids-kept-on-import.md) | 2026-10-14 | migration | Imported records keep their Baserow ids so the import can be re-run before launch | accepted |
| [0053](0053-check-and-trade-owner-only.md) | 2026-10-14 | payments | Check and trade are owner-only payment methods; helper pay follows the pay type | accepted |
| [0054](0054-gift-cards-and-vouchers.md) | 2026-10-14 | payments | Gift cards are a balance owed until used; vouchers are promotions | accepted |
| [0055](0055-percentage-promotions-round-to-the-cent.md) | 2026-10-14 | pricing | Percentage promotions round to the nearest cent | accepted |
| [0056](0056-scheduling-rules-are-settings.md) | 2026-10-17 | scheduling | Scheduling rules are settings, checked by one availability check | superseded in part by [0158](0158-business-hours-booking-policies-and-two-jobs-a-day.md) and [0161](0161-monthly-maintenance-hours-and-two-person-crew-factor.md) |
| [0057](0057-calendar-sync-and-conflict-rules.md) | 2026-10-17 | calendar | Calendar sync and conflict rules: the app writes Jobs, reads Time Off, and neither calendar changes an appointment | accepted |
| [0058](0058-service-times-exclude-setup-and-breakdown.md) | 2026-10-17 | pricing | Service times in the price matrix exclude setup and breakdown | accepted |
| [0059](0059-quoted-price-is-price-of-record.md) | 2026-10-17 | pricing | The quoted price is the price of record | accepted |
| [0060](0060-vehicle-classification-rules-are-data.md) | 2026-10-17 | vehicles | Vehicle classification rules are data the owner edits | superseded |
| [0061](0061-staff-authorized-per-service.md) | 2026-10-17 | staff | Staff are authorized per service, and a manager assigns staff to each job | accepted |
| [0062](0062-arrival-and-departure-by-one-tap.md) | 2026-10-17 | scheduling | Arrival and departure times are recorded by one tap | accepted |
| [0063](0063-public-portfolio-copy.md) | 2026-10-17 | repository | The working repository stays private; a rewritten public copy serves as a portfolio | accepted |
| [0064](0064-app-reads-data-folder-read-only.md) | 2026-10-17 | infrastructure | The app reads the repository's data/ folder, mounted read-only | accepted |
| [0065](0065-condition-lengthens-service-time.md) | 2026-10-17 | pricing | The condition level lengthens the main service's service time | superseded |
| [0066](0066-imported-payments-already-in-the-books.md) | 2026-10-17 | migration | Imported payments are held by an "already in GnuCash" export batch; a split keeps both methods | accepted |
| [0067](0067-color-tells-identical-vehicles-apart.md) | 2026-10-18 | booking | An optional color tells a returning customer's identical vehicles apart | accepted |
| [0068](0068-control-app-https-static-and-sign-in.md) | 2026-10-18 | control-app | The control app learns HTTPS from Caddy, serves its own static files and needs sign-in on every page | accepted |
| [0069](0069-booking-staffing-and-publishing-in-the-control-app.md) | 2026-10-18 | control-app | How the control app books, re-prices, staffs and publishes | accepted |
| [0071](0071-vehicle-facts-per-model-year-and-source.md) | 2026-10-22 | vehicles | Vehicle facts are kept per model year and per source | accepted |
| [0072](0072-motorcycles-class.md) | 2026-10-22 | pricing | Motorcycles become a vehicle class with one service, Motorcycle Detail at $100 | superseded in part by [0083](0083-applying-the-size-based-classes.md) and [0158](0158-business-hours-booking-policies-and-two-jobs-a-day.md) |
| [0073](0073-classification-per-model-year.md) | 2026-10-22 | vehicles | Vehicle classification is applied per model year, with straddling and disputed facts sent to review | accepted |
| [0074](0074-nameplates-aliases-and-majority.md) | 2026-10-22 | vehicles | Models are the nameplates customers know, and a rule goes by most of a model year's rows | accepted |
| [0075](0075-unpublished-years-and-canadian-nameplates.md) | 2026-10-23 | vehicles | A model year the EPA has not published takes its model's nearest classified year, and Canadian trims split by nameplate | accepted |
| [0076](0076-catalog-screens-in-the-control-app.md) | 2026-10-23 | control-app | The control app's catalog screens: managers change, a rule or class setting is previewed, every change is logged | accepted |
| [0077](0077-linking-vehicles-to-the-catalog.md) | 2026-10-24 | vehicles | Customers' vehicles are linked to the catalog by name without guessing, and a class changes only on the owner's tap | accepted |
| [0078](0078-imported-motorcycle-jobs-get-their-class.md) | 2026-10-24 | migration | The two imported motorcycle jobs get the Motorcycles class and the Motorcycle Detail service, with their amounts as imported | accepted |
| [0079](0079-approval-list.md) | 2026-10-24 | vehicles | The approval list: models in the job history, a spot-check list and mixed-class models, approved by year range and cleared by any change | superseded |
| [0080](0080-link-vehicles-follow-up.md) | 2026-10-24 | vehicles | Vehicles with no year link by make and model, customer aliases can hold for some years, and motorcycle-only makes give the Motorcycles class | accepted |
| [0081](0081-monthly-vehicle-data-refresh.md) | 2026-10-24 | vehicles | The vehicle data is refreshed on the first Sunday of each month, and a refresh never changes the class of a model the owner relies on | accepted |
| [0082](0082-size-based-vehicle-classes.md) | 2026-10-26 | vehicles | Cars, wagons, crossovers, SUVs and minivans are classed by measured size | superseded in part by [0159](0159-small-medium-line-at-473-and-smoothing-measured-years-only.md) |
| [0083](0083-applying-the-size-based-classes.md) | 2026-10-28 | vehicles | The size-based classes are applied in one step with the new price book, with vans before pickups, a pickup line at 760 cu ft and smoothing | superseded in part by [0159](0159-small-medium-line-at-473-and-smoothing-measured-years-only.md) |
| [0084](0084-booked-jobs-with-no-vehicle-or-class.md) | 2026-10-28 | pricing | A booked job in a retired class with no vehicle, class or size is not re-priced and is checked by hand | accepted |
| [0085](0085-size-class-fixes-after-the-first-dry-run.md) | 2026-10-28 | vehicles | Fixes from the first apply_size_classes dry run: seat rows, pickups in every year, full-size vans by nameplate, the Escalade | accepted |
| [0086](0086-three-row-floor-after-seat-rows.md) | 2026-10-28 | vehicles | The three-row floor runs after seat rows are final, so every three-row vehicle under the Medium line is Medium | accepted |
| [0087](0087-restic-never-writes-into-a-pipe.md) | 2026-11-04 | backups | restic never writes into a pipe, and the restore test downloads the snapshot into memory first | accepted |
| [0088](0088-kernels-tested-before-default.md) | 2026-11-04 | infrastructure | A new kernel is booted once and must pass the gosu test before it becomes the GRUB default | accepted |
| [0089](0089-backup-rides-out-a-slow-drive.md) | 2026-11-06 | backups | The nightly backup waits longer for Google Drive, retries each restic step twice, and calls Drive gently | superseded by [0127](0127-hourly-backups-to-the-backup-host-and-nightly-to-backblaze.md) |
| [0090](0090-tax-rates-from-the-state-boundaries.md) | 2026-11-06 | tax | Addresses record how they were verified, and tax rates come from the state's boundaries, matched on the server and approved by the owner | superseded in part by [0173](0173-a-weekly-tax-rate-check-that-tells-an-unavailable-source-from-a-change.md) |
| [0091](0091-google-calls-counted-capped-and-cached.md) | 2026-11-06 | maps | Google calls are counted and capped per day, drive times are cached by address pair and hour, and the home base lives in the database | accepted |
| [0092](0092-google-fallback-and-locations-set-by-hand.md) | 2026-11-06 | maps | A typed address the Census geocoder cannot find is searched with Google and used only if it agrees, or its location is set by hand | accepted |
| [0093](0093-quarter-hour-rounding-confirmed.md) | 2026-11-04 | scheduling | A later job's start is rounded up to the next quarter hour | accepted |
| [0094](0094-how-the-availability-check-places-and-shares.md) | 2026-11-07 | scheduling | How the availability check places a later job, counts a shared day and lets a manager override | accepted |
| [0095](0095-canceling-and-removing-jobs.md) | 2026-11-07 | scheduling | Canceling a job, and removing one created by mistake | superseded in part by [0190](0190-receipts-sent-by-hand-from-one-page.md) |
| [0096](0096-booking-off-hours-inline-and-calendar-views.md) | 2026-11-07 | control-app | Booking off hours inline, calendar-style schedule views and the customer list | accepted |
| [0097](0097-rules-alert-before-services-and-schedule-view-bar.md) | 2026-11-07 | control-app | The rules alert before the services are chosen, and the schedule's view bar | accepted |
| [0098](0098-calendar-sync-queue-and-worker.md) | 2026-11-07 | calendar | The Google Calendar sync: a queue in PostgreSQL, a worker container and a nightly check | accepted |
| [0099](0099-quote-requests-with-photos.md) | 2026-11-08 | booking | Quote requests, with optional photos, for jobs the site can't price | accepted |
| [0100](0100-public-api-quotes-and-bookings.md) | 2026-11-08 | booking | The public API: unguessable quotes, a day lock on booking, signed offline requests and test records | accepted |
| [0101](0101-website-bookings-in-the-control-app.md) | 2026-11-08 | booking | Website bookings in the control app: how matching, the four actions, requests and the needs-you list work | accepted |
| [0102](0102-removing-or-canceling-a-job-booked-from-a-request.md) | 2026-11-08 | booking | A job booked from a website request: removing it reopens the request, canceling it closes it | accepted |
| [0103](0103-service-levels-for-interior-work-and-level-3-by-quote.md) | 2026-11-14 | pricing | Condition levels apply only to interior work, and Level 3 is booked by quote | superseded in part by [0188](0188-a-changed-job-keeps-its-agreed-prices.md) |
| [0104](0104-portfolio-copy-leaves-out-unlicensed-pictures.md) | 2026-11-14 | repository | The public portfolio copy leaves out the vehicle class pictures | accepted |
| [0105](0105-the-website-on-cloudflare-pages.md) | 2026-11-14 | website | The website on Cloudflare Pages: built from the API, a baked-in price table, and an offline piece in Pages Functions, KV and a scheduled Worker | accepted |
| [0106](0106-add-ons-go-with-listed-services.md) | 2026-11-18 | pricing | Headlight Restoration is an add-on, and which add-ons go with which service is pricebook data | accepted |
| [0107](0107-default-staff-and-needs-you-for-decisions.md) | 2026-11-18 | control-app | A default staff member is assigned to every new booking, and "needs you" holds only what needs a decision | accepted |
| [0108](0108-one-text-consent.md) | 2026-11-18 | texting | One text consent, for texts about a booked job, including one review request | accepted |
| [0109](0109-reviews-kept-in-the-control-app.md) | 2026-11-19 | website | Website reviews are kept in the control app and read by the site's build through the public API | accepted |
| [0110](0110-one-website-list-of-payment-methods.md) | 2026-11-19 | payments | The website offers one list of payment methods, one entry per method, with one Cash App | accepted |
| [0112](0112-confirming-bookings-from-new-customers.md) | 2026-11-21 | booking | A new customer's website booking holds its time but waits to be confirmed, within two caps | accepted |
| [0113](0113-one-answer-for-a-booking-that-becomes-a-request.md) | 2026-11-21 | booking | Every website booking that becomes a request gets one answer, which never mentions an existing booking | accepted |
| [0114](0114-offline-requests-kept-whatever-they-hold.md) | 2026-11-21 | website | Offline requests are kept whatever they hold, and the replay Worker reports to Healthchecks | accepted |
| [0115](0115-address-lookup-sessions-and-a-public-share.md) | 2026-11-21 | website | Website address lookups need a Turnstile-opened session and stop at a public share of the daily cap | accepted |
| [0116](0116-worker-deploys-look-up-the-namespace.md) | 2026-11-21 | website | The offline replay Worker is deployed by a script that looks its KV namespace up by name | accepted |
| [0117](0117-hardened-containers-and-the-database-without-gosu.md) | 2026-11-21 | infrastructure | Every container is hardened, and the database runs as the postgres user so gosu is never called | accepted |
| [0118](0118-dependabot-and-a-maintenance-list.md) | 2026-11-21 | infrastructure | Dependabot sends weekly grouped updates, and a maintenance list tracks every component | superseded in part by [0193](0193-github-tests-run-by-hand.md) and [0194](0194-github-tests-dependabot-and-server-scripts-by-itself.md) |
| [0119](0119-the-website-moves-to-astro-7.md) | 2026-11-21 | website | The website moves to Astro 7, because Astro 5 no longer gets security fixes | accepted |
| [0120](0120-photo-uploads-reach-only-four-decoders.md) | 2026-11-21 | booking | Quote request photos reach only Pillow's four accepted decoders, on Pillow 13 | accepted |
| [0121](0121-ubuntu-26-04-gnu-timeout-and-node-24.md) | 2026-11-22 | infrastructure | On Ubuntu 26.04 the backup uses GNU's timeout, the ops scripts are tested on 26.04, and the site moves to Node 24 | accepted |
| [0122](0122-dependabot-pull-requests-reviewed-and-merged-after-launch.md) | 2026-11-22 | infrastructure | The maintenance assistant reviews every Dependabot pull request, and after launch may merge minor, patch and security updates whose checks have all passed | superseded in part by [0193](0193-github-tests-run-by-hand.md) and [0194](0194-github-tests-dependabot-and-server-scripts-by-itself.md) |
| [0123](0123-a-separate-public-service-and-a-photo-sandbox.md) | 2026-11-22 | infrastructure | The public API is its own service, and photos are decoded in a sandboxed worker | accepted |
| [0124](0124-sign-in-lockout.md) | 2026-11-22 | control app | Control app sign-ins lock out after 5 failures in 15 minutes, by username and by address | accepted |
| [0125](0125-the-stack-restarts-itself-deploys-in-place-and-the-tunnel-reaches-only-caddy.md) | 2026-11-22 | infrastructure | The stack restarts itself, deploys never take it down first, the health check has its own credential, and the tunnel can reach only Caddy | accepted |
| [0126](0126-the-backup-host-keeps-two-secrets-as-systemd-credentials.md) | 2026-11-22 | security | The backup host has no Bitwarden access and keeps its two secrets as systemd credentials | accepted |
| [0127](0127-hourly-backups-to-the-backup-host-and-nightly-to-backblaze.md) | 2026-11-22 | backups | Hourly backups to an append-only backup server on the backup host, and nightly to Backblaze B2 | accepted |
| [0128](0128-production-on-a-dedicated-host.md) | 2026-11-22 | infrastructure | Production on a dedicated host, with its own firewall, a shared UPS, a monitor account and a closed tailnet tag | accepted |
| [0129](0129-a-requests-only-switch.md) | 2026-11-22 | website | A requests-only switch pauses online booking while the request form keeps working | accepted |
| [0132](0132-the-public-decision-index-lists-only-public-decisions.md) | 2026-11-25 | repository | The public decision index lists only public decisions | accepted |
| [0133](0133-texting-through-quo.md) | 2026-11-25 | texting | Texts go through an outbox the calendar worker sends through Quo, behind a mode switch, consent, STOP and quiet hours | superseded in part by [0162](0162-the-carriers-keywords.md) |
| [0134](0134-text-parts-counted-by-encoding.md) | 2026-11-25 | texting | Text wording is checked by parts in the encoding it will use, and curly quotes and dashes are made plain | accepted |
| [0135](0135-quo-status-from-the-services-that-hold-the-secrets.md) | 2026-11-26 | texting | The Texts screen shows the Quo status recorded by the services that hold the Quo secrets | accepted |
| [0136](0136-the-reminder-and-the-review-request.md) | 2026-11-26 | texting | A scheduler queues the evening-before reminder, with preparation notes, and one review request after a completed job | superseded in part by [0163](0163-request-google-review-per-customer.md) |
| [0137](0137-vehicle-placeholders.md) | 2026-11-26 | texting | Every text tied to a job may name its vehicle: {make}, {model} and {vehicle}, with fallbacks | accepted |
| [0138](0138-the-owners-placeholder-names.md) | 2026-11-26 | texting | The text placeholders take the owner's names, and {date} gives the short month | accepted |
| [0139](0139-reply-stop-to-stop-texts-and-stop-on-needs-you.md) | 2026-11-26 | texting | The opt-out line is "Reply STOP to stop texts.", and a STOP goes on needs you | accepted |
| [0140](0140-push-notifications-in-the-control-app.md) | 2026-11-26 | control-app | Push notifications in the control app | accepted |
| [0141](0141-the-day-of-a-job.md) | 2026-11-26 | scheduling | The day of a job: morning drives, time to leave, On my way, Arrived and Departed | accepted |
| [0142](0142-quiet-hours-by-trigger.md) | 2026-11-27 | texting | Quiet hours by trigger: a text the customer just caused goes at once | accepted |
| [0143](0143-one-formatter-per-placeholder.md) | 2026-11-27 | texting | One formatter per text placeholder, shared by sending, the preview and the two-part check | accepted |
| [0144](0144-recording-payments-and-stripe-pay-links.md) | 2026-11-27 | payments | Recording payments, short Stripe pay links, receipts and refunds | superseded in part by [0190](0190-receipts-sent-by-hand-from-one-page.md) |
| [0145](0145-matching-tap-to-pay-payments.md) | 2026-11-27 | payments | Matching Tap to Pay payments, and payments before the launch | accepted |
| [0146](0146-selling-and-redeeming-gift-cards.md) | 2026-11-29 | payments | Selling, redeeming and voiding gift cards | accepted |
| [0147](0147-stripe-api-version-2025-08-27-basil.md) | 2026-12-01 | payments | Stripe API version 2025-08-27.basil, to match the live webhook | accepted |
| [0148](0148-notification-settings-and-one-way-to-notify.md) | 2026-12-02 | control-app | Notification settings per person, and every notification through one function | superseded in part by [0162](0162-the-carriers-keywords.md) and [0166](0166-the-staff-account-link.md) |
| [0149](0149-call-and-text-buttons-open-quo.md) | 2026-12-02 | control-app | Call and text buttons open Quo on Android | accepted |
| [0150](0150-test-records-cleanup-covers-phase-4.md) | 2026-12-02 | control-app | The test records cleanup covers Phase 4's records | accepted |
| [0151](0151-business-number-ported-before-the-re-registration.md) | 2026-12-03 | texting | The business number is ported to Quo before the re-registration | accepted |
| [0152](0152-five-tabs-and-a-ui-guide.md) | 2026-12-03 | control-app | Five tabs, a UI guide and the Admin tab | accepted |
| [0153](0153-check-availability.md) | 2026-12-03 | control-app | Check availability replaces Open times | accepted |
| [0154](0154-compact-day-buttons.md) | 2026-12-03 | control-app | Compact day buttons on Check availability | accepted |
| [0155](0155-the-price-tab.md) | 2026-12-03 | control-app | The Price tab and the quick price check | accepted |
| [0156](0156-the-alerts-tab.md) | 2026-12-03 | control-app | The Alerts tab: one name, six groups, one row an item | accepted |
| [0157](0157-shared-form-controls.md) | 2026-12-03 | control-app | Shared form controls: condition, crew, phone, vehicle and the customer step | accepted |
| [0158](0158-business-hours-booking-policies-and-two-jobs-a-day.md) | 2026-12-03 | scheduling | Business hours, booking policies and two jobs a day | accepted |
| [0159](0159-small-medium-line-at-473-and-smoothing-measured-years-only.md) | 2026-12-04 | vehicles | The Small/Medium line moves to 473 cubic feet, and smoothing uses only measured model years | accepted |
| [0160](0160-launch-readiness.md) | 2026-12-04 | website | Launch readiness: one indexable address, old addresses redirected, a quiet final import and consent by phone | superseded in part by [0165](0165-how-each-customer-agreed-to-texts.md) |
| [0161](0161-monthly-maintenance-hours-and-two-person-crew-factor.md) | 2026-12-04 | crew | Monthly Maintenance takes 75% of the Full Detail hours, and two people take 75% of the one-person time | accepted |
| [0162](0162-the-carriers-keywords.md) | 2026-12-08 | texting | The carrier answers its keywords; the system's replies to HELP and START are switches, off by default | accepted |
| [0163](0163-request-google-review-per-customer.md) | 2026-12-08 | texting | A customer-level "Request Google review" switch, and the job's box becomes "Request Google review" | superseded in part by [0164](0164-the-review-box-follows-the-jobs-timeline.md) |
| [0164](0164-the-review-box-follows-the-jobs-timeline.md) | 2026-12-08 | texting | The job's "Request Google review" box counts the 90 days from the job's date and says what happened after completion | accepted |
| [0165](0165-how-each-customer-agreed-to-texts.md) | 2026-12-08 | texting | Text consent records how the customer agreed: in person or on the phone, or by a yes to the question texted by hand | accepted |
| [0166](0166-the-staff-account-link.md) | 2026-12-09 | control-app | A staff record keeps its control app account until someone changes it, and managers are told when there is none | accepted |
| [0167](0167-blocked-time-on-the-schedule.md) | 2026-12-09 | control-app | Time Off and closed dates show on every schedule view, from the stored copy | accepted |
| [0168](0168-current-and-previous-records-and-the-catalog-on-the-vehicle-screen.md) | 2026-12-10 | control-app | Current and Previous switches, address suggestions, and the catalog's class on a customer's vehicle | accepted |
| [0169](0169-an-advance-reminder-for-jobs-booked-well-ahead.md) | 2026-12-11 | texting | An advance reminder days before a job booked well ahead | accepted |
| [0170](0170-payments-recorded-by-amount-received.md) | 2026-12-11 | billing | Payments are recorded by the amount received, and the app works out the tip | accepted |
| [0171](0171-customer-pricing-rules.md) | 2026-12-11 | pricing | Customers can have their own pricing rules, and each service gets at most one discount | superseded in part by [0188](0188-a-changed-job-keeps-its-agreed-prices.md) and [0189](0189-promotions-apply-by-the-day-a-price-is-set.md) |
| [0172](0172-website-and-control-app-scheduling-windows.md) | 2026-12-13 | scheduling | Separate scheduling windows for the website and the control app | accepted |
| [0173](0173-a-weekly-tax-rate-check-that-tells-an-unavailable-source-from-a-change.md) | 2026-12-14 | tax | A weekly tax rate check that tells an unavailable source from a rate change | accepted |
| [0174](0174-customer-contacts-in-quo.md) | 2026-12-17 | integrations | Customer contacts pushed one way to Quo, with every match left to the owner | accepted |
| [0175](0175-quo-contacts-after-the-probe.md) | 2026-12-17 | integrations | Quo contacts after the probe and the first dry run | accepted |
| [0176](0176-control-app-v2.md) | 2026-12-22 | control-app | Control app V2.0: Today, Book, More, the bell and few words | accepted |
| [0177](0177-move-and-reprice.md) | 2026-12-22 | control-app | Move and Reprice, and a price typed after tax | superseded in part by [0186](0186-quoted-not-booked-and-a-customers-own-alerts.md) and [0188](0188-a-changed-job-keeps-its-agreed-prices.md) |
| [0178](0178-today-and-completed.md) | 2026-12-22 | control-app | Today, what the app opens on, and Completed for Departed | accepted |
| [0179](0179-the-job-and-payment-screens.md) | 2026-12-22 | control-app | The job and payment screens, and Completed as the only way to finish | accepted |
| [0180](0180-one-screen-for-price-and-open-times.md) | 2026-12-22 | control-app | One screen for price and open times, and a new customer saved in one form | accepted |
| [0181](0181-the-customer-screens.md) | 2026-12-22 | control-app | The customer list and the customer screen in four parts | accepted |
| [0182](0182-alerts-requests-and-money.md) | 2026-12-23 | control-app | Alerts with only what is open, one request screen, one difference a card, and the money screens | accepted |
| [0183](0183-settings-in-folds.md) | 2026-12-23 | control-app | Settings in one line each, opening to edit, and Texts in four parts | accepted |
| [0184](0184-one-service-at-a-time-and-a-vehicle-in-folds.md) | 2026-12-23 | control-app | One service at a time in the pricebook, and a vehicle's class before its folds | accepted |
| [0185](0185-version-2-0-and-its-checks.md) | 2026-12-23 | control-app | Version 2.0 is finished, and the test run keeps its limits | accepted |
| [0186](0186-quoted-not-booked-and-a-customers-own-alerts.md) | 2026-12-23 | control-app | Quoted, not booked, and a customer's own alerts | accepted |
| [0187](0187-test-records-cleanup-keeps-what-is-in-use.md) | 2026-12-23 | control-app | The test records cleanup keeps what is in use and goes on | accepted |
| [0188](0188-a-changed-job-keeps-its-agreed-prices.md) | 2026-12-27 | pricing | A changed job keeps its agreed prices | superseded in part by [0189](0189-promotions-apply-by-the-day-a-price-is-set.md) |
| [0189](0189-promotions-apply-by-the-day-a-price-is-set.md) | 2026-12-27 | pricing | Promotions apply by the day a price is set | accepted |
| [0190](0190-receipts-sent-by-hand-from-one-page.md) | 2026-12-27 | payments | Receipts are sent by hand, from one page per job | accepted |
| [0191](0191-an-unlisted-page-for-the-job-signs-qr-code.md) | 2026-12-28 | website | An unlisted page for the job sign's QR code | accepted |
| [0192](0192-closed-days-as-ranges-with-a-note-on-the-website.md) | 2026-12-29 | scheduling | Closed days as ranges and yearly repeats, with a note on the website | accepted |
| [0193](0193-github-tests-run-by-hand.md) | 2026-12-29 | repository | GitHub runs the tests only when started by hand | superseded in part by [0194](0194-github-tests-dependabot-and-server-scripts-by-itself.md) |
| [0194](0194-github-tests-dependabot-and-server-scripts-by-itself.md) | 2026-12-30 | repository | GitHub tests Dependabot's pull requests and the server scripts by itself | accepted |
| [0195](0195-npm-overrides-end-by-a-test.md) | 2026-12-30 | website | A test ends a temporary npm override | accepted |
| [0196](0196-a-changed-caddyfile-recreates-caddy.md) | 2026-12-30 | infrastructure | A deploy checks the Caddyfile, recreates Caddy when it changed, and asks the public door | accepted |
| [0197](0197-two-line-sale-prices-a-closed-day-sentence-and-schedule-under-more.md) | 2026-12-30 | website | Two-line sale prices, a sentence for closed days, and Schedule under More | accepted |
| [0198](0198-one-vehicle-and-address-control-and-a-whole-new-customer.md) | 2026-12-30 | control-app | One vehicle control and one address control, and a new customer saved whole | accepted |
| [0199](0199-gift-cards-for-a-service.md) | 2026-12-30 | payments | Gift cards sold for a service, and an unpaid sale that is not a card | accepted |
| [0200](0200-a-gift-cards-buyer-is-optional.md) | 2026-12-30 | payments | A gift card's buyer is optional, and its channel is kept | accepted |
| [0201](0201-a-tip-with-a-gift-card.md) | 2026-12-30 | payments | A tip with a gift card sale | accepted |
| [0202](0202-text-as-a-gift-card-channel.md) | 2026-12-30 | payments | Text is a gift card sale's channel | accepted |
| [0203](0203-receipts-emailed-through-gmail.md) | 2026-12-30 | payments | The control app emails receipts, through the owner's Gmail | accepted |
| [0204](0204-sale-and-its-name-at-the-right.md) | 2026-12-30 | website | SALE and the sale's name, at the right beside the sale price | accepted |
| [0111](0111-portfolio-from-an-allowlist.md) | 2026-11-21 | repository | The public portfolio copy is built from an include list, without operations docs or restricted files | accepted |
