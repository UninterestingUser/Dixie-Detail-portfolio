---
id: 161
title: "Monthly Maintenance takes 75% of the Full Detail hours, and two people take 75% of the one-person time"
summary: "Monthly Maintenance takes 75% of the Full Detail hours (Quarterly 100%); two people take 75% of the one-person time (was 60%). No price changes. One pricebook draft; its review takes or keeps the new time per job."
date: 2026-12-04
area: crew
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-12-04
supersedes: [docs/decisions/0017-two-person-crew-time.md, docs/decisions/0012-maintenance-priced-from-full-detail.md, docs/decisions/0056-scheduling-rules-are-settings.md]
superseded_by: []
related: [docs/reference/pricing.md, docs/reference/pricebook-changes.md, docs/reference/scheduling-and-calendars.md, data/pricing-rules.yaml, data/price-matrix.csv, docs/guides/editing-the-pricebook.md, docs/guides/assigning-staff.md, app/pricebook/publishing.py, docs/decisions/0033-pricebook-versions-and-line-snapshots.md, docs/decisions/0058-service-times-exclude-setup-and-breakdown.md, docs/decisions/0083-applying-the-size-based-classes.md]
---

# 0161: Monthly Maintenance takes 75% of the Full Detail hours, and two people take 75% of the one-person time

**Status:** accepted · **Date:** 2026-12-04 · **Area:** crew

## Context

Two rules set service time from the start. Monthly Maintenance took the Full Detail hours for the same class and rows ([0012](0012-maintenance-priced-from-full-detail.md)), and a two-person crew took 60% of the one-person service time ([0017](0017-two-person-crew-time.md), restated in [0056](0056-scheduling-rules-are-settings.md)). The owner found both off in practice. A Monthly visit is lighter work than a Full Detail, and two people don't work at quite 60%. On 2026-12-04 the owner set new figures. No price changes.

## Decision

- **Monthly Maintenance takes 75% of the Full Detail one-person service hours** for the same class and rows. Its price stays 50% of Full Detail. **Quarterly Maintenance is unchanged:** 80% of the price and 100% of the hours.
  - The hours are a second percentage on the maintenance plan's derived price rule (`hours_percent`: Monthly 75, Quarterly 100), stored with each pricebook version like the price percentage. Every version published before this keeps 100% for both plans.
  - The percentage is exact, never rounded on its own. A Full-size three-row Monthly is 4.875 hours. Service time still rounds once, to 15 minutes, after add-ons and the crew factor. `data/price-matrix.csv` lists the 11 Monthly cells at 75% (2.25 to 4.875 hours). The price book check refuses a maintenance cell whose hours are not its percentage of the Full Detail hours, as it already did for prices. Matrix hours now hold three decimal places.
- **Two people take 75% of the one-person service time,** for every service. Setup and breakdown don't change: 30 + 30 minutes for one person, divided by the crew (15 + 15 for two). Rounding doesn't change.
  - The factor stays where it was, `two_person_time_factor` in each pricebook version's rules, seeded from `data/pricing-rules.yaml`. A published version never changes, so no migration rewrites it. The new value comes in the new draft, and every screen that works out time picks it up on the draft's effective date: quotes, booking, the availability check, Check Availability, the quick price check and the appointment page.
  - A crew change on a booked job now recalculates with the rules in effect on the job's date, not those of the version it was priced from. Its one-person hours are its services priced as booked under that version, so a Monthly visit booked before this change takes 75% of the Full Detail hours too. The price and lines don't change. A job priced by hand keeps its booked hours.
- **Both come as one pricebook draft,** made by `load_pricebook`, which now also compares the crew numbers and the maintenance percentages with the latest published version. The owner publishes it with an effective date in the normal flow ([pricebook-changes.md](../reference/pricebook-changes.md)).
- **One review covers both changes:** the publish review. It already listed booked jobs whose price changes. Now it also lists every booked, not-completed job on or after the effective date whose service time the draft changes. Each shows its booked and new service time and time on site. It also flags any scheduling rule the new time would break that the booked time didn't, such as running past closing on a two-job day or crowding the next job past the buffer, with every changed job assumed to take its new time.
  - For each such job the owner picks **Take new time** (the default) or **Keep booked time**. "Take new time for all" does every job at once. Taking the new time changes the job's service time, so its time on site, end and calendar event change. Setup and breakdown stay as booked.
  - The price choice is offered only where there is a price to decide. A job whose time alone changes keeps its price and its lines, the snapshot of what was booked ([0033](0033-pricebook-versions-and-line-snapshots.md)), whatever the owner picks for prices.
  - Every time choice is logged beside the price choice, with the old and new time on site, and listed on the version's page. Completed jobs never change. The scheduling settings change list ([0056](0056-scheduling-rules-are-settings.md)) is not used: these are pricebook rules, so they go through the pricebook's review.

## Alternatives considered

- **Store the Monthly hours as their own prices.** Rejected: [0012](0012-maintenance-priced-from-full-detail.md) keeps the plans as rules so a Full Detail change moves them. An hours percentage keeps that true for time.
- **Change the factor on the published version with a data migration.** Rejected: a published version never changes ([0033](0033-pricebook-versions-and-line-snapshots.md)), and jobs priced under it must keep pointing at the rules they were priced with.
- **Review the time changes on the scheduling settings change list.** Rejected: that list can only keep or reschedule a job, and the price and time changes would then need two reviews for one draft.

## Consequences

- With two people, Monthly Maintenance takes 2.25 to 4.25 hours on site (was 2.25 to 4.5). A two-row Medium Monthly ($125) is 3 hours of service and 4 on site for one person, 2.25 and 2.75 for two.
- Two-person Full Detail jobs get longer: a two-row Medium is 3 hours of service and 3.5 on site (was 2.5 and 3). One-person jobs other than Monthly Maintenance don't change, and neither does the full-day flag, which counts one-person time on site.
- Two Monthly visits still share a day under the same rules.
- This supersedes in part [0012](0012-maintenance-priced-from-full-detail.md) (the plans' hours; the price ratios stand), [0017](0017-two-person-crew-time.md) (the 60% factor; one or two people and 15-minute rounding stand) and [0056](0056-scheduling-rules-are-settings.md) (its "times 0.60"; the rest stands as [0158](0158-business-hours-booking-policies-and-two-jobs-a-day.md) left it).
