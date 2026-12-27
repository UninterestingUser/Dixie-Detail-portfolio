---
title: Running a job day
summary: "How the day of a job works in the control app: the morning drive, the time-to-leave notification, On my way, Directions, Today, Arrived and Completed, correcting the times, and the time-on-site report."
audience: [owner, staff]
visibility: internal
status: current
updated: 2026-12-27
tags: [guides, jobs, alerts, on-my-way, arrival, control-app]
related: [docs/guides/taking-payments.md, docs/decisions/0141-the-day-of-a-job.md, docs/decisions/0062-arrival-and-departure-by-one-tap.md, docs/decisions/0023-time-to-leave-alert.md, docs/reference/scheduling-and-calendars.md, docs/reference/control-app.md, docs/reference/text-messages.md, docs/guides/installing-the-control-app.md, docs/guides/booking-a-job.md, docs/guides/assigning-staff.md]
---

# Running a job day

On the day of a job the control app tells you when to leave, texts the customer that you're on the way when you tap it, and records when you arrive and finish ([decision 0141](../decisions/0141-the-day-of-a-job.md), [decision 0178](../decisions/0178-today-and-completed.md)). Turn notifications on first, on the phone you take to jobs ([installing-the-control-app.md](installing-the-control-app.md#step-5-turn-on-notifications)), and leave **Today's job alerts** on. The alerts go to whoever is assigned to the job ([assigning-staff.md](assigning-staff.md)), or to the default staff member when nobody is.

## Today

The app opens on **Today**. The job at hand is at the top, with one time and one button for its next step:

| When | It shows | Button |
| --- | --- | --- |
| Before you arrive | **Leave by**, or **Starts** without a drive time | **Arrived** |
| After On my way | **Arrive**, and when the text went | **Arrived** |
| On site | **Done by**, and how long you've been there | **Completed** |
| Completed, not paid | **Balance** | **Take payment** |

- **Directions**, **Call**, **Text** and **On my way** are the small buttons above it. Text and On my way show only for a customer with a mobile number who agreed to texts. On my way is optional: the steps are Arrived, Completed and Paid.
- An unconfirmed job has **Call** and **Mark confirmed** first, on yellow. Only a manager marks it confirmed.
- A second job is under **Later today**, and takes the first one's place when that is completed. If the first still has a balance, it comes back once the second is done.
- Below are the first five alerts and the next three jobs. With no job today, the next one booked is at the top.
- Time Off or a closed day today is one gray line.
- A job left booked on an earlier day isn't here. Find it on **Schedule**.

To open on the schedule instead, go to **More** and, beside **Opens on**, tap **Schedule**. Each phone or computer keeps its own.

## Before you leave

At 6 AM the app measures each of today's drives again with the morning's traffic. Your first job's drive starts from your start point: the home base, or your own, which a manager sets on your staff page under **Drives start**. Each later job's drive starts from the job before it.

A drive that changed by more than 10 minutes says so on the job, such as "Drive 38 min from the previous job on Dec 3 at 6:00 AM, was 25 min." The **Drive to job** block on the Jobs calendar moves with it.

At the leave time, the drive plus 10 minutes before the arrival time, your phone shows **Time to leave**: "Leave by 7:25 for Sam's Full Detail at 8:00 (25 min)". The same time is on the job screen, beside the drive.

- **Directions** opens Google Maps with directions to the job's address.
- **On my way** texts the customer at once (below).

Tapping the notification itself opens the job.

## On my way

Tap **On my way** on the notification, on Today, or on the job screen under **On my way**. The customer gets "Dixie Detail: Kris is on the way and should arrive around 8:05.", with your first name and the time now plus the drive, rounded up to 5 minutes. A short notification confirms it, such as "On my way: texting Sam you'll arrive around 8:05 AM."

- It goes once per job. Tapped again on the notification, it says when it went. To send another (you were held up), tap **On my way** on Today, then **Send again**; or, on the job screen, open **On my way** there and tap **Send it again**. It gives a new time.
- It goes at any hour, since you tapped it, but only to a customer who agreed to texts, and only while texts are live. The job screen shows whether it was sent, or why not.
- To send "We're on the way" without a name, a manager turns off **Staff name** on **More, Texts**, in **Timing**.

## Arrived and Completed

At the arrival time your phone asks **Arrived?**; tap **Arrived**. At the expected end it asks **Completed?**; tap **Completed**. Or use the same button on Today or on the job screen, where the next step is always the main button.

- From the notification only the time is recorded.
- On Today and the job screen the phone may ask to use your location, once. If you allow it, the app keeps only how far you were from the job's address, such as "40 m from the address", never where you were. If you don't, only the time is recorded.
- **Completed** marks the job completed, which starts the two-hour wait before the review request, and opens the job's payment screen ([taking-payments.md](taking-payments.md)).
- Neither one texts the customer.
- If you're signed out, or Tailscale is off, a notification button opens the job instead; tap the button there.

## Changing the job when you get there

The vehicle is dirtier than described, or the customer wants the seats done too. Open the job and tap **Reprice**. What was agreed keeps its price; only what you change is priced.

1. **Dirtier than described:** tap **2: +10%**. **Was** and **Now** show the new price and time. Condition is already picked as the reason.
2. **An add-on:** tap it. Its box shows the standard price. Type over it to charge something else, or 0 for no charge; a price you type needs a reason, the standard one doesn't.
3. **Text customer** starts off for a new condition, since you're there with them, and on for anything else. Tap it to change it.
4. Tap **Save**. The job's **Log** says what changed.

- A job with a custom price keeps it, and the add-on goes on top.
- A longer job that would run into the next one, or past closing as the day's second job, shows the rule and asks a manager for a reason.
- If the customer paid ahead and the new total is less, a line says how much becomes a tip. Refund it if it isn't one ([taking-payments.md](taking-payments.md)).

## Correcting the times

**Completed** is the only way to finish a job, because it records the time ([decision 0179](../decisions/0179-the-job-and-payment-screens.md)). Forgot it? Tap it late, then correct the time. Forgot **Arrived** too? Open **Times** on the job and tap **Completed** there.

To correct a time, a manager opens the job, then **Times**, sets the times and taps **Save times**. Each change is listed under **Log**, with the time before and after, who and when. A time can also be cleared. Completed can't be before Arrived.

Completed the wrong job? Open it and tap **Mark booked**. Its Completed time is cleared, and **Completed** can finish it again.

## Checking the pricebook's hours

**More, Time on site** lists each job with both times recorded: its actual time on site against the estimate it was booked with (setup, service time for the crew and breakdown). It also averages them per service and vehicle class. A positive difference means jobs take longer than the pricebook says. Use it when deciding whether a service's hours, and so its price, need changing ([editing-the-pricebook.md](editing-the-pricebook.md)).
