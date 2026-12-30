---
title: Finding a customer and their history
summary: How to find a customer by name or phone, what the customer page shows, how to mark an address Previous or a vehicle Retired, and how to add or edit a customer, an address or a vehicle.
audience: [owner, staff]
visibility: internal
status: current
updated: 2026-12-30
tags: [guides, customers, vehicles, search, control-app]
related: [docs/decisions/0181-the-customer-screens.md, docs/decisions/0171-customer-pricing-rules.md, docs/decisions/0168-current-and-previous-records-and-the-catalog-on-the-vehicle-screen.md, docs/reference/text-messages.md, docs/decisions/0160-launch-readiness.md, docs/reference/control-app.md, docs/guides/installing-the-control-app.md, docs/reference/returning-customers.md, docs/decisions/0067-color-tells-identical-vehicles-apart.md, docs/decisions/0095-canceling-and-removing-jobs.md, docs/decisions/0096-booking-off-hours-inline-and-calendar-views.md]
---

# Finding a customer and their history

The **Customers** screen lists every customer and finds any of them as you type. From there you can see everything about them on one page, add or change their details and vehicles, and book them a job. You need to be signed in; see [installing-the-control-app.md](installing-the-control-app.md).

## Find a customer

1. Tap **Customers** in the bar at the bottom of the screen, or the magnifying glass at the top of any screen. On a computer **Customers** is at the left, and the search box is at the top of every screen.
2. With nothing typed, the list shows every customer: those with the most completed jobs first, then the most recent visit, then by last name. Each row shows how many jobs the customer has had completed.
3. To narrow it, type in the search box at the top. The list filters as you type, in the same order; there is no Search button.
4. Tap the customer.

What you can type:

- **A name, or part of one.** "pat", "Pat Example" and "example pat" all find Pat Example. Every word you type must match the first name, last name, company or a second contact's name, so adding a word narrows the list.
- **A phone number in any format.** "(423) 555-0142", "423-555-0142", "423.555.0142", "4235550142" and "+1 423 555 0142" all work.
- **Part of a phone number,** at least three digits, such as the last four: "0142".
- **A name and part of a number,** such as "Pat 0142".

**Ask for consent,** under the search box, lists the customers with a booked job and no text consent on record, the soonest job first; the number is how many. Each has **Call** and **Record.** Call them, ask the question and record the answer.

A second contact's number or name finds the customer they belong to. Each result shows the city of the customer's newest current address after the name, their vehicles with each vehicle's color, their number, and any second contacts, so you can pick the right person when two names are alike. When nothing matches, the screen says so; **New customer** is at the bottom. A search shows up to 50 customers; type more to narrow it down. From a customer's page, **Book job** shows the price and open days for their vehicle, and **Blank booking** opens the booking form; see [booking-a-job.md](booking-a-job.md), and tap an appointment's date to open the job.

## What the customer screen shows

At the top is how many jobs you have completed for them. The line under it says since when they have been a customer, whether texts reach them, and their own pricing today, such as "Since May 2025 · Texts OK · Tahoe 10% off". "Replied STOP", "No text consent" and "No phone number" are in red. Then **Call, Text, Email** (when there is an email) and **Edit.** **Book job** is at the bottom of the screen, or at the top on a computer.

Under that, **Alerts** has everything open about them: a request to price or book, a text to answer, a job to confirm, an unpaid job. Each has the same button as on the **Alerts** screen, and **Done** keeps you here. With nothing open it isn't there.

On a phone the rest is in four parts; on a computer they all show at once ([decision 0181](../decisions/0181-the-customer-screens.md)).

- **Jobs:**
  - **Booked,** soonest first. **Blank booking** opens an empty booking for them.
  - **Past,** newest first, each with its total before tax and "Paid", "Balance" with the amount still owed, or "Not paid". Tap one for its lines and payments.
  - **Canceled,** which opens with a tap: who canceled ("Customer canceled" or "Dixie Detail canceled"), the quoted total and how much notice was given. Jobs canceled before November 7, 2026, and canceled jobs from Baserow, say only "Canceled". See [booking-a-job.md](booking-a-job.md#cancel-a-job).
- **Details.** Tap a row to edit it.
  - **Vehicles,** current ones first: year, make, model and color, such as "2019 Honda Accord, silver", with the vehicle class and size. The color tells identical vehicles apart. Missing details are listed as "To fill in"; fill them in at the next visit.
  - **Addresses,** current ones first, with how each was verified and its tax. An address outside the area says "Out of area, approved".
  - Each vehicle and address has a **Current** switch: see [Current and Previous](#current-and-previous).
  - **Contacts:** their number, email, company and where they came from ("imported from Baserow" when they were), then second contacts, such as a spouse. Tap a second contact's number to call.
  - **Notes.**
  - **Quo:** whether they are in the Quo contacts. Only a manager changes **Keep out of Quo** ([customer-contacts-in-quo.md](../reference/customer-contacts-in-quo.md)).
- **Texts:** whether they agreed to appointment texts, and how.
  - **Record consent** shows the question to ask in person, on the phone or by text (**Copy wording** copies it), and records their yes or no with how and when they answered and an optional note ([text-messages.md](../reference/text-messages.md)).
  - **Consent history** has every answer. A manager can mark an answer entered wrongly **Recorded by mistake?** with a reason.
  - **Request Google review,** which only a manager changes, and the latest texts.
- **Pricing:** the customer's own prices, such as a grandfathered price, one rule a row: "Grandfathered price: Monthly Maintenance, 2019 Chevrolet Tahoe, set price $100.00 (regular $165.00 today)". "Regular prices" when there are none. Ended rules are grayed out, and a rule for a retired vehicle says it doesn't apply. See [Customer pricing](#customer-pricing). Their gift cards are here too, with **Sell.**

Switches save when you tap them. After you save a form, you are back in the part you came from.

## Customer pricing

Everyone sees a customer's pricing rules; only a manager adds, changes or ends one ([pricing.md](../reference/pricing.md#customer-pricing-rules), [decision 0171](../decisions/0171-customer-pricing-rules.md)).

1. On the customer screen, under **Pricing,** tap **Add,** or tap a rule to change it.
2. Give it a **Name,** shown on the job's line, such as "Grandfathered price" or "Friends & Family".
3. Pick the **Kind** and its **Value:** a percentage off, an amount off in dollars, or a set price. A set price is for exactly one service.
4. Tap the **services** it covers: main services, maintenance plans or add-ons.
5. Leave **All vehicles** on, which covers vehicles added later too, or switch it off and tap the vehicles.
6. Add a **Starts on** or **Ends on** date if it has one, and a note if you like, then tap **Save.**

When the rule covers the same service and vehicle as another of the customer's rules on overlapping dates, a warning says so, such as "Overlaps 'Friends & Family' on Monthly Maintenance for the 2019 Chevrolet Tahoe. The lower price is used." The rule is saved anyway.

Saving, changing or ending a rule then lists the customer's booked jobs, not paid in full, whose price would change, each with its price now and with customer pricing, all ticked. Untick any to keep as booked and tap **Update selected.** Each ticked job is re-quoted, with "Customer pricing: <name>" in its **Log**, and any payments on it are split again. Nothing is texted to the customer.

**End rule** keeps the rule on the record, applying to jobs up to today. A rule used on a job can't be deleted; one never used can.

## Add or edit a customer

- **New customer:** on the Customers screen, tap **New customer**, which stays at the bottom of the screen, above the bottom bar on a phone. One form takes the contact, the address and the vehicle, and saves all three or none. The first name, the address and the vehicle's year, make and model are required; company, source and notes are under **More**. Pick the address from Google's suggestions or type it, and pick the vehicle from the lists or tap **Not listed?**. **Save** opens the customer. A mobile number already on a record shows that customer to open instead. The number formats itself as you type, to (423) 555-0142, and pasting one in any format works too; it is saved as 10 digits. A number that is not a full 10-digit US number is refused with a message.
- **While booking:** **New customer** saves the customer, address and vehicle in one form; see [booking-a-job.md](booking-a-job.md#pick-or-add-the-customer).
- **Edit:** on the customer screen, tap **Edit**, change what you need, and tap **Save**, which stays at the bottom of the screen while you scroll. The back arrow beside the title leaves without saving.

Every change records who made it and when.

## Current and Previous

Each address and vehicle on the customer screen has a switch, like the Open and Closed switch on More → Schedule. Flipping it saves at once, with the change in the record's history.

- An address is **Current** or **Previous.** Mark one Previous when the customer no longer has jobs there, such as after they move. It is kept for the jobs done there, grayed out below the current ones, and left out of booking and customer matching.
- A vehicle is **Current** or **Retired.** Mark one Retired when the customer no longer has it. It is kept for its jobs, grayed out below the current ones, and left out of matching and the booking form.

If booked jobs are still at an address you mark Previous, or on a vehicle you mark Retired, the switch still saves, and a note under it lists those jobs with their dates and services. The jobs are not changed: open each one to change its address or vehicle, or leave it as booked.

The edit screens have the same switch. Every other field can still be changed whichever way it is set.

## Add or edit an address

1. On the customer screen, under **Details,** tap **Add** beside Addresses, or tap an address.
2. Start typing the street. After 3 letters, Google's suggestions appear under it; pick one and the street, city, state and ZIP code fill in, already verified as that Google place, with the county and tax rate shown. You can still add a unit or apartment. Changing the street, city, state or ZIP code after picking makes it a typed address again.
3. Or type the whole address. Saving checks it with the Census geocoder, then Google, as before. For an address neither finds, open **More** and turn on **Location by hand**.
4. Tap **Save**.

When suggestions can't be offered, the screen says "Address suggestions are unavailable" and the address is typed. That happens until the control app's Google key is set, when Google can't be reached, and once the day's Google limit is reached.

Editing an address where jobs were already done shows: "Its jobs show changes made here. Moved? Add a new address instead." Fix a typo here; for a move, add a new address instead, so the old jobs keep the place they were done.

## Add or edit a vehicle

1. On the customer screen, under **Details,** tap **Add** beside Vehicles, or tap a vehicle.
2. Pick the year, then the make, then the model, each list narrowed by the one before. These are the lists the website uses. A vehicle the lists don't have, such as one older than the catalog, is typed instead: tap **Not listed?**. Add the color, and always add it when a customer has two vehicles of the same make, model and year.
3. Once all three are picked, the catalog fills in the vehicle class and size. When the size depends on the vehicle, the screen asks the website's question, such as "Does it have a third row of seats?" or "Regular cab, or extended or crew cab?", and the answer sets the size. Leave it unanswered if you don't know; the size is then listed as "To fill in".
4. When the catalog has no class, the screen says why (the model year waits in the review queue, it goes to the photo cards, the year is before the catalog starts, or the vehicle was typed) and you pick the class and size yourself. Leave them blank if you are not sure.
5. Tap **Save**.

The class the catalog fills in can't be changed, except by a manager: switch on **Own class**, pick the class and size, and say why, such as "lifted". The vehicle keeps that class over the catalog's. Switch it off to go back to the catalog's class.

Changing the year, make or model classifies the vehicle again, and before you save the screen shows the class it has now beside the new one. A vehicle whose year, make and model don't change keeps its class; a catalog change reaches it through the Differences screen. Entering the year of a vehicle marked "confirm the year" clears that mark.

Changing a vehicle never changes the price of a job already booked; booked jobs keep the prices they were quoted.
