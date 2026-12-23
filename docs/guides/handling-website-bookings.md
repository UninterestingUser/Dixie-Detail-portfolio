---
title: Handling website bookings
summary: How to work through Alerts - jobs to confirm, requests, customer texts, customer matches, payments and system problems - and try it with test records.
audience: [owner, staff]
visibility: internal
status: current
updated: 2026-12-23
tags: [guides, booking, website, matching, requests, control-app]
related: [docs/decisions/0171-customer-pricing-rules.md, docs/decisions/0140-push-notifications-in-the-control-app.md, docs/decisions/0136-the-reminder-and-the-review-request.md, docs/decisions/0133-texting-through-quo.md, docs/reference/text-messages.md, docs/decisions/0112-confirming-bookings-from-new-customers.md, docs/decisions/0113-one-answer-for-a-booking-that-becomes-a-request.md, docs/decisions/0107-default-staff-and-needs-you-for-decisions.md, docs/decisions/0105-the-website-on-cloudflare-pages.md, docs/decisions/0103-service-levels-for-interior-work-and-level-3-by-quote.md, docs/reference/control-app.md, docs/reference/returning-customers.md, docs/reference/public-api.md, docs/decisions/0101-website-bookings-in-the-control-app.md, docs/decisions/0099-quote-requests-with-photos.md, docs/guides/assigning-staff.md, docs/guides/booking-a-job.md]
---

# Handling website bookings

Website bookings land in the control app on their own. They are matched to returning customers by mobile number, put on the Jobs calendar, and given to the default staff, Kris Grassman at launch ([assigning-staff.md](assigning-staff.md#the-default-staff-on-every-new-booking)). Only what needs a decision is on **Alerts**, each one an action item, in groups: **Confirm**, **Requests**, **Messages**, **Matches**, **Payments** and **System**, the most urgent first ([decision 0156](../decisions/0156-the-alerts-tab.md)). A group with nothing in it isn't shown. While anything is open, the bell shows a small red count; with nothing open the screen says "All clear." Each item is one row, with what it is, the customer's first name and when, and one button for the usual action: **Call**, **Price it**, **Book**, **Review**, **Match** or **Done**. Tap the row itself for the full detail. An item goes away by itself once it's handled, wherever you handle it. The same items show on the customer's own screen, under the top card. One job has at most one item: when several things need a decision on it, its row says what else ("also time off conflict").

## A new booking is not an action item

A new website booking needs no decision, so it isn't listed, and neither is assigning staff. A push notification announces it to whoever is assigned to it, "New appointment" or "New appointment, unconfirmed", if they have turned notifications on ([installing-the-control-app.md](installing-the-control-app.md#step-5-turn-on-notifications)); the Jobs calendar event on your phone is a notice too. The exception is a new customer who didn't agree to texts: that booking needs a call (below).

## Confirming a new customer's booking

A booking from someone who has never had a completed job holds its time but isn't confirmed yet ([decision 0112](../decisions/0112-confirming-bookings-from-new-customers.md)). It is yellow in every schedule view, on its page and on the Jobs calendar, with the reason:

- **Waiting for a text reply.** The customer ticked the text box, so they were texted to reply YES, and a YES confirms the job by itself and sends them the booking confirmation. If the text can't be sent or delivered, which is always the case while texts are off or in test mode, the job moves to **Call to confirm** at once. Any other reply shows on **Alerts**, under **Messages**, as **Customer replied** (with **SMS text notifications** on): tap it to read it, answer it in the Quo app, then tap **Done**. Within 48 hours of the job, a job still waiting for its reply shows under **Confirm** as **Unconfirmed**, with **Call**. If the job is still unconfirmed the evening before, the reminder asks again ("Reply YES to confirm."), and a YES confirms it the same way.
- **Call to confirm.** They didn't tick the box. The booking is on **Alerts**, under **Confirm**, at once as **Call to confirm**, with **Call**. Tap the row to open the job, which also has **Text** (only if they agreed to texts some other time) and **Mark confirmed**.

Call, confirm the day, then tap **Mark confirmed**, with a note if it helps, such as "Confirmed by phone". It turns the normal color everywhere, the Jobs calendar included. Only a manager can mark a job confirmed. If they don't want it after all, cancel it as usual ([booking-a-job.md](booking-a-job.md)).

The "to settle" line at the top of the Schedule screen opens the unconfirmed jobs that start within 48 hours, each with **Call**, **Text** and **Mark confirmed**, so none is missed the day before. The 48 hours, and the caps below, are on **More → Booking rules**, in **New customers**.

**The caps.** One new number can hold one unconfirmed booking, and five new customers can be waiting at once. Past either, the website doesn't book: it takes the booking as a request, which arrives as a **Booking request** (below), and tells the customer you'll confirm by text or call. A booking for a number that already has a job that day gets the same answer. The website never tells the customer which reason it was; the request's screen tells you.

## Customer matches: differences from the record

A returning customer's booking goes on their record even when the name, address or vehicle differs. It shows on **Alerts**, under **Matches**; **Review** opens the differences, one a card, with what was booked beside what is on record. The job keeps the address and vehicle as booked whatever you choose, so its price, tax and drive time never change. For each difference, tap one:

- **Change the record,** or **Replace the address** or **vehicle.** The new name replaces the old one. A new address becomes the customer's address, and the old one is marked Previous. A new vehicle replaces the vehicle you pick, which is marked Retired.
- **Keep the record.** Nothing on the record changes; the booked address or vehicle stays on this job only.
- **Add an address,** **a vehicle** or **a second contact.** A second address, another vehicle, or the booked name as a second contact, so the next booking under it matches without a difference.

**Make new customer,** below the cards, is for when someone else shares the phone number, such as a family member. It asks once more, then settles every difference at once: the job, with the address, vehicle and text consent answers the booking gave, goes to a new customer with the name it gave.

**Which vehicle?** means the customer has two vehicles with the same make, model and year, and the color they typed didn't pick one. Pick the vehicle it was, then tap **Save the color**, which saves the color they gave on that vehicle so it picks itself next time, or **Keep the record**. If it was really a third vehicle, tap **Add a vehicle**.

**Customer pricing.** When the customer has their own pricing ([finding-a-customer.md](finding-a-customer.md#customer-pricing)) and the booking had a difference, the job keeps the website price for now. Once every difference is settled, the match screen and **Alerts** offer **Apply customer pricing**, which re-prices the job with the customer's rules, or **Keep website price.** Neither texts the customer. A booking with no difference gets the customer's price at once, and its confirmation text carries it; the job page shows "Website price $165.00; customer pricing applied." ([returning-customers.md](../reference/returning-customers.md#customer-pricing-on-a-website-booking)).

Every choice is logged with your name and the time. **More → Matches** lists every booking with a difference still open. It was the review queue; its old address still opens it.

## The request screens

Quote requests, offline requests and booking requests share one screen ([decision 0182](../decisions/0182-alerts-requests-and-money.md)): who it is with **Call** and **Text**, the vehicle, the service, the place, their notes and the photos; then the price, and **Book** once there is one. **Decline** is a manager's, and asks for the reason. Saving a price or declining sends the customer nothing: tell them yourself. Booking queues the usual booking confirmation when they agreed to texts.

## Quote requests

A quote request is a job the website can't price: a full-size van, or a Full Detail or Interior Only at condition Level 3. The screen shows the vehicle, the service wanted with any condition level and add-ons, what the customer says is needed, their photos (tap one to see it full size), the address with the drive from home and its tax rate, their "Preferred days", and their number.

1. **Price it** (managers), in the **Price** section: pick the **Service** and **Vehicle class**, then enter the **Price** before tax, pick the time **On site** in hours and minutes (0:30 to 12:00, in 15-minute steps, setup and breakdown included), and tick the **Crew**: one or two people, the default staff ticked to start. The people ticked are assigned when it's booked, and how many you tick is the crew size; at least one of them must be authorized for the service. For a Level 3 request the price covers the whole job, add-ons included; above the form are the pricebook's prices at the other conditions, such as "1: Regular" and "2: +10%", each with its time on site. A full-size van has none. **Save price** makes a quote with the sales tax added; it keeps the request's condition level and add-ons when you price the service the customer asked for. That quote is the price the job is booked at. The form closes to a card with the price, the total with tax, the time and the crew. **Change price** opens it again, filled in; saving makes a new quote.
2. **Send them the price,** by text or call; no automated text sends it. **Text** opens your messages with the price filled in, starting "Dixie Detail:". It appears only when the customer agreed to appointment texts; otherwise call.
3. **Book it** when the customer picks a day. **Book** lists the days with the start times that fit this quote at their address; scroll for later days. Tap a time, then **Book** in the bar at the bottom. For any other time, a manager taps **Override** on the day, types the time, and gives a reason if it breaks a rule. If someone else took the time meanwhile, the screen says so and shows the days again. The job shows the description and photos, so whoever does it sees them.
4. Or **Decline** it with a reason, and tell the customer yourself. Photos are deleted 90 days after the request is declined, or its job is done or canceled.

Until you book or decline it, a priced request stays on **Alerts** as **Quoted, not booked**, with the price and when you saved it. **Book** opens it at its days. It never sends you a notification, since you just saved the price.

If you booked the job by mistake, remove it with **Cancel job → Created by mistake**: the request comes back to **Alerts** as **Quoted, not booked**, with its price, description and photos, ready to book again. Canceling the job (customer or Dixie Detail) closes the request.

## Offline requests

An offline request was sent while the server was down, or while Google's address suggestions were, or once the day's website address lookups ran out, so nothing is booked. Every one is kept, even when part of it couldn't be read, such as a phone number with missing digits: the screen lists what to check, and **As sent** shows exactly what the customer sent, so you can call or text them ([decision 0114](../decisions/0114-offline-requests-kept-whatever-they-hold.md)). A request with a number that couldn't be read isn't matched to a returning customer and has no text consent. When the customer typed the address, the screen says it wasn't checked: check it with them before booking. The screen shows today's price beside the price the customer saw, and says when they differ. Type the date and time, which start at the time the customer wanted, and tap **Book**. The job is priced for that day. Tick **Honor shown price** to book it at their price instead. Or decline it with a reason.

## Booking requests

A booking request is a website booking taken as a request instead of a job ([decision 0113](../decisions/0113-one-answer-for-a-booking-that-becomes-a-request.md)). The screen says why: **Another job that day**, when a returning customer books a second vehicle, such as a second motorcycle, on a day they already have a job; or **Past the limit on unconfirmed bookings**, when a new number is past one of the caps above. The customer was told only that you'll confirm by text or call. The time isn't held, so call or text them soon. **Book** books it at the price they were shown, at the time they picked or another. Or decline it with a reason, and let them know.

## Time Off, calendar sync and sales tax

**Time Off conflict** opens the calendar notes on Schedule: keep, reschedule or cancel the job. **Sync failing** is a job the app has failed to put on the Jobs calendar three times in a row; it keeps trying, and the job opens so you can check it. The fix is in [troubleshooting.md](../operations/troubleshooting.md#a-job-shows-sync-failing-on-alerts). **New tax rate** opens **Sales tax**, to approve the rate with its date or reject it.

## Try it with test records

On the server, the smoke test can leave test records for you to practice on ([public-api.md](../reference/public-api.md#test-records)):

```
cd /srv/dixie-detail
docker compose run --rm --no-deps -T app python manage.py api_smoke_test --scenario returning --keep
docker compose run --rm --no-deps -T app python manage.py api_smoke_test --scenario quote --keep
```

The first makes a test customer, "Smoke Test", with two identical RAV4s, and books three jobs: one with a new address, one with no color, one with a color that matches neither. The second sends a full-size van quote request with two photos. Each shows a "Test" badge. Try the actions, then remove everything with:

```
docker compose run --rm --no-deps -T app python manage.py delete_test_records
```
