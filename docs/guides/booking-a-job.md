---
title: Booking a job
summary: How to read the schedule's five views, book a job or a maintenance series as the price and rules are checked, book outside the rules with a reason, and move, reprice, edit, cancel or remove a job.
audience: [owner, staff]
visibility: internal
status: current
updated: 2026-12-30
tags: [guides, booking, appointments, schedule, maintenance, control-app]
related: [docs/decisions/0189-promotions-apply-by-the-day-a-price-is-set.md, docs/decisions/0180-one-screen-for-price-and-open-times.md, docs/decisions/0177-move-and-reprice.md, docs/decisions/0171-customer-pricing-rules.md, docs/decisions/0169-an-advance-reminder-for-jobs-booked-well-ahead.md, docs/decisions/0141-the-day-of-a-job.md, docs/guides/running-a-job-day.md, docs/decisions/0136-the-reminder-and-the-review-request.md, docs/decisions/0133-texting-through-quo.md, docs/reference/text-messages.md, docs/decisions/0106-add-ons-go-with-listed-services.md, docs/decisions/0107-default-staff-and-needs-you-for-decisions.md, docs/reference/control-app.md, docs/reference/pricing.md, docs/reference/scheduling-and-calendars.md, docs/guides/assigning-staff.md, docs/guides/finding-a-customer.md, docs/decisions/0069-booking-staffing-and-publishing-in-the-control-app.md, docs/decisions/0095-canceling-and-removing-jobs.md, docs/decisions/0096-booking-off-hours-inline-and-calendar-views.md, docs/decisions/0097-rules-alert-before-services-and-schedule-view-bar.md]
---

# Booking a job

The control app opens on **Today** ([running-a-job-day.md](running-a-job-day.md)); the jobs are on **Schedule**. Every price is worked out by the pricing engine from the pricebook; you never type a price, except a custom one or your own on **Reprice**.

## Read the schedule

A bar of icons along the top of the Schedule screen picks the view, in this order: List, Day, 3 Days, Week and Month. The current view is underlined. The bar stays at the top while you scroll, with the dates, **Today** and the arrows by it. Each phone or computer remembers the last view you picked, so the phone can open in List while the computer opens in Week. With nothing picked yet, the screen opens in List.

- **List:** the days with jobs, opening at today. Scroll down for later days and up for earlier ones; they keep loading as you go. Days with no jobs are left out, but today always shows, with "No jobs today." when it is empty. Each job shows its arrival and leaving time, the customer, the services, the vehicle with its color, the city, the total and who is assigned.
- **Day**, **3 Days** and **Week:** an hour on each row and a column for each day. Each job is a block from arrival to leaving time, with the customer, the times, the services and the model. The hours cover the working day and stretch to fit any job outside it. A closed day is shaded and says "Closed"; hover over it on a computer to see why. Today has a red line at the current time.
- **Month:** a box for each day, with each job as a small block. A day with more than fits shows "+2 more". Tap a day to open it in Day view.

A yellow line such as "2 to settle" counts the unconfirmed jobs starting soon and the calendar notes. Tap it to open them.

Weeks start on Sunday. Every view has **Today** and **‹** and **›** for the previous and next day, days, week or month; on a phone you can also swipe left or right. Tap a job to open it. A booked job is dark blue; a completed job is light green. A booked job with no one on it says "No staff assigned". Canceled jobs are on none of the views.

## Price & book

**Book**, in the bar at the bottom or at the left on a computer, opens **Price & book**. So does **Check availability** on the Schedule screen. It answers "how much?" and "when?" on a call, before you pick the customer. It uses the website's vehicle list, prices and rules, and saves nothing until you book.

1. **Vehicle:** the year, the make, then the model. If the size depends on the vehicle, it asks, such as "How many rows of seats?". For one not in the lists, tap **Not listed?** and pick the vehicle class.
2. **Service:** only those priced for that vehicle. Then the **Condition** for Full Detail and Interior Only ("1: Regular", "2: +10%" or "3: Custom"), the **Add-ons** that go with the service, and the **Crew**, already at the service's default.
3. **Address:** open it and type the street. After 3 letters, Google's suggestions appear; pick one and the ZIP fills in, with the county and tax rate under it. Or type the street and ZIP. The address adds the sales tax and counts the drive to or from a job already booked that day. Without it, the days use the 60-minute minimum buffer.

The **price** shows each line, the total before tax, the time on site for one person and for two, and the total with tax once there is an address. On a phone, the price and service stay at the top while you scroll the days. On a computer, they stay with the **Open days** heading.

**Promotion** shows while a sale covers the job. The best one is already picked; tap **None** or another to change it. Your pick goes to the booking ([running-a-promotion.md](running-a-promotion.md)).

**Custom price** shows for a vehicle class or condition with no set price. Tap **Book** and set the price and time on the booking. It has no open days, because its length isn't known yet.

**Open days** has a row for every day, such as "Dec 29 – Tue". More load as you scroll, to the end of the control app's scheduling window. Changing a choice starts the list again.

- **An open day** shows its start times, such as "8:00" and "8:30". On a phone, slide them sideways for more. Tap one to book it.
- **A day with no open time** is gray, with the reason: **Closed** (a closed weekday or date), **Time off**, **Too soon** (inside the lead time), **Too far ahead**, **Booked** (the day already has two jobs) or **Doesn't fit** (the job won't fit after the day's first job and still end by Close).
- **Override,** on every day, is for managers only. It opens the booking for that date with the time to pick, and goes through [Book off hours](#book-off-hours).

## Pick or add the customer

A time opens **Customer**, with the day, the job and the price at the top. Type a name or phone number and tap the customer. The city of their newest current address follows each name, so you can tell two alike apart.

For someone new, tap **New customer**. One form takes the name, mobile number, address and the vehicle's color, with company, source and notes under **More**; the vehicle is the one you priced. An address you already picked is filled in. Tap **Save, then book**. All three are saved together, or none if something needs fixing.

If the mobile number is already on a record, that customer shows under it. Tap them to book for them instead.

If the customer you picked doesn't have that vehicle or address on record, the booking has it filled in and marked **New**. Type the vehicle's **Color**. Both are saved to the customer when you tap **Book**, and not before.

## Book a job

1. Tap a time on **Price & book**, as above. Or find the customer (see [finding-a-customer.md](finding-a-customer.md)) and tap **Book job** on their page: Price & book opens with a menu of their vehicles and one of their addresses, each on the one with the most completed jobs, and a time goes straight to the booking. **Blank booking** there opens the booking form with the same two picked and no service.
2. **At the top** are the customer, the vehicle and the service. Tap **Change** to change one. The vehicle's class and size come from its record; change them if they are wrong. For a vehicle or address they haven't used before, tap **Add new vehicle** or **Add new address**; it is saved with the job. "On record" means they already have it: tap **Use it**. If it's another one just like it, type its color or tick **A different vehicle**.
   - **Condition 3: Custom** has no set price: type your price before tax for the whole job, add-ons included, and pick the time **On site**, setup and breakdown included. The Level 2 price shows for reference, and your price is kept as the job's quote.
   - **Add-ons** each go only with some services (see [Add an add-on outside the rules](#add-an-add-on-outside-the-rules)).
   - **Crew** goes to the new service's default when you pick another service; change it only if you know otherwise.
3. **Date, time, address and notes.** Any date and time can be booked, but one outside the scheduling rules needs a reason (see [Book off hours](#book-off-hours)). **Repeat** shows for the maintenance services.
4. **Custom price** sets your own price before tax for the whole job, with a reason. No promotion or customer pricing comes off it. In a series, every visit gets it. It isn't there for Condition 3, which has its own price box.
5. The **Price** box updates as you change anything: each line, the total before tax, the **service time** for the crew and the **time on site** with setup and breakdown. "Full day: consider a second person" appears for 8 or more hours on site for one person. Sales tax is added once the address is picked. The total also stays beside the **Book** button. While a sale covers the job, it has the **Promotion** row too.
6. Tap **Book**. The job opens with the default staff assigned ("Assigned Kris Grassman, the default staff."), whoever else qualifies. Change the crew on the job if someone else is going, or add the second person to a two-person job, as in [assigning-staff.md](assigning-staff.md). A warning appears if the job overlaps another that day.

A job you book is confirmed, and the customer is texted a booking confirmation if they agreed to texts: one for a whole maintenance series. The job's **Texts** section shows whether it went, or why not ([../reference/text-messages.md](../reference/text-messages.md)).

At 5 PM the evening before the job, the customer is texted a reminder with the arrival time, the street and the preparation notes for the job's services, unless the job was booked or moved after 5 PM that evening. It appears under the job's **Texts** like the others. To change what the notes say, see [Preparation notes and scheduled texts](#preparation-notes-and-scheduled-texts).

A job booked at least 14 days ahead also gets an early reminder at 5 PM, 5 days before it, so the customer has time to change it. Moving the job to another day counts as booking it then; changing only its time doesn't. If it doesn't go, because the job was canceled or moved, or no longer qualifies, the job's **Texts** says why.

## Book off hours

The scheduling rules are checked as soon as you pick the date or time, before you choose the services, and again on every change. Until the services are all chosen, only the rules that don't depend on them are checked: closed days, holidays and Time Off, how far ahead the date is, the allowed arrival times, and whether the day already has two jobs, so a full day shows the alert at once ("The day already has 2 jobs; a day holds at most 2"). Once the services are chosen the full check runs and the alert updates: it can appear, such as when a second job would end after Close or start too soon after the first.

When the choice breaks a rule, such as a closed day, a time not in the day's start times, a day with two jobs or a job that would run past closing, an alert appears right under the date and time:

1. First the rule or rules it breaks, in plain words, such as "Sunday is a closed day".
2. Then "Outside the rules. Reason needed."
3. Then a **Reason** box. Type why, such as "Customer works weekdays".

Pick a time that fits and the alert and the box go away; nothing is logged. While the alert shows, the reason is required: **Book** brings the form back with "Give a reason, or pick another time." until you type one. The server checks again when you tap **Book**, so if the time was taken while you filled in the form, or the connection was slow, the form comes back with the alert and the box showing.

Only a manager can book off hours. Anyone else sees "Only a manager can book off hours. Pick another time." The website never books off hours.

The job page lists each time the job was booked or moved off hours under **Booked outside the rules**: the rules it broke, the reason, who and when.

## Add an add-on outside the rules

Each add-on goes only with some services ([pricing.md](../reference/pricing.md#which-add-ons-go-with-which-service)): Carpet and Seat Extraction with Full Detail or Interior Only, and Headlight Restoration with Full Detail, Exterior Only or a paint correction. Tick one with another service and the Price box says so, such as "Seat Extraction doesn't go with Exterior Only".

A manager can book it anyway: type why in **Add-on reason**, such as "Customer's dog got into the back seat", and tap **Book**. Without a reason, **Book** brings the form back with "give the reason for adding it." The reason is logged with the job and listed under **Booked outside the rules** on the job page. Anyone else sees "A manager can add it, with a reason." Changing such a job later keeps its add-ons without asking again, unless you change its service or add-ons.

## Customer pricing on a job

When the customer has their own pricing ([finding-a-customer.md](finding-a-customer.md#customer-pricing)), it is used on its own: the Price box shows the rule's line under the regular price, such as a "Grandfathered price" line taking $65.00 off, and the sales tax is on the lower price. It counts the job's date, so each visit of a series, and a job moved into or out of a rule's dates, gets the right price. A job priced by hand never changes.

A manager can tick **Skip customer pricing** and give the reason, such as "Price for a new vehicle". The reason is kept in the job's **Log**. The box shows only when the customer has pricing rules.

## Book a maintenance plan

Monthly and Quarterly Maintenance are booked only here, never on the website.

- **A single visit:** book it like any other job, with **Repeat** left at "A single visit".
- **A repeating series:** set **Repeat** to Monthly or Quarterly and **Visits** to how many, the first included (2 to 24). Monthly visits fall on the same day of each month, Quarterly every three months, at the same time; in a shorter month the visit moves to the last day. Each visit is a job of its own, priced from the pricebook in effect on its date, and the job page shows it is part of a series. Visits past the control app scheduling window (90 days at launch; the website's window doesn't apply here) are listed by date in the alert; a manager gives one reason to book the whole series.
- **A second job the same day:** any day can hold two jobs, of any services, when both fit ([decision 0158](../decisions/0158-business-hours-booking-policies-and-two-jobs-a-day.md)). **Price & book**, with the address, shows the second job's placed start: the first job's end plus the longer of the drive and 60 minutes, rounded up to the quarter hour. Book it at that time or later on the quarter hour, as long as it ends by Close. The Latest start applies only to the first job.

## Move a job

Open the job and tap **Move**. **Reschedule**, on a Time Off clash and on jobs a settings change affects, opens the same screen.

1. The top shows when the job is now.
2. Below are the days, with the start times that fit this job's length and address. The job itself never blocks its own day. Slide a day's times sideways to see more, and scroll for later days, to the end of the control app's scheduling window.
3. **Text customer,** in the bar at the bottom, is on: the customer is texted the change if they agreed to texts. Turn it off if you have already told them.
4. Tap a time, then **Move** in the bar, which shows the day and time you picked.

**Override,** for managers, takes any time that day: type it, and if it breaks a rule, the rules show with a box for the reason. The reason is logged with the job.

You go back to the screen you came from, with "Moved to Dec 29 – Tue, 8:30 AM." Only that job moves, even in a series. The price stays as booked, unless the customer's own pricing starts or ends between the two days.

## Reprice a job

Open the job, or its **Payment** screen, and tap **Reprice**.

- **Service, Condition and Add-ons:** tap what changed. Beside or below, **Was** and **Now** show the price, the total with tax and the time on site. **3: Custom** asks for your price for the whole job and the time **On site**, with the prices at conditions 1 and 2 above.
- **What was agreed keeps its price,** even if the pricebook has changed since. Only what you add or change is priced, at today's prices.
- **Each add-on you add** has a box with its standard price. Type over it to change it, or 0 for no charge. On a Full-size Van the box starts empty: type a price and pick a time.
- **A job with a custom price** keeps its price and time, and an added add-on goes on top.
- **Promotion** shows when one is on the job or could be. Tap one to add it, or **None** to take it off. An add-on you add gets the sale running today by itself, if it is on sale.
- **Price:** type over it to set your own, for a discount or extra work. The difference shows as one "On-site adjustment" line on the job, with the reason. Tapping another service, condition or add-on works the price out again.
- **Before tax or After tax:** pick **After tax** to type what the customer pays, such as 400. The total comes to exactly that. Switching converts the number shown. A job with no address has no tax yet, so there is no switch.
- **Reason:** Condition, Discount, or Other to type one. Condition picks itself when only the condition changed, and Discount when you pick a promotion. An add-on added or taken off at its standard price needs none. The job's **Log** keeps the reason, with what changed.
- **Text customer** shows when the services change. It starts off when only the condition or the promotion changed, and on otherwise. A new price alone never sends a text.
- **Paid ahead:** if the new total is less than what was paid, a line says how much becomes a tip. Refund it if it isn't one.

If the longer job runs into the next one, or past closing as the day's second job, the rules show with a box for a manager's reason, as when booking. An on-site adjustment already on the job stays when you change its services; type a price to replace it.

A completed job, or one not priced from the price book, such as an imported one, offers only the price and the reason. A canceled job offers neither.

## Change anything else

Open the job and tap **Edit**.

It is the booking form, with the vehicle and service at the top under **Change**.

- **Vehicle, address or notes,** picked from the same menus as when booking, or added new; the vehicle's class and size, the crew, or everything at once: change them and tap **Save**. A new date, time or address is checked against the scheduling rules, with the same alert and reason box as booking. A job listed after a scheduling settings change is marked rescheduled when you move it, here or with **Move**.
- **What the job is priced from** (service, class, size, condition, add-ons or crew): the Price box shows the new price, with what was agreed kept as on [Reprice](#reprice-a-job). Give a reason, such as "Larger vehicle than booked", unless you only added or took off an add-on at its standard price, and tap **Save**. Completed and canceled jobs keep their prices.
- **Texting the customer:** a new date, time, services or address texts the customer a change notice, if they agreed to texts. Tick **Don't text customer** first if you have already told them, or the change is only a correction. Notes and the vehicle never send a text.

## Mark it completed

On the day, tapping **Completed** marks the job completed ([running-a-job-day.md](running-a-job-day.md)). It is the only way to finish a job, because it records the time. If you forgot, tap it late and correct the time under **Times**. On a completed job, **Mark booked** undoes it and clears the Completed time.

Two hours after you mark it completed, the customer is texted a request for a Google review, if they agreed to texts. It goes once per job, and not at all if the customer was asked in the last 90 days; one that would fall at night waits until 10 AM. Marking the job booked again stops it.

**Ask for a review.** If a job went badly, or the customer shouldn't be asked, a manager turns off **Ask for a review** under the job's **Texts**, before or after it is completed. It saves at once. A request already queued is stopped. For a customer who already left a Google review, turn off **Request Google review** on the customer's page instead, so none of their jobs asks again; the job's switch is then grayed out.

## Preparation notes and scheduled texts

On **More, Texts**, in **Wording**, under **Preparation notes**, a manager writes what the reminder tells the customer to do before the visit: one note each for Full Detail (Monthly and Quarterly Maintenance use it too), Interior Only, Exterior Only and Paint Correction, and a general note for every other service. Tap a note, change it, tap **Preview** to see the whole reminder, then **Save**. Keep each note short: the screen refuses one that would make the reminder longer than two text parts. The starting notes are placeholders, marked until you replace them; replace them all before texts go live.

On **More, Texts**, in **Timing**, a manager can turn the reminder, the early reminder or the review request off with its switch, or tap its line to change the reminder time, the early reminder's days before the job and the lead time a job needs for one, how long after completing the review request goes, the time it waits until at night, and the days between two requests to one customer.

## Cancel a job

Only a manager can cancel a job. Open the booked job and tap **Cancel job**. A popup asks what happened:

- **Customer canceled** or **Dixie Detail canceled:** the job is marked canceled at once. It leaves every schedule view, and its time is free again for the website and for you. The job keeps its record: the job page and the customer's page say who canceled, when, who pressed the button, and how much notice was given, such as "2 days, 3 hours' notice". The customer's page lists it under **Canceled**, below their past jobs. A canceled job stays canceled; book a new job if it is back on.
- Either way the customer is texted a cancellation notice, if they agreed to texts; canceling a series visit with the ones after it sends one text for them all.
- **Created by mistake:** asks once more, "Remove for good? This can't be undone." **Remove for good** deletes the job with its lines, staff, flags and change history, as if it never existed. A job booked from a website request sends the request back to **Alerts**, a quote request with its price, to book again. A job with a payment recorded can't be removed; the message says so, and you can cancel it instead.
- **Keep the job** closes the popup without changing anything.

For a visit of a repeating series, the popup also asks **This visit only** or **This and later visits**; the button you tap applies to that choice. A series with no booked visits left stops repeating.

Jobs canceled before November 7, 2026, and canceled jobs from Baserow, show as "Canceled" with no detail.

## Record the final price

When the job came to a different amount on site, tap **Reprice**, type the price and pick the reason ([Reprice a job](#reprice-a-job)). One "On-site adjustment" line is added for the difference, so the lines still add up to the total. A new price replaces that line; typing the lines' own total removes it.
