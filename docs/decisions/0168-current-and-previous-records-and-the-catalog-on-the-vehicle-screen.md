---
id: 168
title: "Current and Previous switches, address suggestions, and the catalog's class on a customer's vehicle"
summary: "Addresses and vehicles get a Current switch that saves at once, the address screens offer Google's suggestions with the control app's own browser key, and a customer's vehicle takes its class and size from the catalog."
date: 2026-12-10
area: control-app
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-12-22
supersedes: []
superseded_by: []
related: [app/control/record_switches.py, app/control/vehicle_class_part.py, app/control/location_views.py, app/control/static/control/places.js, app/geo/verification.py, docs/guides/finding-a-customer.md, docs/guides/control-app-ui.md, docs/reference/control-app.md, docs/reference/configuration.md, docs/decisions/0024-google-maps-platform.md, docs/decisions/0076-catalog-screens-in-the-control-app.md, docs/decisions/0115-address-lookup-sessions-and-a-public-share.md, docs/decisions/0157-shared-form-controls.md, docs/decisions/0158-business-hours-booking-policies-and-two-jobs-a-day.md]
---

# 0168: Current and Previous switches, address suggestions, and the catalog's class on a customer's vehicle

**Status:** accepted, extended by [0180](0180-one-screen-for-price-and-open-times.md): suggestions also on Price & book and New customer, and by [0198](0198-one-vehicle-and-address-control-and-a-whole-new-customer.md): on the booking too · **Date:** 2026-12-10 · **Area:** control-app

## Context

A customer's addresses and vehicles were kept or set aside with a checkbox on their edit screens ("Active", "Still the customer's"), and the customer page marked the ones set aside with a badge. Marking an address no longer used meant opening it, unticking a box and saving.

Addresses were typed in full on the control app, then checked with the Census geocoder and Google. The website's booking form already offered Google's suggestions, which give a verified place at once.

A customer's vehicle took its year, make and model from the catalog's lists, but its class and size were picked by hand by anyone, and only a separate form under the vehicle could give it its own class. The class picked could disagree with what the website would give the same vehicle.

## Decision

- **A Current switch on each address and vehicle,** built like the Open and Closed switch on Business hours ([decision 0158](0158-business-hours-booking-policies-and-two-jobs-a-day.md)). An address reads Current or Previous, a vehicle Current or Retired. It is the record's existing `active` field: booking and quiet matching treat it as before. Flipping it on the customer page saves at once (htmx), records "Marked Previous in the control app" (or the like) in the record's history, and draws the section again, current records first and the others grayed out. The edit screens use the same switch in place of their checkboxes. The badges "No longer used" and "No longer on the record" are gone.
- **Booked jobs are noted, not changed.** A Previous address or Retired vehicle still on booked jobs is saved anyway, with a note under its card listing those jobs, each linked, with its date and service.
- **Address suggestions on the address screens.** The website's Places Autocomplete (New) code is ported to `control/places.js`: US only, the same bias to the service area and place types, and one session token for the typing and the lookup. It uses a browser key of the control app's own, `GOOGLE_MAPS_CONTROL_KEY`, a non-secret setting restricted in Google Cloud to the control app's address and Places API (New). Picking a suggestion sends only its place ID and session token to the server, which looks the place up with `geo.verification.address_from_place(public=False)`, so it counts against the control app's share of the Place Details cap, never the website's ([decision 0115](0115-address-lookup-sessions-and-a-public-share.md)). The server keeps that answer in the session, fills in the form, and on saving applies it as a verified Google place without a second lookup, as long as the street, city, state and ZIP code are still as Google gave them. A unit can be added. Coordinates never come from the browser.
- **Typing works as before.** Without the key, once the cap is reached, or when a call fails, the screen says suggestions are unavailable and the address is typed and checked with the Census geocoder and Google, with **Set the location by hand** for one neither finds.
- **Editing an address with past jobs warns** that those jobs show whatever is saved, and that a move is a new address with the old one marked Previous.
- **The catalog gives a customer's vehicle its class.** Year, make and model are the website's lists (`publicapi.catalog`, called directly), with **Not in the list?** to type them. Once all three are picked, `classify()` gives the class and size, the vehicle is linked to its catalog model, and the website's size question is asked when the size depends on the vehicle. When the catalog gives no class (the photo cards, the review queue, a year before the catalog, a typed vehicle), the class and size are picked by hand, with a line saying why.
- **Only a manager overrides it.** For anyone else the catalog's class is read-only. A manager ticks **Give it its own class**, picks another class or size, and must give a note such as "lifted"; it is saved as the vehicle's own override (`Vehicle.override_class`, logged on the catalog model). Unticking it goes back to the catalog's class. The separate class override form under the vehicle is removed.
- **Changing year, make or model classifies again,** showing the saved class beside the new one before saving. Entering a year clears `confirm_year`. A vehicle whose year, make and model don't change keeps its class, as before: a catalog change reaches it through the Differences screen. Booked jobs keep their quoted prices.

## Consequences

- The production `.env` needs `GOOGLE_MAPS_CONTROL_KEY` for suggestions to appear. Until it is set, the address screens behave as they did.
- The control app has no Content Security Policy, so the browser's calls to `places.googleapis.com` need no exception. If one is added, it must allow that host in `connect-src`.
- Each picked suggestion is one Place Details call from the control app's share. Typing without picking costs nothing, because the session token covers the suggestions.
- A suggestion picked and then changed is checked as a typed address, which can mean a Census or Text Search call too.
- A save drawn for one year, make and model but posted with another, which happens only if the screen's script didn't run, is shown again to check the class before it saves.
- Old records keep their `active` value. Nothing is migrated.
