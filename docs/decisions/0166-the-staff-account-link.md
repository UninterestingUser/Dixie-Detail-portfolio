---
id: 166
title: "A staff record keeps its control app account until someone changes it, and managers are told when there is none"
summary: "An account linked to a staff record can't be deleted, staff records keep change history, and a job whose staff have no account notifies the managers, with the missing link on Alerts."
date: 2026-12-09
area: control-app
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-12-09
supersedes: [docs/decisions/0148-notification-settings-and-one-way-to-notify.md]
superseded_by: []
related: [app/staff/models.py, app/staff/accounts.py, app/staff/admin.py, app/notifications/notify.py, app/control/action_items.py, docs/reference/control-app.md, docs/guides/installing-the-control-app.md, docs/decisions/0050-change-history-simple-history.md]
---

# 0166: A staff record keeps its control app account until someone changes it, and managers are told when there is none

**Status:** accepted · **Date:** 2026-12-09 · **Area:** control-app

## Context

On launch day, 2026-12-07, the owner's staff record had no control app account, so its job notifications went to nobody. The owner recalls setting the account in the Django admin that day, after which a test booking sent a push. On 2026-12-09 the account was empty, and that day's notifications were logged as not sent with "Nobody assigned to the job has a control app account."

**What the production records show (2026-12-09).** Nothing in them shows the link being set on 2026-12-07 and then cleared:

- The staff record is the same one the earlier jobs are assigned to. It was not recreated.
- Only one account has ever been created, and it still exists. No account was deleted.
- The Django admin's log has no gaps. On 2026-12-07 it has a change to a customer and a change to an appointment, none to a staff record. The first change to a staff record's account is the one of 2026-12-09.

The Django admin logs every change it saves, so the change of 2026-12-07 was most likely never saved. A push after a test booking doesn't prove the link: a booking to call and confirm is also an action item, and those go to everyone with an account, linked to a staff record or not. The one other explanation is a restore of an older copy of the database, which `ops/restore.sh` refuses to do over existing data unless told to.

**What the code shows.** The import, the migrations at startup, the commands that load data files and the control app's Staff screens never write the account. Two paths in the Django admin could empty it without anyone meaning to. Neither is what happened here, and both are closed below:

- **Deleting the account** emptied the link without saving the staff record, and removed that account's entries from the Django admin's log.
- **Saving a staff page opened before the link was made** emptied it.

The staff record kept no change history, and nothing showed that the link was missing, so the gap was found only when notifications didn't come.

## Decision

- **Only an explicit change to the account field changes the link.** An account linked to a staff record can't be deleted: turn it off (untick **Active**), or clear the link first. A staff page in the Django admin remembers the account it was opened with, and leaves the link alone unless the person saving changed it. The delete button beside the field is gone.
- **Staff records keep change history**, with who made each change, or, outside the app, what did: "Baserow import", "manage.py createsuperuser". It outlives the account that made the change. It starts with each record as it was when this was deployed.
- **Managers are told when nobody on the job can be.** When nobody assigned to a job has an account, or nobody is assigned and the default staff member has none, the job's notifications go to every manager with that kind turned on. They start with whose job it is: "Assigned to Helper One: …". The log says "sent to managers" with the reason. Superusers count as managers, so an owner whose own record lost its account is still told.
- **A missing link shows.** **Admin → Staff** shows each person's account or "No control app account". **Alerts**, under **System**, lists the default staff member and anyone assigned to a job booked for today or later who has none.
- **Adding an account asks whose it is**, a staff member or none, in the Django admin and in `createsuperuser`.

## Consequences

- A helper who has no account on purpose is on **Alerts** while they are assigned to an upcoming job.
- A staff member's name can appear on a manager's lock screen. Customers' details there are unchanged.
- Entries in the Django admin's own log from before this are no longer on a staff record's **History** page, which now shows the change history. They are still in the database.

## Supersedes

[Decision 0148](0148-notification-settings-and-one-way-to-notify.md), in part: a job whose staff have no account notified nobody.
