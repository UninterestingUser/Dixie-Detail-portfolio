---
title: Public API
summary: Every endpoint under /api/public/v1/, the pay link and the receipt page, with what each takes and answers, the booking and quote request rules, the webhooks, and the abuse, privacy and test-record controls.
audience: [owner, developer]
visibility: internal
status: current
updated: 2026-12-30
tags: [api, booking, website, quotes, photos, reviews, phase-3]
related: [docs/reference/closed-days.md, docs/decisions/0189-promotions-apply-by-the-day-a-price-is-set.md, docs/decisions/0187-test-records-cleanup-keeps-what-is-in-use.md, docs/decisions/0172-website-and-control-app-scheduling-windows.md, docs/decisions/0144-recording-payments-and-stripe-pay-links.md, app/billing/webhooks.py, app/publicapi/pay.py, docs/decisions/0133-texting-through-quo.md, app/messaging/webhooks.py, docs/decisions/0114-offline-requests-kept-whatever-they-hold.md, docs/decisions/0115-address-lookup-sessions-and-a-public-share.md, docs/decisions/0112-confirming-bookings-from-new-customers.md, docs/decisions/0113-one-answer-for-a-booking-that-becomes-a-request.md, docs/decisions/0109-reviews-kept-in-the-control-app.md, docs/decisions/0110-one-website-list-of-payment-methods.md, docs/decisions/0105-the-website-on-cloudflare-pages.md, docs/decisions/0106-add-ons-go-with-listed-services.md, docs/decisions/0108-one-text-consent.md, docs/decisions/0103-service-levels-for-interior-work-and-level-3-by-quote.md, docs/decisions/0101-website-bookings-in-the-control-app.md, docs/guides/handling-website-bookings.md, docs/decisions/0100-public-api-quotes-and-bookings.md, docs/decisions/0099-quote-requests-with-photos.md, docs/reference/booking-flow.md, docs/architecture/network-and-access.md, docs/reference/configuration.md, docs/reference/pricing.md, docs/reference/returning-customers.md, docs/reference/text-messages.md, docs/decisions/0038-two-doors-access-model.md, docs/decisions/0059-quoted-price-is-price-of-record.md, docs/decisions/0067-color-tells-identical-vehicles-apart.md, data/consent-wording.yaml]
---

# Public API

The public API is the only part of the app the internet can reach, at `https://api.dixiedetail.com/api/public/v1/`, through the Cloudflare Tunnel ([network-and-access.md](../architecture/network-and-access.md), [decision 0038](../decisions/0038-two-doors-access-model.md)). The website's booking form and its build call it. It was built in Phase 3, Step 4 (decisions [0099](../decisions/0099-quote-requests-with-photos.md) and [0100](../decisions/0100-public-api-quotes-and-bookings.md)); the code is in `app/publicapi/`.

It does what the booking form and the site's build need and nothing more: list services and prices, list the reviews the site shows, look vehicles up, check an address, price a job, show open times, take a booking, take a quote request with photos, and take an offline "request a time" form. Every answer is JSON. Prices are worked out only on the server: the website shows the server's numbers and does no arithmetic ([decision 0059](../decisions/0059-quoted-price-is-price-of-record.md)).

## Endpoints at a glance

| Method and path | What it does | Rate limit kind |
| --- | --- | --- |
| `GET services` | The published pricebook: services, classes, size variants, condition levels, "from" prices. Cacheable | read |
| `GET booking-options` | Payment methods, the consent wording, how long a quote lasts, photo limits, the website scheduling window, the closed days with a customer note. Cacheable | read |
| `GET reviews` | The customer reviews shown on the website, for its build. Cacheable | read |
| `GET price-table` | The server's total and time on site for every job bookable online, for the website's build. Cacheable | read |
| `GET vehicles/years` | Model years in the catalog, newest first | read |
| `GET vehicles/makes?year=` | Makes with a model in that year | read |
| `GET vehicles/models?year=&make=` | Models of that make and year, motorcycles labeled | read |
| `GET vehicles/lookup?year=&make=&model=&type=&size=` | The `classify()` lookup: class, size, the question still to ask, or the photo cards | read |
| `GET vehicles/photo-cards` | The eight photo cards | read |
| `POST addresses/sessions` | Opens an address lookup session, after a Turnstile check | lookup_session |
| `POST addresses` | A Google place ID becomes a verified address in the service area, with its tax rate, within a lookup session | address |
| `POST quotes` | Prices a job and returns a numbered quote | quote |
| `GET open-times?quote=&from=&days=` | Open start times for a quote's time on site and address | read |
| `POST bookings` | Books a quote at a start time | booking |
| `POST quote-requests/uploads` | Opens an upload session for photos, after a Turnstile check | upload_session |
| `POST quote-requests/uploads/{session}/photos` | Uploads one photo | photo |
| `DELETE quote-requests/uploads/{session}/photos/{photo}` | Removes a photo picked by mistake | photo |
| `POST quote-requests` | Sends a quote request for a job the site can't price | quote_request |
| `POST time-requests` | An offline "request a time" form, replayed by Cloudflare and signed | offline |
| `POST quote-requests/offline` | An offline quote request, without photos, replayed by Cloudflare and signed | offline |
| `POST webhooks/quo` | Quo's webhook: replies to texts and delivery updates, signed by Quo ([below](#quos-webhook-post-webhooksquo)) | webhook |
| `POST webhooks/stripe` | Stripe's webhook: pay link payments, Tap to Pay payments and refunds, signed by Stripe ([below](#stripes-webhook-post-webhooksstripe)) | webhook |

Two more addresses are on the public door, outside `/api/public/`: the short pay link `GET /pay/{code}` ([below](#the-pay-link-get-paycode)) and the receipt page `GET /receipt/{code}` ([below](#the-receipt-page-get-receiptcode)), rate-limited together as kind `pay`.

Cacheable answers carry `Cache-Control: public, max-age=300`; everything else carries `no-store`.

## Errors are generic

Every refusal is JSON with an `error` code and a plain `message` the website can show, plus `field` when one input is wrong. No answer ever carries a traceback, a scheduling rule's reason, or anything from a customer's record. A crash answers `500 server_error` with a "please try again or call" message and is logged on the server.

| Status | `error` | When |
| --- | --- | --- |
| 400 | `bad_request` | An input is missing, unknown, the wrong type, too long or holds control characters. `field` names it |
| 403 | `forbidden` | The browser's origin is not one of the website's addresses |
| 403 | `turnstile_failed` | The Turnstile token was refused, or no secret key is set |
| 404 | `not_found` | An unknown quote, session or photo |
| 405 | `method_not_allowed` | The wrong method for the path |
| 409 | `quote_expired`, `quote_changed` | The quote can't be booked as it is; the answer carries a fresh `quote` to confirm |
| 409 | `time_taken`, `quote_used` | The time is no longer open, or the quote was already booked |
| 413 | `too_large`, `photo_too_large` | A JSON body over 16 KB, or a photo over the size limit |
| 422 | `outside_area`, `not_an_address` | The address is outside the service area, or not a street address |
| 422 | `size_question`, `photo_card_needed`, `ask_for_quote`, `book_online`, `not_offered` | What the vehicle needs next (see below) |
| 422 | `not_an_image`, `too_many_photos` | A photo was refused |
| 429 | `rate_limited` | Too many requests from one visitor address |
| 503 | `unavailable` | Google or Cloudflare could not be asked just now, or no pricebook is published |
| 503 | `requests_only` | Online booking is paused by the requests-only switch; every endpoint but the two offline ones answers this (see below) |

## The pricebook: GET services

The published pricebook in effect today, for the website build and the service cards:

- `pricebook_version`, `effective_date`;
- `sale_prices_until`: when the sale prices may change, the next midnight Eastern. The answer is never cached past it ([decision 0189](../decisions/0189-promotions-apply-by-the-day-a-price-is-set.md));
- `classes`: each offered vehicle class with its `id`, `name`, `booked_by_quote`, photo card caption and examples, active `sizes` (value and label) and `from_price`, the lowest main-service price for the class (none for a class booked by quote);
- `condition_levels`: level, `adds_percent`, `booked_by_quote`, label and description. Level 3 is booked by quote, with `adds_percent` null: it has no price ([decision 0103](../decisions/0103-service-levels-for-interior-work-and-level-3-by-quote.md));
- `services`: each service and add-on customers can book, with `kind` (`service` or `add_on`), description, `condition_applies` (true only for Full Detail and Interior Only, from the published version), `add_ons` (the ids of the add-ons that go with the service, from the published version; empty for an add-on, [decision 0106](../decisions/0106-add-ons-go-with-listed-services.md)), `from_price` and every `prices` cell (class, size, `price`, and `sale_price`: the price with the promotions running now, with `sale_name`, that promotion's name; both null when none covers it). `price` and every "from" price stay regular. Headlight Restoration is an add-on, with `kind` `add_on`. Maintenance plans and custom lines are never listed.

These prices are for display: a booking always uses a quote the server issued.

## Vehicles: years, makes, models and the lookup

- **The lists** come from the catalog's classified model years. Makes are matched by their spellings in [data/vehicle-names.yaml](../../data/vehicle-names.yaml). Each model carries `type` (`vehicle` or `motorcycle`) and `motorcycle: true` for the "Motorcycle" label, so a Honda Gold Wing and a Honda Accord are easy to tell apart ([decision 0072](../decisions/0072-motorcycles-class.md)).
- **The lookup** runs `classify()` ([vehicle-classification.md](vehicle-classification.md#the-lookup)) and answers `class`, `size`, `question` (with `key`, `text` and `choices`, each choice's `answer` being the size value to send back as `size`), `booked_by_quote`, a short `message` such as "Medium identified.", and `photo_cards` when the vehicle is not in the catalog.
- **The photo cards** are one per offered class, each with its caption, examples, photo path and `booked_by_quote`. A class picked from a card is sent as `{"photo_card": <class id>}`. When the class has several sizes and no question settles them, such as Small's one row or two, the size question is built from the sizes' own labels.
- **A class booked by quote**, today only Full-size Vans, can't be booked online. The lookup says `booked_by_quote: true` with "Ask for a quote", and the site sends the customer to a quote request.

## Addresses: POST addresses

The body is `{"place_id": ..., "session_token": ..., "lookup_session": ...}`: the place ID and session token from Google Places Autocomplete, and an address lookup session (below). The server looks the place up with its own key, ending the autocomplete session ([booking-flow.md](booking-flow.md#address-entry-is-validated-as-the-customer-types)), then:

- refuses anything but a street address in the United States (`not_an_address`);
- refuses an address outside the service area with a polite message (`outside_area`), unless it matches an address the owner approved ([decision 0037](../decisions/0037-approved-out-of-area-addresses.md)): the same Google place, or the same house number, street and ZIP code;
- answers a `place` token, the address parts, `in_area`, `approved_out_of_area` and the `tax` line (rate and jurisdiction, from [sales-tax.md](sales-tax.md)), with the reminder that water and power are needed.

Coordinates from the browser are never used. Only places in the area are kept, and a place no quote uses is deleted after a day.

**Lookup sessions** ([decision 0115](../decisions/0115-address-lookup-sessions-and-a-public-share.md)). Each lookup is a paid Place Details call, so `POST addresses` needs a session. `POST addresses/sessions` with `{"turnstile": ...}` answers `session`, `expires_at` and `lookups`. The site opens one when the customer reaches the location step. A session allows `ADDRESS_LOOKUP_SESSION_LOOKUPS` lookups (10) within `ADDRESS_LOOKUP_SESSION_MINUTES` (30). A lookup with no session, an expired one or one used up is refused `403` `lookup_session`; the site opens a new session and tries once more, out of sight. The rate limit still applies on top. Expired sessions are deleted a day later.

**The public share** of Place Details. The day's Place Details cap (300) is split: website lookups stop at the public share (250, both on the control app's **More → Locations**), and the rest is kept for the control app and for offline requests looked up as they arrive. Past the share, a lookup is answered `429` `lookups_used_up`, "We can't look up addresses online any more today. Type your address and send your booking as a request, and we'll confirm by text or call." The site then takes the address as typed and sends the request a time form, as when Google's suggestions fail, and the control app's Schedule screen says the day's public lookups ran out. The day is Google's, midnight to midnight Pacific time.

## Quotes: POST quotes

The body is `vehicle` (year, make, model and type, or a photo card), `size` (the answer to the size question), `condition`, `service`, `add_ons` and, once known, `place`. The answer is a numbered quote record:

- `number`: ten letters and digits, unguessable;
- `expires_at`: `QUOTE_LIFETIME_MINUTES` after it was issued (2 hours to start);
- the vehicle's description, class and size, the service and add-ons, the condition level;
- `lines` (kind, description, amount; a promotion is a line of kind `promotion` with its name and a negative amount), `total_before_tax`, `sales_tax` (rate, amount and jurisdiction, or none before the address), `total`;
- `service_minutes`, `time_on_site_minutes` and `full_day`.

The answer names no place: a caller keeps track of the `place` it sent. The website remembers which place each quote was asked for, and its location step unlocks once the latest quote was asked with the picked address.

**The condition** is 1 to 3, and is taken only with a service that has `condition_applies`: Full Detail and Interior Only ([decision 0103](../decisions/0103-service-levels-for-interior-work-and-level-3-by-quote.md)). It is required with them, and refused with anything else as a `bad_request` on the `condition` field. **The add-ons** must each go with the service ([decision 0106](../decisions/0106-add-ons-go-with-listed-services.md)): any other is refused as a `bad_request` on the `add_ons` field, with a message such as "Seat Extraction can't be added to Exterior Only." An add-on sent as the `service` is refused on the `service` field. A level booked by quote, Level 3, has no price or time: the answer is `ask_for_quote` (422), with no quote issued, and a `quote_request` object holding the `service`, `condition` and `add_ons` to send on to a quote request.

A quote never changes, and it keeps its promotions until it expires, whatever is edited or ended since ([decision 0189](../decisions/0189-promotions-apply-by-the-day-a-price-is-set.md)). A changed input, such as another condition level or the address, makes a new quote. The quote is the pricing engine's quote record ([pricing.md](pricing.md#the-quoted-price-is-the-price-of-record)), so it holds the pricebook version and tax rates too. A vehicle that needs something else first is refused with what it needs: `size_question` (with the question), `photo_card_needed` (with the cards), `ask_for_quote`, or `not_offered` for a service or add-on the pricebook does not price for the class, such as anything but Motorcycle Detail for a motorcycle.

## Open times: GET open-times

The quote's number, an optional first date and a number of days (14 by default, 31 at most). The answer lists every day from the first date to the last, each with its open start times (none on a closed day: a closed weekday, a holiday or other date exception, Time Off, a full day, or a day the job can't fit), each as an Eastern ISO time and a label such as "8:00 AM", from the availability check with the quote's time on site and the place's location ([scheduling-and-calendars.md](scheduling-and-calendars.md)). Days run from the lead time to the end of the **website scheduling window** ([decision 0172](../decisions/0172-website-and-control-app-scheduling-windows.md)), never the control app's, even when it is longer: a later first date gives no days. A booking is checked against the same window again when it is submitted, and a time past it is refused like any other closed time. The booking form lets a visitor pick only a day with at least one time ([booking-flow.md](booking-flow.md)).

- Only open times are shown, never why a time is closed: the reasons name other customers' jobs and the owner's Time Off.
- Drives not already in the drive-time cache are estimated, never asked of Google, so visitors browsing times can't use up the day's Google Routes calls. The booking checks the time again with real drive times.

## Reviews: GET reviews

The reviews a manager has shown on the control app's Reviews screen, in the screen's order, for the website's build ([decision 0109](../decisions/0109-reviews-kept-in-the-control-app.md)). Each is the `name` as shown (first name and last initial), the `text`, its `date`, `stars` (1 to 5, or null) and `link` to the Google review (or null). There is no combined rating. With none shown the list is empty, and the site keeps only its link to the Google reviews. Saving any change on the Reviews screen asks for a site rebuild through the deploy hook, as a pricebook publish does ([website-and-seo.md](website-and-seo.md)).

## The website scheduling window

`booking-options` also gives the website scheduling window, `"scheduling_window": {"amount": 90, "unit": "days"}`, with the unit `days` or `months` ([decision 0172](../decisions/0172-website-and-control-app-scheduling-windows.md)). The site build bakes it into the request a time form's date picker ([booking-flow.md](booking-flow.md#when-the-server-cant-be-reached)), and saving a new one on the More, Schedule screen asks Cloudflare to rebuild the site, as a pricebook publish does. The control app's window is never sent.

## Closed days with a customer note

`booking-options` also gives `closed_days`, for the notes the site build puts on the homepage and the booking page ([closed-days.md](closed-days.md#the-closed-day-note-on-the-website)): `[{"first": "2027-12-24", "last": "2027-12-26", "note": "Christmas"}]`, where `note` is only the reason and the site writes the sentence ([decision 0197](../decisions/0197-two-line-sale-prices-a-closed-day-sentence-and-schedule-under-more.md)), by first day, those under way or to come, a yearly one once for each of the next two years. The private reason is never sent, and neither is a closure without a note: `open-times` just has no times that day.

## Payment methods

`booking-options` lists the methods a customer can pick as their preferred one, one entry per method in the order of `payment_methods_accepted` in `data/business.yaml`: Cash, Card, Venmo, PayPal, Cash App and Bitcoin, with the values `cash`, `card`, `venmo`, `paypal`, `cash_app` and `bitcoin` ([decision 0110](../decisions/0110-one-website-list-of-payment-methods.md)). Cash App is one choice: a booking with `cash_app` is saved as Cash App Pay, and the two routes it can take, Cash App Pay in the Stripe link and straight to the $cashtag, are for recording a payment in the control app only. `cash_app_pay` and `cash_app_direct`, sent by an older copy of the page, are still taken and saved as themselves. Check, trade and a gift card are refused as a `bad_request` on `payment_method` ([decision 0053](../decisions/0053-check-and-trade-owner-only.md)). The booking summary names the method as the customer saw it, such as "Cash App".

## Booking: POST bookings

The body is `quote`, `start`, `first_name`, optional `last_name`, `mobile`, `payment_method` (one of the website's methods, below), optional `color`, `consents` and `turnstile`. In one database transaction the server:

1. checks the Turnstile token;
2. refuses a quote already booked (`quote_used`);
3. returns a fresh quote to confirm when the quote has expired (`quote_expired`), or when the day of service would price it differently, under another pricebook version or tax rate (`quote_changed`); never a silent new price. A job the day's version books by quote, such as Level 3, gets no fresh quote: it is refused with `ask_for_quote`, so a Level 3 job is never booked online ([decision 0103](../decisions/0103-service-levels-for-interior-work-and-level-3-by-quote.md));
4. takes a lock on the day, then runs the availability check with the quote's time on site, so two people can't book the same time: the second waits for the first and then sees its job (`time_taken`). The time is checked first, for every booking, so a taken time gets the same answer whatever the number already holds;
5. matches the mobile number quietly ([returning-customers.md](returning-customers.md)): a returning customer's booking goes on their record, with any difference in name, address or vehicle flagged for the owner, and a new number makes a new customer;
6. takes the booking as a booking request (below) when the matched customer already has a job that day, or, for a number with no completed job, when one more unconfirmed booking would pass a cap ([decision 0112](../decisions/0112-confirming-bookings-from-new-customers.md)): at most one open unconfirmed booking for the number, and at most five from new customers at once (the scheduling settings "Unconfirmed bookings per new customer's number" and "… from new customers at once"). The caps are counted under a lock of their own, so two bookings on different days can't both take the last place. Test records count only against test records;
7. creates the address from the place and the vehicle with its color where the record doesn't already have them, the consent record, and the appointment with the quote's lines as its line snapshot (decisions [0033](../decisions/0033-pricebook-versions-and-line-snapshots.md) and 0059). A number that matches a customer with at least one completed job is booked confirmed. Any other booking holds its time but is unconfirmed: waiting for a text reply when the consent box was ticked, with the confirmation request text queued for Phase 4's sender ([text-messages.md](text-messages.md#the-confirmation-request)), or "call to confirm" when it wasn't;
8. assigns the default staff, or, without one, the only qualified staff member of a one-person job (decisions [0061](../decisions/0061-staff-authorized-per-service.md) and [0107](../decisions/0107-default-staff-and-needs-you-for-decisions.md)).

The answer, `201`, carries the booking `reference` (eight letters and digits), `confirmation` (`"confirmed"`, `"text"` or `"call"`, so the site says the right thing: see [booking-flow.md](booking-flow.md#confirming-a-new-customers-booking)), a `summary` (service, add-ons, vehicle, color, arrival, time on site, address, totals, payment method and the "confirmed when we see the vehicle" notes) and a `calendar_file` (an iCalendar event, with its file name and content type). The event's description gives the total with a dollar sign and no space, such as "Total $131.70 (confirmed when we see the vehicle)".

**A booking that becomes a request.** A booking for a number that already has a job that day, or one past either cap, is not booked. The server keeps it as a booking request with the quote the customer saw, the time they picked and the reason, for the owner to approve or decline ([decision 0113](../decisions/0113-one-answer-for-a-booking-that-becomes-a-request.md)). Its address and vehicle wait off the customer's record until it is booked, and it holds no time. Every such booking gets the same answer, whatever the reason: `202` with `request` (its reference), `status: "requested"`, the `message` "Thanks! We've got your request for this time. We'll confirm it by text or call. Your request number is …" and the same `summary` as a booking, built only from this booking, with no calendar file. The form shows the message. No answer from any endpoint mentions a booking a number already has. The one thing a booking's answer does reveal is `confirmation: "confirmed"`, which tells the person booking that the number belongs to a past customer; it is shown only after a real booking is made, with a Turnstile check.

Until decision 0113 only a second vehicle the same day became a request, and its message named the booking the number already had.

The summary is built only from the quote, the place and this booking, never from a customer's record, so quiet matching changes nothing the customer sees. The color never changes the price ([decision 0067](../decisions/0067-color-tells-identical-vehicles-apart.md)).

## Consent is recorded with its exact wording

`GET booking-options` serves the current wording of the one consent checkbox from [data/consent-wording.yaml](../../data/consent-wording.yaml), with its version: `{"version", "heading", "appointment", "links"}`, where `heading` is the bold first line (empty for a version without one) ([decision 0108](../decisions/0108-one-text-consent.md)). The booking, quote request or offline request sends back `{"version": ..., "appointment": true or false}`. The server records one appointment-text consent row, yes or no, which also covers the review request after the service, with the words of that version from the data file (its heading, a line break and the appointment words), never words from the browser, the time and the source "Website checkbox" ([text-messages.md](text-messages.md)). An unknown version is refused, so a page left open across a wording change reloads. An answer with version 2026-10-13 may still carry the old `follow_up` answer, such as an offline request held before the change: it must be true or false, and it is not recorded, because follow-up consent is no longer collected.

## Quote requests

A quote request is the path for any job the site can't price: any vehicle in a class booked by quote, today Full-size Vans ([decision 0099](../decisions/0099-quote-requests-with-photos.md)), and Full Detail or Interior Only at a condition level booked by quote, today Level 3 ([decision 0103](../decisions/0103-service-levels-for-interior-work-and-level-3-by-quote.md)). A class or level the owner later sets to "Ask for a quote", such as RVs or boats, uses it with no new code. Any other job is refused with `book_online`, and a service or add-on the pricebook doesn't offer for the vehicle with `not_offered`. An add-on that doesn't go with the service, or any add-on with `"not_sure"`, is refused on the `add_ons` field, as for a quote.

1. **An upload session.** `POST quote-requests/uploads` with a Turnstile token answers a session token, good for 6 hours.
2. **Photos, one at a time.** Each photo uploads on its own as the customer picks it, as multipart form data in the field `photo`, so one slow photo never loses the form. Photos are optional: up to `QUOTE_REQUEST_MAX_PHOTOS` (6) per request, each up to `QUOTE_REQUEST_PHOTO_MAX_MB` (15 MB) as sent. JPEG, PNG, WebP and HEIC (the iPhone format) are accepted, and a JPEG holding a second picture, as some Android phones and cameras save, keeps its first. Only those four decoders ever read an upload: a file in any other format is refused as `not_an_image` before any of it is parsed ([decision 0120](../decisions/0120-photo-uploads-reach-only-four-decoders.md)). A picked photo can be removed with `DELETE`.
3. **The request.** `POST quote-requests` with the vehicle (year, make and model, or the photo card with any year, make and model the customer knows), an optional `size` (the answer to the size question), `service` (a service id, or `"not_sure"`), an optional `condition` (only with Full Detail or Interior Only, as for a quote) and `add_ons`, a required `description` of what's needed (up to 2,000 characters), the `place`, the name, mobile number, the consent answer, an optional `preferred_days` note, the `session` and the `photos` it keeps, and a Turnstile token. Photos picked but left out are deleted at once.

The answer is the request's `reference` and a message that Dixie Detail will reply with a price. A quote request is not an appointment and holds no time. It keeps the service, condition level and add-ons asked for. It is matched quietly like a booking, and an address or vehicle it brings waits off the customer's record until it is booked. The owner sees it in the control app's **Alerts** and on **More → Requests**, prices it by hand into a quote, then books it from that quote into an open time or declines it ([control-app.md](control-app.md#website-bookings-and-requests)).

## Every photo is checked and cleaned

- The public service never opens a photo itself. It hands each one to the photo worker, a container with no network, no secrets and no database, which decodes it in a fresh process with `PHOTO_DECODE_SECONDS` (20) to finish ([decision 0123](../decisions/0123-a-separate-public-service-and-a-photo-sandbox.md)). The upload waits for the result, up to `PHOTO_DECODE_WAIT_SECONDS` (90), and answers as below; a photo that fails or takes too long is refused as `not_an_image`.
- The worker opens every photo as an image and refuses anything else, and anything over 64 million pixels, before decoding it.
- It saves a new JPEG, at most 2,560 pixels on the long side, drawn into a fresh image, so no metadata of any kind survives: no location, no camera, no date, no color profile. The original is never written to disk: it passes through an in-memory folder shared only with the worker, which deletes it.
- Photos are stored under random names in the photo folder (`/srv/dixie-quote-photos` on the server, mounted at `QUOTE_PHOTO_DIR` in the app container), readable by the app only.
- No public endpoint ever returns a photo or its file name. They are seen only in the control app, over Tailscale.

## How long photos are kept

The nightly cleanup (`clean_public_api`, run by `dixie-api-cleanup.timer` at 2:20 AM) deletes photos never attached to a sent request after a day, and a request's photos `QUOTE_REQUEST_PHOTO_DAYS` (90) after it is declined, or its job is done or canceled. The description stays, with a note of how many photos were deleted and when. The photo folder is in every backup, hourly and nightly, and the restore test reports how many photos the newest backup holds ([backups-and-restore.md](../operations/backups-and-restore.md)).

## The price table: GET price-table

The website bakes this into the booking page when it is built, for the "request a time" form it shows while the server can't be reached ([booking-flow.md](booking-flow.md#when-the-server-cant-be-reached)). It lists every job bookable online, priced by the pricing engine: each offered class booked online and its sizes, each bookable service, each condition level with a price for a service that takes one (Level 1 and Level 2, never Level 3), and every set of the add-ons that go with the service, none included: up to all three with Full Detail. Each entry is `class_id`, `size`, `service`, `condition`, `add_ons`, `total_before_tax`, `time_on_site_minutes` and `full_day`, with the `pricebook_version` and `effective_date` at the top. The browser only looks a total up; it never works one out ([decision 0059](../decisions/0059-quoted-price-is-price-of-record.md)). Combinations the pricebook doesn't price are left out.

## Offline requests: POST time-requests

While the server can't be reached, or Google's address suggestions are down, the website's form becomes a "request a time" form priced from the price table, and Cloudflare's offline piece holds what the customer sends ([booking-flow.md](booking-flow.md#when-the-server-cant-be-reached), [decision 0105](../decisions/0105-the-website-on-cloudflare-pages.md)). It first tries the server at once; when the server doesn't answer, it replays each one here every 5 minutes until it does ([decision 0100](../decisions/0100-public-api-quotes-and-bookings.md)).

- **Signed, not Turnstile.** A Turnstile token would have expired by the replay, so Cloudflare checks it when the customer sends the form, and signs each replay: `X-Dixie-Timestamp` (seconds since 1970, within 5 minutes) and `X-Dixie-Signature`, the hex HMAC-SHA256 of the timestamp, a period and the raw body, with the Bitwarden secret `OFFLINE_REQUESTS_SIGNING_KEY`. Anything else is refused with `401`.
- **The body** is the website's `request_id` (a UUID), `submitted_at`, the vehicle, size, condition, service and add-ons, the address, an optional `preferred_start` and note, the name, mobile, payment method, color, consents, and `shown`: the total before tax and pricebook version the customer saw. The job is priced with the promotions that were active at `submitted_at`, or now if that is in the future.
- **The vehicle** is the year, make and model, or the photo card the customer picked with any year, make and model they typed.
- **The address** is the `place_id` (with its `session_token`) from Google's suggestions, or, when the suggestions were down too, the `address` as typed. Exactly one is sent. A typed address is kept unchecked, the job is priced without sales tax, and the request notes "Address typed while address suggestions were down, not checked" for the owner.
- **Priced on arrival.** The server looks the address up, from the reserve of Google calls rather than the website's public share, prices the job from the pricebook in effect, matches the mobile number quietly, and keeps a request, not an appointment. When its total before tax differs from what the customer saw, the request is flagged "Price differs", on **Alerts** too. The owner books it, priced for the day picked, or declines it ([control-app.md](control-app.md#website-bookings-and-requests)).
- **Kept whatever it holds** ([decision 0114](../decisions/0114-offline-requests-kept-whatever-they-hold.md)). The customer already sent it, so nothing in it refuses it. Each field is read on its own; one that can't be read, such as a malformed phone number, an unknown vehicle or service, a price shown that isn't a number, or an unknown consent version, is left empty and listed on the request as something to check, as are an address that can't be matched or is outside the area, a job that can't be priced, a field missing or one not used. A request with anything unreadable also keeps the body exactly as it arrived, shown on its screen. A number that can't be read matches no customer and records no consent. Only these are refused: a bad signature (`401`), a body that isn't JSON or an object (`400`), and one with no usable `request_id` (`400`), since a second replay of it couldn't be told from the first. The signature is checked before the body is read. A second replay of the same `request_id` changes nothing.

## Offline quote requests: POST quote-requests/offline

A quote request sent while the server can't be reached, or while Google's address suggestions are down, is held and replayed by the same piece, signed the same way. It carries no photos: the form tells the customer they can text photos later. The body is the quote request's fields (vehicle, `size`, `service` or `"not_sure"`, `condition`, `add_ons`, `description`, name, mobile, consents, `preferred_days`) plus the website's `request_id`, `submitted_at`, and the `place_id` with its `session_token` or the `address` as typed. Nothing the customer sent is lost: an address that can't be checked, a job the site would book online after all, or any field that can't be read, is kept with the problem noted on the request for the owner, with the body as it arrived when something couldn't be read ([decision 0114](../decisions/0114-offline-requests-kept-whatever-they-hold.md)). It is refused only as a time request is. A second replay of the same `request_id` changes nothing.

## Quo's webhook: POST webhooks/quo

Quo, the texting service, calls this endpoint with each reply a customer texts to the business number and with each delivery update for a text the app sent ([decision 0133](../decisions/0133-texting-through-quo.md), [text-messages.md](text-messages.md#replies-from-customers)). It is not for the website: no browser calls it, so it has no Turnstile check and sends no CORS headers. It takes `POST` only, JSON up to 64 KB, and is rate-limited per address like every other endpoint (kind `webhook`).

- **Signed or refused.** Quo signs each delivery the Standard Webhooks way, in its API version 2026-03-30: the headers `webhook-id`, `webhook-timestamp` (Unix seconds) and `webhook-signature` (`v1,` and a base64 HMAC-SHA256, one or more, space-separated) over "id.timestamp.raw body", with the secret `QUO_WEBHOOK_SECRET` (`whsec_` and base64). A delivery with no signature, a signature that doesn't match, or a timestamp more than 5 minutes off answers `401` and is read no further. Without the secret, every delivery is refused.
- **Handled once.** Each delivery's `webhook-id` is kept for 7 days. Quo retries anything but a 2xx for about 27 hours, so a delivery it sends again answers `200` and does nothing more. An error on the server answers `500`, and Quo's retry handles it.
- **The events:** `message.delivered`, `message.failed` and `message.undelivered` set a text's status, found by Quo's message ID; an update about a text the owner sent from the Quo app is ignored. `message.received` is a customer's reply, handled as [text-messages.md](text-messages.md#replies-from-customers) says. Every other event type is acknowledged and ignored.
- **Still open in requests mode**, so replies and delivery updates keep arriving while online booking is paused.

## Stripe's webhook: POST webhooks/stripe

Stripe calls this endpoint with each payment and refund ([decision 0144](../decisions/0144-recording-payments-and-stripe-pay-links.md), [payments.md](payments.md#stripes-webhook)). No browser calls it, so it has no Turnstile check and sends no CORS headers. It takes `POST` only, JSON up to 256 KB, and is rate-limited per address (kind `webhook`). The endpoint is set up in Stripe's Dashboard with API version `2025-08-27.basil` ([decision 0147](../decisions/0147-stripe-api-version-2025-08-27-basil.md), [../operations/setting-up-stripe.md](../operations/setting-up-stripe.md)).

- **Signed or refused.** Stripe signs each event in the header `Stripe-Signature: t=<Unix seconds>,v1=<hex HMAC-SHA256>` over "timestamp.raw body", with the endpoint's secret `STRIPE_WEBHOOK_SECRET` (`whsec_…`). An event with no signature, a signature that doesn't match, or a timestamp more than 5 minutes off answers `401` and is read no further. Without the secret, every event is refused.
- **Handled once.** Each event's ID is kept, in the same transaction as what it records. Stripe sends again anything but a 2xx, for up to 3 days, so a repeat answers `200` and does nothing more. An event that fails part way is undone: it answers `503` when Stripe couldn't be read back, `500` for anything else, and Stripe's retry handles it.
- **The events:**
  - `checkout.session.completed` (and `checkout.session.async_payment_succeeded`), when paid: the session's PaymentIntent is read for its charge, the method, the fee and the net, and the payment is recorded on the pay link's job, or makes the gift card of the pay link's sale. One for a sale already paid or deleted is listed unmatched. A session not from a pay link is listed unmatched.
  - `charge.succeeded`, card-present only (Tap to Pay in Stripe's app): an unmatched Stripe payment ([decision 0145](../decisions/0145-matching-tap-to-pay-payments.md)). Other charges come through their Checkout session.
  - `charge.updated`: fills in a fee Stripe hadn't settled yet.
  - `refund.created` and `refund.updated`, once succeeded: a refund on its payment, once per refund.
  - Every other event type is acknowledged and ignored.
- **Still open in requests mode,** so payments keep being recorded while online booking is paused.

## The pay link: GET /pay/{code}

Each job's short pay link, such as `https://api.dixiedetail.com/pay/7KQ4M9XP`, which the payment text and the QR code give ([decision 0144](../decisions/0144-recording-payments-and-stripe-pay-links.md), [payments.md](payments.md#the-pay-link-and-the-qr-code)). It and the receipt page are the only public addresses outside `/api/public/` besides `/health`.

- **Exactly that path:** `/pay/` and 8 characters from `23456789ABCDEFGHJKMNPQRSTVWXYZ`. Caddy's public door and the public service's entrance check let through only that, with the same expression in both, which a test checks. A trailing slash, a lowercase or shorter code, or anything after it is refused.
- **What it answers:**
  - **Something owed:** it makes a Stripe Checkout session for the job's balance now, carrying the job's reference, and answers `302` to `checkout.stripe.com`. A session for the same amount made in the last 50 minutes is reused.
  - **Nothing owed:** `302` to the job's receipt page. A job paid only by imported payments, which has no receipt, says nothing is owed.
  - **An unknown code:** a plain not-found page, `404`.
  - **A canceled job:** `410`, with the business's number, also on the way back from Stripe.
  - **Stripe can't be reached:** `503`.
  - **Back from Stripe:** `?done=1` answers `302` to the receipt once the payment is recorded. Until then it says the receipt will be there in a moment and refreshes itself every 5 seconds, 5 times at most (`&refresh=1` to `5`). Only the first look counts as the customer's return. `?canceled=1` says nothing was charged.
- **Plain HTML,** `no-store` and `noindex`. No page names the customer or shows anything about the job beyond the amount on Stripe's page.
- **Rate-limited** per visitor, 20 every 10 minutes (kind `pay`), answering `429` with a plain page.

**A gift card sale's link** ([decision 0199](../decisions/0199-gift-cards-for-a-service.md)) works the same way. A pay link belongs to a job or to a sale, never both. Unpaid, it goes to Stripe for the sale's amount. Paid, it answers `302` to its receipt. A deleted sale's code is unknown, `404`.

## The receipt page: GET /receipt/{code}

Each job's receipt, which is also its invoice, such as `https://api.dixiedetail.com/receipt/7KQ4M9XP`, with the code of the job's pay link ([decision 0190](../decisions/0190-receipts-sent-by-hand-from-one-page.md), [payments.md](payments.md#receipts)).

- **Exactly that path,** by the same expression as the pay link, in Caddy and the public service.
- **What it answers:** the receipt, worked out from the job as it stands now. An unknown code and a job with no payment recorded here get the same plain not-found page, `404`. A gift card sale's code, once paid, shows what was bought, the amount, the date and "Paid in full", never the card's code; until then it is not found.
- **What it leaves out:** the street address, the customer's phone and email, payment references, gift card codes, and the reasons for adjustments and refunds. It does name the customer, their city and their vehicle, so the link is for the customer to share.
- **Plain HTML,** with the pay link's `no-store`, `noindex` and `no-referrer` headers and its rate limit (kind `pay`), counted together.

## The requests-only switch

`ops/site-mode.sh requests` pauses online booking for maintenance, a move to a new host or an outage of something the booking flow needs ([decision 0129](../decisions/0129-a-requests-only-switch.md)). While it's on, every endpoint under `/api/public/` answers `503` with `{"error": "requests_only", ...}`, `Retry-After: 600` and the CORS headers, except `POST webhooks/quo`, `POST webhooks/stripe`, `POST time-requests` and `POST quote-requests/offline`, which keep working. The pay link and the receipt page aren't under `/api/public/` and keep working too. The website treats the 503 like a server it can't reach and offers the request form from the first step, and Cloudflare's held requests are still delivered. `/health` isn't under `/api/public/`, so the public health check stays green. The mode is a row in the database (`SiteMode`), so it lasts through restarts until `ops/site-mode.sh normal`.

## Abuse and privacy controls

- **Turnstile** on every booking, upload session, address lookup session and quote request. The server sends the token, its secret key (Bitwarden secret `TURNSTILE_SECRET_KEY`) and the visitor's address to Cloudflare's siteverify. With no secret key set, every such request is refused.
- **Rate limits per visitor address**, counted in PostgreSQL so every app worker sees the same count. The visitor's address is Cloudflare's `CF-Connecting-IP` on the public door, kept only as a keyed hash, and counts older than a day are deleted. The limits, per kind, are in `PUBLIC_API_RATE_LIMITS` in `app/dixie/settings_base.py`.
- **Size limits and strict validation** on every input: known fields only, the right types, lengths capped, no control characters, phone numbers of 10 digits (decision 0049), JSON bodies up to 16 KB, photos up to their limit.
- **CORS only for the site's addresses**, held in the setting `PUBLIC_API_CORS_ORIGINS`, each trimmed of spaces and a trailing slash when it is read ([configuration.md](configuration.md#the-public-api)). A browser on any other origin is refused; a request with no origin, such as the smoke test, is allowed. No cookies are set or read.
- **Generic errors** and **no customer data** in any answer, as above.

## The answers' shapes are a tested contract

[data/public-api-shapes.yaml](../../data/public-api-shapes.yaml) records the shape of every answer the website reads: each field, its type, which may be left out and which may be null. Both sides are tested against it:

- `app/publicapi/test_contract.py` works the shapes out from the real API's answers and requires them to equal the file's;
- `site/tests/unit/contract.test.mjs` requires each answer of the website's fake API (`site/tests/fake/api.mjs`), which its browser tests run on, to fit the file exactly, with no field missing and none added.

So the fake can't drift from the real API. It once did: its quotes carried a `place` field the real API never sent, the booking flow came to rely on it, and every browser test passed while the real location step never unlocked. A deliberate change to an answer changes the file, the real API and the fake in the same pull request. Run `tools/run-tests.sh -s publicapi/test_contract.py`: when the shapes differ, it prints them as they now are, ready to paste.

## Test records

Customers and appointments have a **test record** flag. A test record never goes on the Jobs calendar, shows a "Test" badge in the control app, **Alerts** included, and is for every report to leave out as reports are built (the sales tax report and the GnuCash export, Phase 6). It is deleted by `python manage.py delete_test_records` (with `--dry-run` to count first, and `--json` to print the counts as one line of JSON, which `ops/launch-check.sh` reads), which deletes every test customer with their appointments, review flags, quote requests and photos, offline requests, second vehicle requests, the quotes their jobs and requests were priced from, every other quote for one of their addresses (a request priced again leaves its older quote behind), vehicles, addresses and consents, in an order that never trips a protected reference ([decision 0102](../decisions/0102-removing-or-canceling-a-job-booked-from-a-request.md)). It also deletes their texts, queued and sent, the pushes about them, the payments on their jobs with refunds and Stripe charges, the gift cards they bought ([decision 0150](../decisions/0150-test-records-cleanup-covers-phase-4.md)), and the gift card sales they never paid for, with their pay links. A gift card a test customer bought that paid for a real customer's job is kept, with its buyer, and the report says so. So is a test customer something else still refers to, such as a quote for their address that a real customer's job uses: they stay with their vehicles and addresses, a "Kept:" line names what refers to them ("customer 12: still used by quote 278"), and the rest are deleted. The run is all or nothing: a crash partway leaves every record, and photo files are deleted only once the records are gone for good. The dry run does the same deletion and undoes it, so its counts and "Kept:" lines are the real run's ([decision 0187](../decisions/0187-test-records-cleanup-keeps-what-is-in-use.md)). A booking or request from a mobile number in `TEST_PHONE_NUMBERS` is marked test automatically, and quiet matching puts it only on a test customer, never a real one.

`python manage.py api_smoke_test` checks the whole public path from the server:

1. It goes out through `https://api.dixiedetail.com` (`API_SMOKE_TEST_URL`), like a customer's browser.
2. It reads the pricebook, looks up a 2019 Toyota RAV4, checks the address `API_SMOKE_TEST_PLACE_ID` (a public place in the area, never a customer's), quotes an Exterior Only (with a condition level only if the published pricebook gives it one), books the first open time from the first test number, and sends a Full-size Vans quote request with one photo.
3. It checks both arrived as test records with the photo on disk, then deletes both, and prints `api-smoke-test: PASS`.

It can't solve a Turnstile widget, so it makes a one-time pass in the database, good for 10 minutes and ten uses, and sends that instead. Only something with the database can make one. Run it on the server with:

```
cd /srv/dixie-detail && docker compose run --rm --no-deps -T app python manage.py api_smoke_test
```

Two more scenarios try the control app's screens ([../guides/handling-website-bookings.md](../guides/handling-website-bookings.md#try-it-with-test-records)):

- `--scenario returning` makes a test customer with two identical 2019 Toyota RAV4s, white and dark blue, and an address elsewhere, then books three times through the public address at the smoke test's place, on three different days: a color that picks the dark blue one, a blank color and a color that matches neither. It checks the first gets an address flag only, and the other two an identical-vehicles flag each.
- `--scenario quote` sends a test quote request for a Full-size Vans vehicle, a 2021 Ford Transit from the photo card, with two photos.
- `--keep` leaves what a scenario made, for the owner to try the review queue and the request screens; `delete_test_records` removes it afterwards. Without it, the scenario deletes what it made, as the basic run does.

The two scenarios refuse to start while test records from an earlier run are still there, since a booking would match them instead; run `delete_test_records` first.
