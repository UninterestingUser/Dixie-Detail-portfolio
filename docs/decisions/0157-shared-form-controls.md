---
id: 157
title: "Shared form controls: condition, crew, phone, vehicle and the customer step"
summary: "Condition starts at 1, crew lists people with the default picked, phone fields format as you type, year, make and model are one set of dropdowns, and Scheduling settings reads plainer."
date: 2026-12-03
area: control-app
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-22
supersedes: []
superseded_by: []
related: [docs/guides/control-app-ui.md, docs/reference/control-app.md, docs/guides/booking-a-job.md, docs/guides/finding-a-customer.md, docs/operations/using-the-catalog-screens.md, docs/reference/scheduling-and-calendars.md, docs/decisions/0049-phone-numbers-ten-digits.md, docs/decisions/0103-service-levels-for-interior-work-and-level-3-by-quote.md, docs/decisions/0153-check-availability.md, docs/decisions/0155-the-price-tab.md, app/control/vehicle_picker.py, app/control/forms.py, app/control/test_form_controls.py, tools/test-app-js.mjs]
---

# 0157: Shared form controls: condition, crew, phone, vehicle and the customer step

**Status:** superseded in part by [0176](0176-control-app-v2.md): Scheduling settings is titled Booking rules, and the condition reads "1: Regular", "2: +10%" and "3: Custom" as its screens are rebuilt; and by [0180](0180-one-screen-for-price-and-open-times.md): the condition and crew are chips, and the customer step is titled Customer; the rest stands · **Date:** 2026-12-03 · **Area:** control-app

## Context

The same field looked and worked differently from screen to screen:

- **Condition:** Check availability opened with "Pick the condition" and showed no days until one was picked. The booking screen already started at 1. The choices read "1: adds nothing", "2: adds 10%" and "3: priced by hand".
- **Crew:** both lists started at "The service's default", which hid what that default was.
- **Phone numbers** were typed in any format and only tidied when saved.
- **Year, make and model** were dropdowns on Check availability and the quick price check, typed boxes with suggestions on the Vehicle Catalog search, plain boxes on the Price tab's catalog search, and a number box and two text boxes on a customer's vehicle.
- **The customer step after picking a time,** "Who is it for?", had its search box at the bottom of the screen, unlike the Customers tab.
- **The Scheduling settings screen** used terms like "Least gap" and "Setup, minutes for one person".

The control app polish, part A, asked for one way each.

## Decision

- **Condition** is preselected to 1 everywhere it appears, with no empty choice. The choices read "1: regular price", "2: 10% surcharge" and "3: price manually". The percentage comes from the pricebook version, so a changed surcharge changes the label, and no price is written into the code. Check availability and the quick price check show their days and price as soon as the service is picked. Condition still appears only for the services that take one.
- **Crew** lists "1 person" and "2 people", from the crew sizes the pricebook allows, with the service's default preselected. On the booking screen, picking a service preselects its default crew. A job being changed shows its own crew.
- **Phone fields** format as you type, to (###) ###-####, with the website booking form's formatter. A stored number shows formatted, and the 10 digits are stored as before ([decision 0049](0049-phone-numbers-ten-digits.md)). Backspace over a bracket or dash removes the digit before it, so the cursor never gets stuck.
- **Year, make and model** are one partial and one source everywhere: Check availability, the quick price check, the Vehicle Catalog search on Price and on its own screen, and a customer's vehicle. The source is the catalog the website's booking form uses. The year comes first, then the make, then the model, each list holding only what the one before allows. Changing the year clears a make that year doesn't have.
- **A customer's vehicle not in the catalog** can be typed. Some customer vehicles are older than the catalog, or are models it doesn't list. Their year, make and model are kept as typed: an existing vehicle the lists don't have opens with typed boxes, and **Not listed? Type the year, make and model** switches a new one to them. Check availability and the quick price check keep **Not listed? Pick the vehicle class**, as the website does.
- **The customer step** is titled **Select customer**, with "Select an existing customer or add a new one." The date and time picked are on the line below. It has the Customers tab's layout: the label "Name or phone number" above a full-width search box, and **Add a customer** at the bottom.
- **Scheduling settings wording:**
  - The description reads "Changes apply to future bookings. Existing jobs remain unchanged. If any changes affect existing jobs, you will be prompted to keep or reschedule each."
  - **Total setup time** and **Total breakdown time** are each "Minutes, divided by the number of people on the job."
  - The rounding field keeps its label, with "Total time on site is rounded to the increment selected."
  - "Gap between jobs" becomes **Job buffer window**. Its field is **Minimum buffer between jobs**, with "The minimum time, in minutes, between one job's scheduled end and the next job's scheduled start. Drive time determines the buffer between jobs, but is never less than the value set here."
  - The rule's name in a rule-break alert is now "Job buffer window" too, so the screen and the alert agree.

  Only the words change. Every value and rule stays as it was.

## Alternatives considered

- **Keep a "service's default" crew choice.** That needs no change when the service changes. But it hides what the default is, and the booking screen then shows a crew no one picked.
- **Leave the Vehicle Catalog search as typed boxes, because it accepts other spellings such as "GLE-Class".** One set of dropdowns is what the task asked for. A model appears in the list under the catalog's own name, so another spelling isn't needed to find it.
- **Dropdowns only on a customer's vehicle.** That would force a vehicle older than the catalog into the wrong year or model. Typing stays available for those.

## Consequences

- `control/vehicle_picker.py` and `control/_vehicle_picker.html` are the one place the year, make and model dropdowns are built. `/vehicle-picker/` reloads them after a change. The catalog's own make and model lists (`/catalog/makes/`, `/catalog/models/`) are gone.
- The Vehicle Catalog search no longer offers makes that have model years but no classification yet; it lists what the website lists.
- `tools/run-tests.sh` runs the control app's script in node (`tools/test-app-js.mjs`): the phone formatting and the crew preselection.
