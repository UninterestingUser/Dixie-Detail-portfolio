---
id: 152
title: "Five tabs, a UI guide and the Admin tab"
summary: "The control app's six tabs become Schedule, Customers, Price, Alerts and Admin, with a red count on Alerts, and every screen follows one UI guide with one formatter for each date and time."
date: 2026-12-03
area: control-app
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-22
supersedes: []
superseded_by: []
related: [docs/guides/control-app-ui.md, docs/reference/control-app.md, app/control/tabs.py, app/control/tab_views.py, app/core/formats.py, app/control/test_tabs.py, docs/decisions/0046-control-app-django-htmx.md, docs/decisions/0107-default-staff-and-needs-you-for-decisions.md]
---

# 0152: Five tabs, a UI guide and the Admin tab

**Status:** superseded in part by [0176](0176-control-app-v2.md): the tabs are Today, Schedule, Book, Customers and More, with Alerts on a bell and a sidebar from 1000 pixels wide; the rest stands · **Date:** 2026-12-03 · **Area:** control-app

## Context

The control app grew one phase at a time. By the end of Phase 4 it had six tabs (Schedule, Customers, Staff, Pricebook, Catalog and Account). Account had become a long list of thirteen unrelated screens. The "needs you" list sat at the top of the Schedule screen, so action items pushed the day's jobs down, and nothing showed that something needed you from any other screen. Labels, buttons and date formats differed from screen to screen. The owner asked for a UI pass, starting with the tabs, a UI guide and the Admin tab.

## Decision

- **Five tabs:** Schedule, Customers, Price, Alerts and Admin, each with a Material Symbols icon served by the app.
  - Price holds the pricebook, the vehicle catalog and gift cards.
  - Alerts holds the "needs you" list, moved from the Schedule screen, and the screens its items open.
  - Admin replaces Account: every setting, grouped under Business, Customers and messages, Money, and People and security. Each row has a one-line summary of the setting's current state.
  - Staff moves under Admin, with the Services list on the same screen.
  - Price and Alerts link the existing screens until their own screens are built.
- **The Alerts badge:** while anything needs you, the Alerts tab is highlighted with a small red count. The app asks for the count again when it comes back into view and every minute, at `/alerts/count/`, which is never cached.
- **One UI guide,** [control-app-ui.md](../guides/control-app-ui.md), for every screen:
  - labels;
  - one main button, with a back arrow instead of Cancel;
  - list rows with a summary line and a chevron, at most two levels below a tab;
  - colors always with a word;
  - 44-pixel targets and content no wider than 900 pixels;
  - a plain line for every empty list.
- **One formatter for each date and time** in `app/core/formats.py`, date first: "Dec 19 – Saturday", "Dec 19 – Sat" and "8:00 AM".
- **Old addresses keep working.** `/account/`, the Text wording list and the Services list redirect to the screens that hold them now.

No setting changes what it does.

## Alternatives considered

- **Keep six tabs and tidy Account.** Account would still mix daily screens with rare settings, and nothing would signal open action items.
- **A side menu.** It hides the destinations behind a tap, where a phone's thumb reaches a bottom bar directly.
- **Keep "needs you" on the Schedule screen as well as Alerts.** Two places for one list, and the day's jobs still pushed down.

## Consequences

- Screens adopt the guide as they're touched. This pass covers the tabs, Admin and its screens, and the Customers tab. The Schedule, Price and Alerts screens follow in the next tasks, and so do Check availability (from Open times) and Customer matches (from the Review queue).
- Each count of the badge runs the "needs you" checks, about once a minute per open app. That is cheap at the business's size.
- Tests read the "needs you" list from Alerts instead of the Schedule screen.
- The Texts screen no longer marks the payment link and receipt texts "Not sent yet"; they are sent since decision 0144.
