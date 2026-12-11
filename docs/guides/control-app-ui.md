---
title: The control app's UI guide
summary: The rules every control app screen follows - the five tabs, labels, one main button, lists, form controls, colors with words, date and time formats, touch targets and widths, and empty lists.
audience: [owner, staff, developer]
visibility: internal
status: current
updated: 2026-12-10
tags: [guides, control-app, ui, design]
related: [docs/decisions/0168-current-and-previous-records-and-the-catalog-on-the-vehicle-screen.md, docs/decisions/0167-blocked-time-on-the-schedule.md, app/control/templates/control/_record_switch.html, app/control/static/control/places.js, docs/reference/control-app.md, docs/decisions/0152-five-tabs-and-a-ui-guide.md, docs/decisions/0157-shared-form-controls.md, app/control/vehicle_picker.py, app/control/templates/control/_vehicle_picker.html, app/control/tabs.py, app/core/formats.py, app/control/templates/control/_head.html, app/control/templates/control/_nav_row.html, app/control/static/control/app.css, docs/guides/installing-the-control-app.md]
---

# The control app's UI guide

Every control app screen follows these rules. A new or changed screen is checked against them before it's merged. The screens themselves are listed in [control-app.md](../reference/control-app.md).

## The tabs

Five tabs run along the bottom of a phone, or along the top on a wide screen. Each has a Material Symbols icon and a short label:

| Tab | Icon | Holds |
| --- | --- | --- |
| Schedule | calendar_month | The jobs, by day, week or month, each job, and Check availability |
| Customers | group | Finding a customer, and each customer's page |
| Price | sell | The quick price check, the vehicle catalog, gift cards and the pricebook |
| Alerts | notifications | The action items, in groups, and the lists they come from |
| Admin | settings | Every setting, grouped, and signing out |

The icons are served by the app from `control/icons/nav-icons.svg`. While any action item is open, **Alerts** is highlighted and shows a small red count: the total open, the same number the Alerts screen lists for that person. Otherwise it looks like the other tabs. The count is asked for again when the app comes back into view and every minute, so it changes without a reload.

## Labels

- Short, in sentence case and US English: "Jobs a day", not "Number Of Jobs Per Day".
- No "(optional)". A field that must be filled in says so when it isn't.
- No jargon: no setting names, decision numbers or file names on a screen staff use.
- Help text goes under the field, never inside it as placeholder text.

## Buttons

- One main button per screen, at the bottom, full width on a phone. It's red.
- Other actions are outlined buttons or links.
- A screen below a tab has a back arrow beside its title instead of a **Cancel** button.

## Lists

- Each row has a title, one summary line and a chevron. Tapping a row opens its detail.
- At most two levels below a tab, each with the back arrow and the screen title at the top. For example: Admin, then Texts, then one text's wording.
- An empty list says so in one plain line, such as "No rate is waiting for approval."
- **The one exception: action items on Alerts.** Each row has what it is, who and when, and, in place of the chevron, its one main button for the usual action (**Call**, **Price it**, **Review**, **Match** or **Done**), outlined. Tapping the rest of the row opens the full detail. The groups are collapsed while empty, and with nothing open the screen says "All clear." (decision 0156).

## Form controls

The same field works the same way on every screen (decision 0157):

- **Condition**, for the services that take one, on Check availability, the quick price check and the booking and job screens: preselected to 1, with no empty choice. The choices read "1: regular price", "2: 10% surcharge" and "3: price manually", the percentage from the pricebook.
- **Crew:** "1 person", "2 people", with the service's default crew preselected. There's no "default" choice. Picking another service on the booking screen preselects that service's default.
- **Phone numbers** format as you type, to (423) 555-0142, through `PhoneInput` in `app/control/forms.py` and the script in `app/control/static/control/app.js` (the same formatting as the website's booking form). A pasted number in any format is formatted too. The 10 digits are stored.
- **Year, make and model:** three dropdowns, year then make then model, each holding only what the one before allows, from the catalog the website uses. They're one partial, `control/_vehicle_picker.html`, used by the quick price check, Check availability, the Vehicle Catalog search and a customer's vehicle. A customer's vehicle the catalog doesn't have, such as one older than the catalog, is typed instead: **Not in the list? Type the year, make and model**. On a customer's vehicle the catalog then fills in the class and size, asking the website's size question when it needs one; only a manager can give the vehicle another class, with a note (decision 0168).
- **On and off switches:** a switch with its word beside it, built like the Open and Closed switch on Business hours, in `control/_record_switch.html`. A customer's address reads **Current** or **Previous**, a vehicle **Current** or **Retired**. On the customer page the switch saves the moment it is flipped and the section is drawn again, current records first and the others grayed out; on an edit screen it is part of the form. Never a checkbox for these (decision 0168).
- **Addresses** offer Google's suggestions under the street as it is typed (`control/places.js`, the website's code ported), when the control app's browser key is set. Otherwise one line says "Address suggestions are unavailable. Type the address." and the address is typed as before (decision 0168).
- **Picking a customer** for a booking looks like the Customers tab: the title, the label "Name or phone number" above a full-width search box, and **Add a customer** at the bottom.

## Colors

A color always comes with a word, so the meaning never rests on the color alone.

| Color | Means | Example |
| --- | --- | --- |
| Green | Available or confirmed | "On", "Completed" |
| Yellow | Unconfirmed | "Unconfirmed" |
| Red | A problem | "Home base not set", "1 rate waiting for approval" |
| Gray | Unavailable or off | "Off", "Test", "Hidden", "Inactive", "Time off", "Closed" |
| Blue | An override | A vehicle's own class |

## Blocked time on the schedule

Time Off and closed dates look the same in all five schedule views (decision 0167):

- **Gray, always with words:** the event's title, "Time off" or "Closed". Jobs keep their own colors.
- **Timed events** sit at their times, side by side with any job they overlap. **All-day events and closed dates** are bars: above the hours in Day, 3 Days and Week, first in the day's box in Month, and first under the date in Schedule, where the date also says "Closed".
- **Titles are for managers.** Anyone else sees "Time off", on every screen. A template that shows a broken rule's words passes them through the `rule_text` filter.
- **A tap opens the detail,** which is read-only: title, times, source and **Open in Google Calendar**, an outlined button. A closed date links to **Scheduling settings** instead.
- **A job that Time Off covers** says "Time Off clash" in red, or "Time Off clash, kept" in gray. In Week and Month on a phone there's room only for "!", and a screen reader still reads the words.
- **The out-of-date warning** is the first notice on the screen.

## Dates and times

Dates come first and are sized to the room. There's one formatter for each, in `app/core/formats.py`, used through the template filters of the same names:

| Filter | Gives | Where |
| --- | --- | --- |
| `long_date` | "Dec 19 – Saturday" | Where there's room |
| `short_date` | "Dec 19 – Sat" | Where there isn't, such as a list row |
| `short_when` | "Dec 19 – Sat, 8:00 AM" | A moment in a list |
| `clock` | "8:00 AM" | Any time of day |
| `short_clock` | "8 PM" | A range, such as quiet hours "8 PM–8 AM" |

A date outside the current year carries its year: "Dec 19, 2025 – Friday". Everything is in Eastern time.

**The one exception:** the start-time buttons on Check availability show the time without AM or PM ("8:00", "8:30"), from `button_clock` in `app/core/formats.py`, so a day's times fit side by side. Each button still tells a screen reader the full time ("8:00 AM"). Everywhere else, times read "8:00 AM" (decision 0154).

## Size and width

- Every touch target is at least 44 pixels, except the compact day buttons on Check availability: each start time and Override is only a little bigger than its text, all one height, with an invisible tap area at least 32 pixels tall and a small gap between buttons, so a thumb doesn't hit the next time (decision 0154).
- Each screen is designed for the Pixel's size first (412 by 915 CSS pixels), then laid out sensibly on a wide screen.
- On a wide screen, content is no wider than about 900 pixels.

## Screens that moved

The tabs replaced the six tabs of Phase 1 to 4 on 2026-12-03. Every old address still opens its screen:

- `/account/` opens **Admin**.
- `/settings/texts/templates/` opens **Admin, Texts** at the **Text wording** list.
- `/services/` opens **Admin, Staff** with its **Services** list.
- The "needs you" list moved from the Schedule screen to **Alerts**, and is called Alerts, each one an action item (decision 0156).
- `/open-times/` opens **Check availability**, the Schedule screen's bottom button (decision 0153).
- `/review/` opens **Alerts, Customer matches**, the review queue before (decision 0156).
