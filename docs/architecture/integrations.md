---
title: Outside services and integrations
summary: Every outside service the system uses or will use, what it does for the business, which phase connects it, and how it talks to the core app.
audience: [owner, developer]
visibility: internal
status: current
updated: 2026-12-30
tags: [integrations, services]
related: [docs/decisions/0168-current-and-previous-records-and-the-catalog-on-the-vehicle-screen.md, docs/decisions/0140-push-notifications-in-the-control-app.md, docs/decisions/0133-texting-through-quo.md, data/integrations.yaml, data/configuration.yaml, docs/overview/running-costs.md]
---

# Outside services and integrations

Every outside service connects to the core app, never straight to the database. The structured list, with status and phase, is in [data/integrations.yaml](../../data/integrations.yaml); this page explains how each one fits.

## In use since Phase 0

- **Cloudflare.** Runs DNS for `dixiedetail.com` on the free plan and hosts the Tunnel that carries public requests to the server. Since Phase 3 it also hosts the website and runs Turnstile; see below.
- **Tailscale.** The owner's private network. Every staff device and the server are nodes; pfSense also advertises the home network. The control app is published to the tailnet only.
- **Bitwarden Secrets Manager.** Holds every secret. See [secrets.md](secrets.md).
- **GitHub.** Hosts the private repository. The server pulls with a read-only deploy key.
- **Google Workspace (Drive).** Held the encrypted off-site backups, through rclone, until 2026-11. Retired by decision 0127: its history was copied to the backup server, and Backblaze B2 holds the off-site copy.
- **Healthchecks.io.** Emails the owner when the backup, the public path, the monthly vehicle data refresh or the nightly calendar check stops checking in or fails, or the weekly sales tax rate check completes no comparison for about two weeks ([../operations/monitoring.md](../operations/monitoring.md)).

## In use since the review of 2026-11

- **Backblaze B2.** Holds the nightly off-site copy of the backups: a private bucket reached through restic's S3-compatible backend, with a key that can reach only that bucket. Nothing but restic's encrypted repository is stored there, and a weekly check lists the bucket to prove it. Prior versions are kept 30 days ([decision 0127](../decisions/0127-hourly-backups-to-the-backup-host-and-nightly-to-backblaze.md)).

## In use since Phase 2

- **EPA FuelEconomy.gov and NHTSA vPIC.** Free government vehicle data: year, make and model menus, EPA size classes, the heavy trucks the EPA leaves out, motorcycle models, and, from vPIC's Canadian vehicle specifications, curb weight and dimensions per trim for the classification rules. The `import_vehicle_data` command loads them into the vehicle catalog, caching each download and pausing between vPIC calls, and `dixie-vehicle-refresh.timer` refreshes them on the first Sunday of each month at 4:15 AM Eastern; see [../reference/vehicle-catalog.md](../reference/vehicle-catalog.md) and [../reference/vehicle-classification.md](../reference/vehicle-classification.md). RockAuto is not used: it has no public API and scraping it may breach its terms.

## In use since Phase 3

- **Google Workspace calendars.** Two calendars, Jobs and Time Off, shared with a Google service account: edit on Jobs, read on Time Off. The service account's JSON key is the Bitwarden secret `GOOGLE_SERVICE_ACCOUNT_JSON`, read into memory; there is no key file on disk. Workspace needs one admin setting changed to allow sharing with the service account. The sync has worked since Phase 3, Step 3: a queue in PostgreSQL, the calendar worker container, and a nightly check that pings Healthchecks ([decision 0098](../decisions/0098-calendar-sync-queue-and-worker.md)). The key is handed to the containers as a file on an in-memory mount. See [../reference/scheduling-and-calendars.md](../reference/scheduling-and-calendars.md); how it was connected is in [../operations/connecting-the-google-calendars.md](../operations/connecting-the-google-calendars.md).
- **Google Maps Platform.** Address suggestions on the booking form (Places Autocomplete, in the customer's browser with the public browser key) and wherever the control app takes a customer's address (with the control app's own browser key, `GOOGLE_MAPS_CONTROL_KEY`; [decision 0168](../decisions/0168-current-and-previous-records-and-the-catalog-on-the-vehicle-screen.md)), the server's own lookup of the address picked (Place Details, asking only for Essentials fields), a search for a typed address the Census geocoder cannot find (Text Search, place IDs only, used only if it agrees with the typed address; [decision 0092](../decisions/0092-google-fallback-and-locations-set-by-hand.md)) and traffic-aware drive times (Routes), cached by address pair and hour. Every server call is counted and capped per day below the limits set in Google Cloud, and a drive time falls back to a marked estimate when Google can't be asked ([decision 0091](../decisions/0091-google-calls-counted-capped-and-cached.md)). The homepage's service area map uses the Maps Embed API in view mode with the same browser key; it has no charge and loads only as the visitor scrolls near it. The billing account sits on the same Google Cloud project as the calendar service account. It is a paid account, with the daily limits set in Google Cloud.
- **Census Bureau geocoder and Tennessee Department of Revenue.** The geocoder gives the coordinates and county of an address the owner types. The Department of Revenue's map service gives the rate boundaries and local rates, loaded by `import_tax_rates` and checked every week, from the service and layer the `TAX_RATES_*` settings name (decision 0173); the server matches each address to its jurisdiction itself. See [../reference/sales-tax.md](../reference/sales-tax.md) and [decision 0090](../decisions/0090-tax-rates-from-the-state-boundaries.md).
- **Cloudflare Pages, Workers and Workers KV.** The Astro website in `site/` is built and hosted on Cloudflare Pages, live on `dixiedetail.com` since the launch on 2026-12-07, with `www` redirecting to it. The staging address, `dixie-detail.pages.dev`, is kept, with `noindex`. The deploy hook, the Bitwarden secret `CLOUDFLARE_PAGES_DEPLOY_HOOK`, rebuilds it when a pricebook version is published or takes effect, when reviews change, when the website scheduling window is saved (decision 0172) and when a closed day with a customer note is saved or removed (decision 0192). While the server or Google can't be reached, a Pages Function takes the request a time form into a Workers KV namespace, and the offline-replay Worker sends each request to the public API every 5 minutes until it answers ([decision 0105](../decisions/0105-the-website-on-cloudflare-pages.md), [../guides/previewing-and-deploying-the-website.md](../guides/previewing-and-deploying-the-website.md)).
- **Cloudflare Turnstile.** Free; checks that bookings, quote requests and photo upload sessions come from a person. The site key is public, in the site's build settings; the server checks each token with the secret key `TURNSTILE_SECRET_KEY` ([../reference/public-api.md](../reference/public-api.md)).

## In use since Phase 5

- **Google Search Console.** The `dixiedetail.com` property, with the new site's sitemap submitted.
- **Google Business Profile.** The business's listing in Google Search and Maps. Its website and booking links go to the new site.

## Connected in later phases

- **Quo, formerly OpenPhone (working since Phase 4).** One business number for calls, the owner's own texts and the automated texts, with an Android app. Built in Phase 4, Step 1 ([decision 0133](../decisions/0133-texting-through-quo.md)): the calendar worker sends each queued text through Quo's API, version 2026-03-30, with the key `QUO_API_KEY`, and Quo's webhook brings replies and delivery updates to the public API at `/api/public/v1/webhooks/quo`, signed with `QUO_WEBHOOK_SECRET`. Texts have been live since 2026-12-09, when the new carrier registration was approved (`TEXTS_MODE` is `live`). The carrier answers HELP, STOP and START in its own wording ([decision 0162](../decisions/0162-the-carriers-keywords.md)). The account is on the Starter plan, which includes the API and webhooks, and the business number (423) 380-9120 is ported to it ([decision 0151](../decisions/0151-business-number-ported-before-the-re-registration.md)). The Android app also takes the control app's call and text buttons ([decision 0149](../decisions/0149-call-and-text-buttons-open-quo.md)). See [../reference/text-messages.md](../reference/text-messages.md). `QUO_CONTACTS_SYNC` is on, so the calendar worker also pushes every customer and second contact one way to Quo's contacts, with the same key, so a call or text shows who it is; nothing is read back, and any match with a contact already in Quo waits for the owner on **Alerts** ([decision 0174](../decisions/0174-customer-contacts-in-quo.md), [../reference/customer-contacts-in-quo.md](../reference/customer-contacts-in-quo.md)). Quo's Google Contacts integration copies only from Google to Quo, so it isn't used for this.
- **Browser push services (working since Phase 4).** Built in Phase 4, Step 3 ([decision 0140](../decisions/0140-push-notifications-in-the-control-app.md)): the control app's push notifications go to each staff device through its browser's own push service, such as Chrome's Firebase Cloud Messaging, by Web Push with VAPID. There is no account with them: the calendar worker signs each push with the business's key pair (`VAPID_PRIVATE_KEY`, `VAPID_PUBLIC_KEY`) and encrypts it for the device, so the push service never reads it. The worker posts only to the known services. Working on the Pixel since Phase 4's acceptance, with each person's settings on More, Notifications ([decision 0148](../decisions/0148-notification-settings-and-one-way-to-notify.md)).
- **Stripe (working since Phase 4, Step 5).** Card, Apple Pay, Google Pay and Cash App Pay through each job's short pay link, which opens a fresh Checkout session for the balance, and Tap to Pay on the Pixel through the Stripe Dashboard app. The public service alone holds a restricted key and the webhook secret. Pay link payments, fees and refunds report back by webhook; Tap to Pay payments are offered to the job waiting for them and confirmed with one tap ([decision 0144](../decisions/0144-recording-payments-and-stripe-pay-links.md), [decision 0145](../decisions/0145-matching-tap-to-pay-payments.md)). `PAYMENTS_LIVE` has been on since the launch on 2026-12-07. Checkout, the webhook and the restricted key are working in live mode, on API version 2025-08-27.basil ([decision 0147](../decisions/0147-stripe-api-version-2025-08-27-basil.md)). Stripe's Dashboard app, where Tap to Pay is taken, is used outside the system; each of its payments is matched to its job by hand in the control app. See [../reference/payments.md](../reference/payments.md).
- **Gmail API (Phase 6, built; not connected yet).** Emails a receipt when someone taps **Send** on a job. The control app's service alone holds the client's secret and the token, whose one permission is to send ([decision 0203](../decisions/0203-receipts-emailed-through-gmail.md)). Until the owner connects it ([../operations/connecting-gmail-for-receipts.md](../operations/connecting-gmail-for-receipts.md)), **Email** opens Gmail filled in.
- **GnuCash (Phase 6).** The owner's books, fed by a CSV export the owner imports. See [../reference/bookkeeping-gnucash.md](../reference/bookkeeping-gnucash.md).
- **BTCPay Server (Phase 7).** Self-hosted Bitcoin invoices on the home server; the Lightning decision is made then.

## Retired at the launch

WordPress (the old website), Setmore (online booking) and Baserow (the owner's records) are retired as of 2026-12-07. WordPress hosting is kept until at least 2027-01-06 as the rollback, Setmore until its last booked job, and Baserow is made read-only or stopped from 2027-01-06 ([owner actions](../overview/roadmap.md#owner-actions-still-open)).

## Services considered and not used

| Service | Why not |
| --- | --- |
| Directus or another off-the-shelf admin | Starts faster, but pricing rules, availability and promotions need custom code either way |
| Twilio | Cheaper pure API, but no phone app, so calls would need a second service |
| UptimeRobot | Free plan is non-commercial since October 2024 |
| RockAuto | No public API; scraping may breach its terms |
