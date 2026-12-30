---
title: The control app's UI guide
summary: The rules every control app screen follows in V2.0 - Today and the tabs, where things live, few words, one main button, parts and folds, form controls, colors with words, dates, touch targets and wide screens.
audience: [owner, staff, developer]
visibility: internal
status: current
updated: 2026-12-30
tags: [guides, control-app, ui, design]
related: [docs/decisions/0186-quoted-not-booked-and-a-customers-own-alerts.md, docs/decisions/0184-one-service-at-a-time-and-a-vehicle-in-folds.md, docs/reference/control-app.md, docs/decisions/0176-control-app-v2.md, docs/decisions/0152-five-tabs-and-a-ui-guide.md, docs/decisions/0157-shared-form-controls.md, docs/decisions/0167-blocked-time-on-the-schedule.md, docs/decisions/0168-current-and-previous-records-and-the-catalog-on-the-vehicle-screen.md, app/control/tabs.py, app/core/formats.py, app/control/static/control/app.css, tools/check_control_ui.py]
---

# The control app's UI guide

Every control app screen follows these rules. The screens are listed in [control-app.md](../reference/control-app.md).

This is version 2.0 ([decision 0176](../decisions/0176-control-app-v2.md), [decision 0185](../decisions/0185-version-2-0-and-its-checks.md)). **More**, under **You**, shows the version; change it there with the next one.

## Where things live

| Place | Holds |
| --- | --- |
| Today | The job at hand with its next step, alerts, and what's next |
| Schedule | Five views of the jobs, and each job: Move, Reprice, Edit, Payment |
| Book | One screen for a price and an open time, then the booking |
| Customers | Finding a customer, and each customer |
| More | Money, Pricing, Website, Messages, Business, Team, You |

The bell opens **Alerts** from every screen, with its count. On a wide screen the tabs become a sidebar that also lists Alerts, Money and Pricing.

A new screen goes under the group a person would look in, not the phase that built it. At most two levels below a tab.

What's done often gets its own short screen, not a trip through a long form: **Move** shows open times, **Reprice** shows was and now.

Every screen is three taps from Today at most. `app/control/test_three_taps.py` follows the links and names any that is further, or that no link reaches. The two that take four are listed there with the reason.

## Words

- As few as possible. Title 2 words, heading 3, button 3, help 12, behind an "i" 30. `tools/check_control_ui.py --words` checks the templates, and `tools/run-tests.sh` runs it; a fold's value isn't counted in its heading.
- Form labels, help set on a form, alert titles and the messages after a save aren't counted. Hold them to the same limits by eye: a label is 3 words, a message 12.
- Say "Managers only" once on a screen. Leave out what the screen already shows, and "All times are Eastern".
- Sentence case, US English, no setting names, decision numbers or "(optional)".
- A button says what it does: "Record payment", "Save price". The message after it uses the same word: "Recorded."
- A price someone sets is "Custom", not "by hand". Finishing a job is "Completed", not "Departed".
- A status says what happened: a saved price is "Quoted", not "Price sent". When a stored label is wrong, show another through a map (`request_status`).
- What still needs explaining goes behind the "i" beside its heading, 30 words at most.
- A list with nothing in it says so in a word or two: "None", "All clear."

## Parts of a screen

- **Top bar:** back arrow below a tab, the title, search, the bell.
- **One main button,** in the bar above the tabs on a phone. Navy. Anything else is outlined or a link.
- **What goes with the main button** sits in its bar, on a row of its own above it: Text customer on Move.
- **Parts:** a screen with a lot on it splits into two to four parts under its title. All of them are on the page; one shows at a time on a phone, all at once on a wide screen.
  Each part has an address (`#price`), and a link to anything inside one opens it. `data-parts`, `data-part` and `data-shows-part` in `app.js` do this; without the script every part shows, in order.
- **The day of a job** has three steps: Arrived, Completed, Paid. On my way is an optional text, never a step. Completed is the only way to finish a job, because it records the time.
- **The next step** of a job is one function, `next_step`, with `_step_button.html` and `_rail.html`, on Today and on the job alike.
- **Folds:** what's rarely changed folds into one line that says its current value. A fold with an error is open.
- **Settings:** a line or a fold a group, all in one form with one Save (`_fold_summary.html`), and each setting a line with a few words under its name (`_setting.html`). The words go on the form, not in the model's `help_text`. A fold with a mistake says "Check this" and is open; one with a change says "Not saved yet" (`data-fold-value`).
  A form that has to sit among them gives its controls a `form` attribute, as Closed days does. The "i" is `_info.html`.
- **Rows:** a list of settings is one line each: name, value, arrow. A list of things is a title and one summary line.
- **Facts** use an icon in place of a label.
- **Notices** above a screen are one line each; a tap opens the rest.
- **An alert** is one row, `_alert_row.html`, on Alerts, Today and the customer it is about, all from `action_items.items`. A new kind says which customer it is about (`customer_id`).
- **A form that is saved** closes to a card of what it says, with a button that opens it again, filled in (a quote request's price).
- **Long lists** load more as they scroll, and say when they end.
- **Customers in a list** show their city in gray after the name.

## Form controls

- **Chips** for up to about seven choices (service, condition, crew, payment method); a menu for more. Three short ones share a line in equal parts (`thirds`, Reprice's reasons), with the box for Other under them only while it is picked.
- **Condition** reads "1: Regular", "2: +10%", "3: Custom" and starts at 1. **Crew** starts at the service's default.
- **Start times:** up to three fit the row. More swipe sideways on a phone, with Override in place, and wrap on a wide screen. One partial, `_open_days.html`, lists them on Price & book, Move and a quote request. Where a tap picks a time rather than opening the booking, `_pick_day.html` holds them, and a pinned bar shows the time with the button.
- **A price** has one field, with Before tax and After tax beside it when the job has an address.
- **An add-on being added to a job** has its price in a box, filled in, with a time menu beside it when it has no standard price (`_add_on_prices.html`, on Reprice and Edit).
- **Chips that pick one of many tables** (`pick-one`, on the pricebook) hide the others at every width. The tables stay in the one form, so a save sends them all, and a chip whose table holds a mistake is red.
- **Service chips** use the short names in `app/control/service_names.py`, to show only.
- **A customer's name** is followed by their city in gray wherever customers are listed: "Tom Hollis, Cleveland".
- **Settings** each have a description of a few words under the name.
- **Phone numbers** format as you type; the 10 digits are stored.
- **Year, make and model** are three menus from the catalog. A vehicle it lacks is typed.
- **A customer's vehicle or address** for a job is a menu of their current ones, starting on the one with the most completed jobs, with "Add new vehicle" or "Add new address" under it (`choices.py`, `_own_records.html`). A new one is marked "New" and saved with the job.
- **Switches** save at once on a customer's record, and with the form in settings. One that is off says so in its summary line ("Previous", "Retired", "Closed").
- **Addresses** offer Google's suggestions as you type. Picking one fills the city, state and ZIP, and shows the county and tax rate. Any form with `data-places` gets them from `places.js`. When Google is down, the address is typed in full.
- The label sits above its field. Help goes under it, never inside it. A search box is the exception: its hint is inside, and its label is read by screen readers.

## Colors

A color always comes with a word.

| Color | Means |
| --- | --- |
| Navy | What you can tap; the job at hand |
| Red | A problem, something that can't be undone, the time now |
| Green | Open, confirmed, done |
| Yellow | Unconfirmed |
| Gray | Closed, off, unavailable |
| Blue | An override |

## Blocked time on the schedule

- Time Off and closed dates are gray, with words, in every view. Timed ones sit beside the jobs; all-day ones are bars.
- Titles are for managers. Anyone else sees "Time off". Broken rules' words go through the `rule_text` filter.
- A tap opens the read-only detail.
- A job that Time Off covers says "Time Off clash" in red, or "kept" in gray; "!" where a phone has no room.

## Dates and times

One formatter each, in `app/core/formats.py`: `long_date` "Dec 22 – Tuesday", `short_date` "Dec 22 – Tue", `short_when` "Dec 22 – Tue, 8:00 AM", `clock` "8:00 AM", `short_clock` "8 PM". A date in another year carries it. A list of open days leaves the year out (`list_date`), so the times fit beside it. Start-time buttons leave out AM and PM (`button_clock`), and screen readers hear the full time; so does the end under a job's start in a list, "to 1:00". A job's two times together are "8:00 AM–1:00 PM" or "8:00–11:00 AM" (`time_span`). So do business hours: "8:00–6:00 · latest start 9:00".

A length of time shows minutes, never decimals: "7 hours", "7 hours 30 min", "25 min" (`format_minutes`). A clock still running is "4 h 12 min" (`format_running`), and a table or menu of hours "6:30" (`table_hours`). A box for hours takes "6:30" or "6.5". Pricebook prices are whole dollars, with cents only when a price has them (`dollars`); job and payment screens show cents.

## Size

- Touch targets are at least 44 px. Start-time buttons are 40, with a larger invisible area.
- Text is at least 12 px; contrast at least 4.5 to 1.
- Each screen is made for 412 by 915 first. From 1000 px: sidebar, two columns, content up to 1,120 px.

## Old addresses

Every address since Phase 1 still opens its screen. Add a redirect when one moves; never delete one.

`tools/check_control_ui.py` also compares every screen with a list of the forms, fields, buttons and hooks it had before version 2.0, and fails when one is gone. To drop one on purpose, add it to `retired` in `tools/control-ui-baseline.json` with the reason.
