---
title: Running a job day
summary: "How the day of a job works in the control app: the morning drive, the time-to-leave notification, On my way, Directions, Arrived and Departed, correcting the times, and the time-on-site report."
audience: [owner, staff]
visibility: internal
status: current
updated: 2026-12-02
tags: [guides, jobs, alerts, on-my-way, arrival, control-app]
related: [docs/guides/taking-payments.md, docs/decisions/0141-the-day-of-a-job.md, docs/decisions/0062-arrival-and-departure-by-one-tap.md, docs/decisions/0023-time-to-leave-alert.md, docs/reference/scheduling-and-calendars.md, docs/reference/control-app.md, docs/reference/text-messages.md, docs/guides/installing-the-control-app.md, docs/guides/booking-a-job.md, docs/guides/assigning-staff.md]
---

# Running a job day

On the day of a job the control app tells you when to leave, texts the customer that you're on the way when you tap it, and records when you arrive and leave ([decision 0141](../decisions/0141-the-day-of-a-job.md)). Turn notifications on first, on the phone you take to jobs ([installing-the-control-app.md](installing-the-control-app.md#step-5-turn-on-notifications)), and leave **Today's job alerts** ticked. The alerts go to whoever is assigned to the job ([assigning-staff.md](assigning-staff.md)), or to the default staff member when nobody is.

## Before you leave

At 6 AM the app measures each of today's drives again with the morning's traffic. Your first job's drive starts from your start point: the home base, or your own, which a manager sets on your staff page under **Where drives start**. Each later job's drive starts from the job before it.

A drive that changed by more than 10 minutes says so on the job, such as "Drive 38 min from the previous job on Dec 3 at 6:00 AM, was 25 min." The **Drive to job** block on the Jobs calendar moves with it.

At the leave time, the drive plus 10 minutes before the arrival time, your phone shows **Time to leave**: "Leave by 7:25 for Sam's Full Detail at 8:00 (25 min)". The same time is on the job screen under **Day of the job**, as **Leave by**.

- **Directions** opens Google Maps with directions to the job's address.
- **On my way** texts the customer at once (below).

Tapping the notification itself opens the job.

## On my way

Tap **On my way** on the notification, or on the job screen under **Day of the job**. The customer gets "Dixie Detail: Kris is on the way and should arrive around 8:05.", with your first name and the time now plus the drive, rounded up to 5 minutes. A short notification confirms it, such as "On my way: texting Sam you'll arrive around 8:05 AM."

- It goes once per job. Tapped again, it says when it went. To send another (you were held up), open **Send On my way again** on the job screen and tap **Yes, send it again**; it gives a new time.
- It goes at any hour, since you tapped it, but only to a customer who agreed to texts, and only while texts are live. The job screen shows whether it was sent, or why not.
- To send "We're on the way" without a name, a manager turns off **On my way gives the first name** on **Account, Texts**.

## Arrived and Departed

At the arrival time your phone asks **Arrived?**; tap **Arrived**. At the expected end it asks **Departed?**; tap **Departed**. Or use the same buttons on the job screen.

- From the notification only the time is recorded.
- On the job screen the phone may ask to use your location, once. If you allow it, the app keeps only how far you were from the job's address, such as "40 m from the address", never where you were. If you don't, only the time is recorded.
- **Departed** marks the job completed, which starts the two-hour wait before the review request, and opens the job's payment screen ([taking-payments.md](taking-payments.md)).
- Neither one texts the customer.
- If you're signed out, or Tailscale is off, a notification button opens the job instead; tap the button there.

## Correcting the times

Forgot to tap, or tapped late? A manager opens the job, then **Change Arrived or Departed**, sets the times and taps **Save times**. Each change is listed under **Changes to the times**, with the time before and after, who and when. A time can also be cleared. Departed can't be before Arrived.

## Checking the pricebook's hours

**Account, Time on site** lists each job with both times recorded: its actual time on site against the estimate it was booked with (setup, service time for the crew and breakdown). It also averages them per service and vehicle class. A positive difference means jobs take longer than the pricebook says. Use it when deciding whether a service's hours, and so its price, need changing ([editing-the-pricebook.md](editing-the-pricebook.md)).
