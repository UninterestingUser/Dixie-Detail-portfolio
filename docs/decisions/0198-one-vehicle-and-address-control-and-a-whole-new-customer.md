---
id: 198
title: "One vehicle control and one address control, and a new customer saved whole"
summary: "Price & book, the booking and Edit job share one menu of a customer's vehicles and one of their addresses, each with a way to add a new one, saved with the job. New customer always takes the contact, address and vehicle."
date: 2026-12-30
area: control-app
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-30
supersedes: []
superseded_by: []
tags: [control-app, booking, customers, vehicles, addresses]
related: [app/control/choices.py, app/control/job_place.py, app/control/new_customer.py, app/control/availability_views.py, app/control/appointment_views.py, docs/decisions/0180-one-screen-for-price-and-open-times.md, docs/decisions/0168-current-and-previous-records-and-the-catalog-on-the-vehicle-screen.md, docs/decisions/0067-color-tells-identical-vehicles-apart.md, docs/reference/control-app.md, docs/guides/booking-a-job.md, docs/guides/finding-a-customer.md]
---

# 0198: One vehicle control and one address control, and a new customer saved whole

**Status:** accepted · **Date:** 2026-12-30 · **Area:** control-app

## Context

Price & book, opened from a customer, showed the year, make and model lists filled in with their newest vehicle, not the vehicles they have. A vehicle or address not on record had to be added on its own screen first, halfway through a booking, and stayed on the record if the booking came to nothing. New customer from the Customers tab took the contact alone, so a record could be left with no address or vehicle. The booking form's class didn't follow when another vehicle was picked, and Edit job lost an address since marked Previous.

## Decision

- **One control for the vehicle and one for the address,** on Price & book, the booking and Edit job (`app/control/choices.py`). Each is a menu of the customer's current records, each vehicle with its color, never one Retired or Previous. **Add new vehicle** or **Add new address** puts the boxes of a new one in the menu's place, with a way back.
- **The menu starts on the one with the most completed jobs.** A tie goes to the latest completed job, then to the newest record. A customer with none starts on the boxes. Edit job starts on the job's own, even one no longer current.
- **Picking another vehicle takes its class and size,** and so its price, time and open days.
- **A price check saves nothing.** A new vehicle or address goes on to the booking, already filled in and marked **New**, with a box for the color. It is saved in the job's transaction: all of it, or none.
- **A new address gets its own screen's checks:** it must be found, or placed by hand, and the message after the save says its county, tax and whether it is in the service area. As on that screen, one outside the area is said, not refused.
- **A match with a current record is offered,** with **Use it**. An address is the same with the same street, unit and ZIP code. A vehicle is the same with the same year, make and model, unless both have a color and the colors differ. For two alike with nothing to tell them apart, tick **A different vehicle**.
- **New customer is always the whole form:** contact, address and vehicle, saved together or not at all. The year, make and model are required; so is the address. Saving opens the customer, or the booking when it came from Price & book. The short form is for **Edit customer** only. A customer made another way, such as a gift card's buyer, can still have no address or vehicle.

**What it amends:**

| Decision | What changes | What stands |
| --- | --- | --- |
| [0180](0180-one-screen-for-price-and-open-times.md) | From a customer, Price & book starts on what they book most, not the newest; New customer opens from the Customers tab too, with Notes | One screen for price and days, one form saved whole, the number check, the suggestions |
| [0168](0168-current-and-previous-records-and-the-catalog-on-the-vehicle-screen.md) | Suggestions, and a new vehicle's class from the catalog, on the booking too | The switches, the key and cap, and that only a manager gives a vehicle its own class |

## Alternatives considered

- **Save the new vehicle or address first, then book.** A refused or dropped booking leaves records behind.
- **Use a matching record without asking.** Two alike in one household or fleet would become one.
- **Refuse an address outside the area.** The address screen doesn't, and an approval is a manager's to give.

## Consequences

- Price & book keeps its shorter boxes for something new: the lists or a class, and the street and ZIP. The booking asks for the rest.
- A typed address is looked up for the live price and again at the save. The Census geocoder is free; a picked suggestion is looked up once.
- The list of customers still shows each one's newest vehicle and city.
