---
id: 176
title: "Control app V2.0: Today, Book, More, the bell and few words"
summary: "The tabs become Today, Schedule, Book, Customers and More, Alerts moves to a bell, main buttons are navy, wide screens get a sidebar, words have limits, and lengths of time never show decimals."
date: 2026-12-22
area: control-app
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-22
supersedes: []
superseded_by: []
related: [docs/guides/control-app-ui.md, docs/reference/control-app.md, docs/decisions/0152-five-tabs-and-a-ui-guide.md, docs/decisions/0153-check-availability.md, docs/decisions/0154-compact-day-buttons.md, docs/decisions/0155-the-price-tab.md, docs/decisions/0156-the-alerts-tab.md, docs/decisions/0157-shared-form-controls.md, app/control/tabs.py, app/control/tab_views.py, app/core/scheduling.py, tools/check_control_ui.py]
---

# 0176: Control app V2.0: Today, Book, More, the bell and few words

**Status:** accepted · **Date:** 2026-12-22 · **Area:** control-app

## Context

The five tabs of [decision 0152](0152-five-tabs-and-a-ui-guide.md) sorted the screens by what they hold, not by how often they are used. Booking, the most common task on a call, had no tab: it began at the bottom of Schedule, or in the price check on Price. Alerts took a tab that is often empty. Settings were split between Admin and Price. The main button was red, the same color as a problem. Screens explained themselves in paragraphs, and lengths of time read "7.5 hours". On a computer the app was the phone's layout, stretched.

The owner went through a design of every screen and approved it on 2026-12-22. It is being built in steps, each its own pull request; the first is the shell, More and the lengths of time.

## Decision

- **The tabs are Today, Schedule, Book, Customers and More.**
  - **Today** will open the app: the job at hand with its next step, the alerts, and what's next. It joins the bar when its screen is built. Until then there are four tabs and the app opens on Schedule.
  - **Book** opens Check availability. It will become one screen for a price and an open time, and the quick price check will move into it.
  - **More** replaces Admin and takes in what was on Price: Money, Pricing, Website, Messages, Business, Team and You. Each row is a name and its current value in a few words, red when it needs someone. **Find a setting** filters the rows by name and by keywords kept beside each row, so "quiet hours" finds Texts.
- **Alerts is a bell** in the top bar of every screen, with the count. The list, its groups and what goes on it are unchanged.
- **The top bar** holds the back arrow, the screen's title, the customer search and the bell. The title is no longer repeated in the page.
- **From 1000 pixels wide,** a sidebar replaces the tab bar. It also lists Alerts, Money and Pricing, and the content is up to 1,120 pixels wide.
- **Main buttons are navy.** Red means a problem, something that can't be undone, or the time now.
- **Word limits:** a title 2 words, a heading 3, a button 3, help 12. A longer explanation that still matters goes behind an "i", 30 words at most, or into the guides. Screens come under the limits as each is rebuilt.
- **Lengths of time show hours and minutes, never decimals:** "7 hours", "7 hours 30 min", "25 min", all from `format_minutes`. Hours that fall between minutes show the nearest one. Stored values don't change. The pricebook's own tables follow when they are rebuilt.
- **Nothing is lost.** `tools/check_control_ui.py` compares the templates with a list made from V1, and `tools/run-tests.sh` runs it on every pull request. It fails when an address, a form, a field, a button's value, an htmx call or a script hook is gone. Something dropped on purpose is listed in `tools/control-ui-baseline.json` with its reason.

V2.0 changes no rule, price, tax, permission, notification or text, and every old address still works.

**What it amends:**

| Decision | What changes | What stands |
| --- | --- | --- |
| [0152](0152-five-tabs-and-a-ui-guide.md) | The five tabs, the Admin tab, the badge on a tab, the 900-pixel width | One UI guide, the date formatters, old addresses, how the count refreshes |
| [0153](0153-check-availability.md) | Check availability is the Book tab too, not only Schedule's button | How it chooses the job, the days and Override |
| [0154](0154-compact-day-buttons.md) | Start-time buttons are 40 pixels high; a day's times will swipe sideways on a phone | Times without AM or PM, spoken in full |
| [0155](0155-the-price-tab.md) | There is no Price tab: its rows are under More, and the price check is there until Book has it | How the price check prices, and that it saves nothing |
| [0156](0156-the-alerts-tab.md) | Alerts is the bell, not a tab | The six groups, the rows, the buttons and the checks |
| [0157](0157-shared-form-controls.md) | Scheduling settings is titled Booking rules; the condition's words will be "1: Regular", "2: +10%" and "3: Custom", and short menus will be chips | One set of controls everywhere, and each default |

## Alternatives considered

- **Keep Alerts as a tab.** The bell is on every screen, the count shows just as well, and the tab goes to Book, which is used on every call.
- **Keep Price as a tab.** A price is nearly always asked for with a time, so the two belong on one screen. The pricebook and the catalog change rarely and sit under More.
- **A menu button on the phone in place of tabs.** Decision 0152 ruled it out, and still does: it hides the destinations a thumb reaches directly. The sidebar is only for wide screens, where it is always open.
- **Rebuild every screen in one pull request.** Too much to check at once. Each step can be undone by itself.

## Consequences

- Until its own step, a screen has the new shell and colors around its V1 layout and words.
- Two names changed on many screens, so the guides now say **More** for Admin and **Booking rules** for Scheduling settings. Older decisions and the phase runbooks keep the names of their day.
- The checker looks for each part across all the screens, so a part may move from one to another. It doesn't check that a control still works; the tests do.
