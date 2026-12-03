---
title: The control app's UI guide
summary: The rules every control app screen follows - the five tabs, labels, one main button, lists, colors with words, date and time formats, touch targets and widths, and empty lists.
audience: [owner, staff, developer]
visibility: internal
status: current
updated: 2026-12-03
tags: [guides, control-app, ui, design]
related: [docs/reference/control-app.md, docs/decisions/0152-five-tabs-and-a-ui-guide.md, app/control/tabs.py, app/core/formats.py, app/control/templates/control/_head.html, app/control/templates/control/_nav_row.html, app/control/static/control/app.css, docs/guides/installing-the-control-app.md]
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

## Colors

A color always comes with a word, so the meaning never rests on the color alone.

| Color | Means | Example |
| --- | --- | --- |
| Green | Available or confirmed | "On", "Completed" |
| Yellow | Unconfirmed | "Unconfirmed" |
| Red | A problem | "Home base not set", "1 rate waiting for approval" |
| Gray | Unavailable or off | "Off", "Test", "Hidden", "Inactive" |
| Blue | An override | A vehicle's own class |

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
