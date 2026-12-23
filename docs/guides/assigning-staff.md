---
title: Assigning staff and the services they may do
summary: How to set which services each staff member is authorized for, the default staff assigned to every new booking, and how to change a job's crew to one or two people, including someone in training.
audience: [owner, staff]
visibility: internal
status: current
updated: 2026-12-23
tags: [guides, staff, authorization, assignment, control-app]
related: [docs/decisions/0166-the-staff-account-link.md, docs/decisions/0107-default-staff-and-needs-you-for-decisions.md, docs/reference/control-app.md, docs/decisions/0061-staff-authorized-per-service.md, docs/decisions/0069-booking-staffing-and-publishing-in-the-control-app.md, docs/guides/booking-a-job.md, data/booking-rules.yaml]
---

# Assigning staff and the services they may do

Each staff member is authorized for the services they may perform. The control app uses that to offer the right people for each job ([decision 0061](../decisions/0061-staff-authorized-per-service.md)). Only a manager, today the owner, changes authorizations or assigns someone not yet authorized.

## Set who may do what

There are two ways to the same setting; use whichever is handier.

- **By person:** tap **Staff**, then the person. Each active service, add-ons included, has a switch. Turn it on to authorize them; it saves at once.
- **By service:** tap **More**, then **Staff**, then the service under **Services**. Each active staff member has a switch.

A manager is authorized for every service, including a service added later, so their switches are on and cannot be turned off. A new service starts with only managers authorized. Past services no longer on the price list do not appear. Each change records who made it and when.

Staff members are added in the Django admin, under **Staff members**, until a staff screen for that is built. Set **Control app account** there for anyone who signs in: their job notifications go to it. **More → Staff** shows each person's account, or "No control app account", and **Alerts** lists, as "No account", the default staff member and anyone assigned to an upcoming job without one ([decision 0166](../decisions/0166-the-staff-account-link.md)).

## Assign staff to a job

1. Open the job from the schedule and tap **Change** beside the crew, or open **Crew**. It lists every active staff member: qualified people first, then the rest, grayed out, with the services they are not authorized for.
2. Tick one or two people and tap **Save crew**.

- **Two people** are fine when together they are authorized for every service on the job; neither needs all of them. A helper who does interiors can join a Full Detail with the owner.
- **Someone not yet authorized**, for training: tick them and tap **Save crew**. A warning names the services no one on the crew is authorized for. Type the reason, such as "Training on carpet extraction", and tap **Assign anyway**. The reason is kept on that person's assignment and shown on the job. Only a manager sees **Assign anyway**.
- **A different crew size** than the job was booked with recalculates its service time and time on site with the rules in effect on the job's date: two people take 75% of the one-person service time and half the setup and breakdown. The price does not change. A warning appears if the job now overlaps another that day.
- To take everyone off a job, untick them all and tap **Save crew**.

## The default staff on every new booking

Every new booking, in the control app, on the website or from a website request, gets the default staff member at once, whoever else qualifies and whatever the crew size ([decision 0107](../decisions/0107-default-staff-and-needs-you-for-decisions.md)). The job says "Assigned Kris Grassman, the default staff." Change the crew on the job when someone else is going, and add the second person to a two-person job, such as Monthly Maintenance, there. Staffing never appears on **Alerts**.

The setting is **Default staff**, under **Staff** on **More → Booking rules**, set to Kris Grassman at launch. It was seeded from `staff_assignment.default_staff` in [data/booking-rules.yaml](../../data/booking-rules.yaml). Only a manager changes it.

A quote request is different: when you price it, **Crew** has a checkbox for each active staff member, with the default staff checked. The people you check are assigned when it's booked, and how many you check is the crew size ([handling-website-bookings.md](handling-website-bookings.md)).

## When there is no default staff

With the setting empty, or when the default staff member is inactive or not authorized for the job's services, a one-person job with exactly one qualified active staff member is assigned to that person. Any other job is left for you to assign from its page ("No staff assigned" shows in every schedule view). That rule is `staff_assignment.automatic_when_one_qualified` in [data/booking-rules.yaml](../../data/booking-rules.yaml), on at launch.
