---
title: Dixie Detail documentation
summary: The starting point for all documentation about the Dixie Detail business system, with a map of every document and how to use them.
audience: [owner, staff, developer]
visibility: internal
status: current
updated: 2026-12-30
tags: [index, documentation]
related: [docs/CONVENTIONS.md, data/README.md, llms.txt]
---

# Dixie Detail documentation

This folder explains the Dixie Detail business system: why it exists, how it is built, the business rules it follows, every decision behind it, and how to run it. It is written for the owner, future staff, developers and AI assistants alike.

**Where things stand (2026-12-19):** Phases 0 (Foundations), 1 (Core data and control app), 2 (Vehicle catalog), 3 (Scheduling and website), 4 (Texts, alerts and payments) and 5 (Launch) are complete. The business has run on the system since the launch on 2026-12-07. The server decides open times, prices each job with sales tax and takes bookings through the public API, the calendars mirror the database, and the new website with the booking form runs on dixiedetail.com. The system texts customers through Quo, live since 2026-12-09, sends push notifications to the control app, runs the day of a job, and takes payments by Stripe, by hand and by gift card. Phase 6 (Back office) is next, after a short after-launch list. See [overview/roadmap.md](overview/roadmap.md).

## Start here

- New to the project: [overview/project-goals.md](overview/project-goals.md), then [architecture/system-overview.md](architecture/system-overview.md).
- Looking up a rule: the reference section below, and the [glossary](overview/glossary.md) for terms.
- Wondering why something is the way it is: [decisions/README.md](decisions/README.md).
- Fixing something on the server: [operations/troubleshooting.md](operations/troubleshooting.md).
- Writing or changing docs: [CONVENTIONS.md](CONVENTIONS.md).

## How to read the labels

Every page starts with a header block. `status` matters most: **current** describes something that exists today, **planned** describes a design not built yet, and **historical** is a record kept for context. `visibility: restricted` marks infrastructure and security pages meant for the owner and developers only.

## Overview: why the system exists and the vocabulary

| Document | Summary | Status |
| --- | --- | --- |
| [Business profile](overview/business-profile.md) | Who Dixie Detail is, what it sells, where it works, how it is staffed and paid, and which tools it uses today. | current |
| [Glossary](overview/glossary.md) | The exact meaning of every business and technical term used in the Dixie Detail documentation, so people and AI use each word one way. | current |
| [Project goals and scope](overview/project-goals.md) | Why the Dixie Detail business system is being built, what it must achieve, what it deliberately leaves out, and how success is judged. | current |
| [Roadmap and phase status](overview/roadmap.md) | The eight build phases, what each delivers, the test that ends it, and where the project stands now. | current |
| [Running costs](overview/running-costs.md) | What the finished system costs to run each month, item by item, with the date each figure was checked. | current |

## Architecture: how it is built

| Document | Summary | Status |
| --- | --- | --- |
| [Backups and monitoring design](architecture/backups-and-monitoring.md) | How the database and photos are backed up every hour to the append-only backup server on the backup host and every night to Backblaze B2, how long copies are kept, and how Healthchecks.io watches it all. | current |
| [Data model](architecture/data-model.md) | The records the database holds across all nine business areas, as built in Phase 1, with a diagram of the main records and what each one is for. | current |
| [Outside services and integrations](architecture/integrations.md) | Every outside service the system uses or will use, what it does for the business, which phase connects it, and how it talks to the core app. | current |
| [Keeping components current](architecture/keeping-components-current.md) | How the system's components are kept up to date - Dependabot's weekly pull requests, the planned major upgrades, and the maintenance list of pins and end-of-life dates. | current |
| [Network and access](architecture/network-and-access.md) | How staff reach the private control app over Tailscale, how the public reaches only the health page and booking API through the Cloudflare Tunnel, and which host names the app accepts. | current |
| [Secrets architecture](architecture/secrets.md) | How every key, password and token is kept in Bitwarden Secrets Manager, how the server holds one encrypted token, and how secrets reach containers without touching disk. | current |
| [Server and Docker stack](architecture/server-and-stack.md) | The two hosts' hardware and folders, the containers of the Docker stack, and the systemd units and scripts that start, deploy, back up, firewall and watch it. | current |
| [System overview](architecture/system-overview.md) | The parts of the Dixie Detail business system, how they connect, how data moves between them, and the principles every part follows. | current |

## Reference: business rules and behavior

| Document | Summary | Status |
| --- | --- | --- |
| [Customer booking flow](reference/booking-flow.md) | The seven booking steps on the website, the running estimate card, address and phone entry, the quote request form, and the request a time form used while the server or Google can't be reached. | current |
| [Bookkeeping with GnuCash](reference/bookkeeping-gnucash.md) | How paid jobs, fees, payouts and refunds become balanced GnuCash transactions, which accounts each event posts to, and the CSV layout the owner imports. | current |
| [Settings and secrets reference](reference/configuration.md) | How the system's configuration is split between non-secret settings in .env and secrets in Bitwarden, with rules for adding or renaming either. | current |
| [Control app](reference/control-app.md) | The private web app the owner and staff use to run the business, the screens built so far, the areas still to come, and the rules it follows. | current |
| [Customer contacts in Quo](reference/customer-contacts-in-quo.md) | How customers and second contacts are pushed one way to Quo's contacts, what each contact holds, when it is sent, how a match with a contact already in Quo waits for the owner, and what Quo's API allows. | current |
| [Moving existing records](reference/data-migration.md) | How customers, vehicles, appointments, payments and staff are imported from Baserow, with Setmore filling gaps, how each export format is converted, and how re-runs update. | current |
| [Payments](reference/payments.md) | How each payment method is taken at the job and marked paid, and the payment rules that apply to every appointment. | current |
| [When prices or services change](reference/pricebook-changes.md) | How pricebook edits are published as versions with an effective date, why completed jobs never change, and how the owner decides case by case for booked jobs. | current |
| [Pricing rules](reference/pricing.md) | How every price is built from the price matrix, which add-ons go with which service, what size variants mean, how condition and crew size change price and time, and why the quote is the price of record. | current |
| [Public API](reference/public-api.md) | Every endpoint the website calls under /api/public/v1/, what each takes and answers, the quote, booking and quote request rules, and the abuse, privacy and test-record controls. | current |
| [Returning customers and quiet matching](reference/returning-customers.md) | How a website booking or request is matched to a customer by mobile number without showing anything, which bookings are confirmed at once, and how the owner resolves differences. | current |
| [Sales tax](reference/sales-tax.md) | How sales tax is added at the rate for the customer's service address, how the rate is found and kept current, how approved out-of-area addresses are treated, and how collected tax is tracked until remitted. | current |
| [Scheduling, calendars and time-to-leave alerts](reference/scheduling-and-calendars.md) | The scheduling settings and the one availability check that decide which days and start times are open, time on site, the calendar sync and conflict rules, time-to-leave alerts and arrival taps. | current |
| [Closed days](reference/closed-days.md) | The list of days the business is closed: ranges and yearly repeats, what a closed day does, alerts for booked jobs, the website note and the listings to update by hand | current |
| [Text messages and consent](reference/text-messages.md) | Which automated texts the system sends, the one consent they need, the exact consent wording, automatic STOP and HELP replies, the carrier registration plan and its answers. | current |
| [Vehicle catalog](reference/vehicle-catalog.md) | The years, makes and models the system knows, the facts it keeps per model year from the EPA, NHTSA vPIC, the Canadian specifications and the third-row list, and how imports never overwrite the owner. | current |
| [Vehicle classification](reference/vehicle-classification.md) | How a year, make and model becomes one of the eight size-based vehicle classes and a size variant, from box volume, owner-editable rules, overrides and a review queue, and the booking lookup. | current |
| [Website and SEO](reference/website-and-seo.md) | The Astro website on Cloudflare Pages - its pages and addresses, where its text, photos and prices come from, how it stays current, the speed and accessibility targets, and the search-ranking safeguards for the launch. | current |

## Operations: running the server

| Document | Summary | Status |
| --- | --- | --- |
| [Setting up addresses, sales tax and drive times](operations/addresses-and-sales-tax.md) | How to load Tennessee's tax rates and boundaries, set the home base, verify the existing customer addresses, add the Google server key and the weekly tax check's Healthchecks alert, and handle a rate change. | current |
| [Running and checking backups, and restoring](operations/backups-and-restore.md) | How to confirm the hourly and nightly backups ran, run one by hand, test a restore on either host, restore production, copy the Google Drive history and retire Drive. | current |
| [Building the production host](operations/building-the-production-host.md) | From a blank machine to a running stack restored from the newest backup, using only Bitwarden, the backups and this repository. | current |
| [Connecting Gmail for receipts](operations/connecting-gmail-for-receipts.md) | How to let the control app email receipts from the business's address: the Google Cloud client, the one-time sign-in, the two secrets, a test, replacing the token, and turning it off. | current |
| [Connecting the Google calendars](operations/connecting-the-google-calendars.md) | The one-time steps to connect the Jobs and Time Off calendars to the app through a Google service account, run the first sync, and check that it works. | current |
| [Deploying changes to the server](operations/deploying-changes.md) | The routine for getting a merged pull request onto the server, and what to restart, copy or add afterwards depending on what changed. | current |
| [Importing the Baserow and Setmore records](operations/importing-baserow.md) | How to copy the Baserow and Setmore exports and the corrections file to the server, dry-run the import, apply it, re-run it with fresh exports, and remove the files afterwards. | current |
| [Classifying the vehicle catalog](operations/classifying-vehicles.md) | How to run classify_vehicles to apply the rules and overrides, read its preview and review queue, change a rule or override, and switch to the size-based classes with apply_size_classes. | current |
| [Linking customers' vehicles to the catalog](operations/linking-vehicles.md) | How to run link_vehicles on the server to link each customer's vehicle to its catalog model, read its report, add spellings, and settle what it finds on the differences screen and the approval list. | current |
| [Importing the vehicle data](operations/importing-vehicle-data.md) | How to run import_vehicle_data on the server to load the vehicle catalog from the EPA, NHTSA vPIC and the Canadian specifications, read its report, rerun it, add a make, and how the monthly refresh runs it. | current |
| [Moving production to the production host](operations/moving-production.md) | The cutover order for moving the stack to the dedicated production host, with only one tunnel connector running at a time and the requests-only switch on, and what was done. | current |
| [Monitoring and alerts](operations/monitoring.md) | What the eight Healthchecks.io checks watch, the sales tax rate check, the nightly calendar check, the monthly vehicle data refresh and its timer, what to do when an alert email arrives, and how to test the alerts. | current |
| [Phase 0 foundations runbook](operations/phase-0-foundations-runbook.md) | The step-by-step procedure that built the server foundation in Phase 0, with every correction found along the way; a rebuild now follows the production host build guide. | current |
| [Phase 1 core data and control app runbook](operations/phase-1-core-data-runbook.md) | The runbook that built Phase 1 (data model, pricebook and pricing engine, Baserow import, control app) as executed from 2026-10-14 to 2026-10-18, kept as a historical record. | historical |
| [Phase 2 vehicle catalog runbook](operations/phase-2-vehicle-catalog-runbook.md) | The runbook that built Phase 2 (vehicle data, classification, catalog screens, linked vehicles, monthly refresh, size-based classes) as run from 2026-10-21 to 2026-10-29, kept as a historical record. | historical |
| [Phase 3 scheduling and website runbook](operations/phase-3-scheduling-and-website-runbook.md) | The runbook that built Phase 3 (addresses and tax, scheduling, calendar sync, the public API, website bookings, the Astro site on staging, acceptance) as run from 2026-11-04 to 2026-11-19, kept as a historical record. | historical |
| [Phase 4 texts, alerts and payments runbook](operations/phase-4-texts-alerts-and-payments-runbook.md) | The runbook that built Phase 4 (texts through Quo, scheduled texts, push notifications, the day of the job, payments, gift cards, acceptance) as run from 2026-11-25 to 2026-12-02, kept as a historical record. | historical |
| [Phase 5 launch runbook](operations/phase-5-launch-runbook.md) | How the business moved onto the new system on 2026-12-07: preparation, launch day, the Quo re-registration, the first week and the rollback plan. Historical; Phase 5 closed 2026-12-19. | historical |
| [Control app V2.0 runbook](operations/control-app-v2-runbook.md) | V2.0 rebuilt every screen around the day’s work, in ten pull requests, before Phase 6. Rules, existing prices and customer texts stayed as they were. Historical; Control app V2.0 closed 2026-12-24. | historical |
| [Managing secrets](operations/secrets-management.md) | Step-by-step procedures for adding, renaming and rotating secrets, re-encrypting a host's Bitwarden token or the backup host's credentials, and replacing the deploy key. | current |
| [Setting up the backup host](operations/setting-up-the-backup-host.md) | How to make the current server the backup host - its .env, its two encrypted credentials, the append-only backup server, the weekly prune and restore test, the UPS client and keeping its copy of the repository current. | current |
| [The tailnet policy](operations/tailscale-policy.md) | The tailnet policy: the owner's devices reach everything, and the production host, tag:dixie-prod, can start no connection; a snippet with a placeholder and its tests. | current |
| [Publishing the public portfolio copy](operations/publishing-the-portfolio.md) | How the owner publishes the public copy of this private repository, built from an include list with private details replaced in every commit, and what to do when the publish script stops. | current |
| [Troubleshooting](operations/troubleshooting.md) | Known problems with the server, stack, backups and tools, each with the exact symptom, the cause and the fix, collected from Phase 0 onward. | current |
| [Updating a host's kernel](operations/updating-the-kernel.md) | How a new Ubuntu kernel on the production host or the backup host is booted once with grub-reboot and checked before it becomes the GRUB default, and how to go back. | current |
| [When it's down](operations/when-its-down.md) | One page for an outage - where the credentials are, the five commands that matter, the requests-only switch, restoring onto the backup host if the production host dies, and who to call. | current |
| [Using the catalog screens](operations/using-the-catalog-screens.md) | A short guide to the control app's vehicle catalog screens, under More - lookup, test prices, overrides, rules and their preview, classes, the review queue, differences, approvals and history. | current |
| [Workstation setup](operations/workstation-setup.md) | How the owner's Fedora workstation is set up to work on the repository with Git, the GitHub CLI and Claude Code, without storing secrets in plaintext. | current |

## Guides: day-to-day use

| Document | Summary | Status |
| --- | --- | --- |
| [Guides for day-to-day use](guides/README.md) | The index of task-based guides for using the Dixie Detail system day to day, by role: the guides written so far and those planned for each phase. | current |
| [Finding a customer and their history](guides/finding-a-customer.md) | How to find a customer by name or phone, what the customer page shows, how to mark an address Previous or a vehicle Retired, and how to add or edit a customer, an address or a vehicle. | current |
| [Booking a job](guides/booking-a-job.md) | How to book a job or a repeating maintenance series in the control app with the price worked out as you go, change or cancel it, mark it completed, and record the final price with an on-site adjustment. | current |
| [Assigning staff and the services they may do](guides/assigning-staff.md) | How to set which services each staff member is authorized for, the default staff assigned to every new booking, and how to change a job's crew to one or two people, including someone in training. | current |
| [Editing and publishing the pricebook](guides/editing-the-pricebook.md) | How to read the prices in the control app, change them in a draft, publish the draft with an effective date, and decide what happens to each booked job the change touches. | current |
| [Handling website bookings](guides/handling-website-bookings.md) | How to work through Alerts - jobs to confirm, requests, customer texts, customer matches, payments and system problems - and try it with test records. | current |
| [Previewing and deploying the website](guides/previewing-and-deploying-the-website.md) | How to preview the website on the workstation against a fake API, run its checks, set up the Cloudflare Pages project, the offline piece and the deploy hook once, and how a change or a pricebook publish reaches the site. | current |
| [Installing the control app on a phone or computer](guides/installing-the-control-app.md) | How to get a control app account, connect to Tailscale, sign in, and install the control app to the Pixel's home screen or a Fedora workstation, with what to do when it will not open or sign in. | current |
| [The control app's UI guide](guides/control-app-ui.md) | The rules every control app screen follows: the tabs, the bell and More, few words, one main button, parts and folds, form controls, colors with words, dates and lengths of time, touch targets and wide screens. | current |

## Decisions

Every decision has its own record in [decisions/](decisions/README.md): 88 records as of 2026-11-04, from the choice of PostgreSQL and Django to the documentation rules themselves.

## Structured data

Hard facts (prices, rules with numbers, settings and secret names, accounts, message wording) are in [../data/](../data/README.md) as YAML, plus the price matrix as CSV.

## Sources migrated into this folder

On 2026-10-13 these were migrated into the repository and frozen at their original locations:

- The Claude doc "Dixie Detail Business System: Executive Plan" (2026-10-07 to 2026-10-13)
- The Claude doc "Phase 0: Foundations runbook" (2026-10-12 to 2026-10-13)
- The Claude doc "Dixie Detail: Privacy Policy, Text Terms and Quo Registration Answers" (2026-10-07); the consent wording and replies are in [reference/text-messages.md](reference/text-messages.md), and the published policy pages remain the authority for their own text
- The earlier repository docs (`docs/architecture.md`, `docs/pricing.md`, `docs/scheduling.md`, `docs/integrations.md`, `docs/compliance.md`, `docs/roadmap.md`, `docs/decisions.md`, `docs/setup/server.md`), and the Phase 0 setup notes written with the code (`docs/setup/stack.md`, `docs/setup/backups.md`)

Customer-specific import corrections from the executive plan were deliberately not migrated, because they are personal data.
