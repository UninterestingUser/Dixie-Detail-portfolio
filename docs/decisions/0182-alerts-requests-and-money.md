---
id: 182
title: "Alerts with only what is open, one request screen, one difference a card, and the money screens"
summary: "Alerts shows only groups with something in them, under shorter titles; the keys don't change. The three kinds of request share one screen. A match is one difference a card, and moving a booking asks once more."
date: 2026-12-23
area: control-app
status: accepted
audience: [owner, staff, developer]
visibility: internal
updated: 2026-12-23
supersedes: []
superseded_by: []
related: [docs/decisions/0176-control-app-v2.md, docs/decisions/0099-quote-requests-with-photos.md, docs/decisions/0101-website-bookings-in-the-control-app.md, docs/decisions/0140-push-notifications-in-the-control-app.md, docs/decisions/0156-the-alerts-tab.md, docs/decisions/0174-customer-contacts-in-quo.md, docs/reference/control-app.md, docs/guides/handling-website-bookings.md, app/control/action_items.py, app/control/request_view.py]
---

# 0182: Alerts with only what is open, one request screen, one difference a card, and the money screens

**Status:** superseded in part by [0186](0186-quoted-not-booked-and-a-customers-own-alerts.md): a quote request's price is a card once saved, and it is booked from its open days; the rest stands · **Date:** 2026-12-23 · **Area:** control-app

## Context

Alerts showed six groups, most of them empty, under titles as long as "No payment updates from Stripe". The three kinds of website request had three screens with the same facts in different places. A customer match offered moving the whole booking to someone else beside every difference, one tap away.

## Decision

- **Alerts** shows a group only when something is in it, and "All clear." when nothing is. The lists below it say how many each holds.
- **Titles are three words or fewer,** such as "Replied STOP", "Sync failing" and "Stripe silent". The key that says whether an item was announced doesn't change, so a deploy announces nothing twice. A push has the new title.
- **One request screen** for quote, offline and booking requests: who, vehicle, service, place, notes and photos; then **Price,** **Book** and **Decline.** Decline asks for its reason in a popup.
- **Under the buttons:** "The customer isn't contacted automatically." While Book is offered to a customer who agreed to texts, the line adds that only Book texts them, a confirmation, because booking a request queues the same confirmation as any booking.
- **A match is one difference a card,** what was booked beside what is on record, each choice a button. Quo matches are the same.
- **Move to a new customer** is for the whole booking, so it is offered once, below the cards, and asks once more.
- **Money:** what is owed is on top of Unpaid; whether payments are live and when Stripe was last heard from is on top of Stripe payments; Outstanding is on top of Gift cards; Sales tax starts with the rates to approve.

**What it amends:**

| Decision | What changes | What stands |
| --- | --- | --- |
| [0101](0101-website-bookings-in-the-control-app.md) | The buttons' words; moving a booking is asked once for the booking, twice before it happens | What each choice does and its log |
| [0156](0156-the-alerts-tab.md) | Empty groups aren't shown; no count on each group; the titles; Customer matches is called Matches | The groups and their order, one item a job, the badge, how items clear |
| [0174](0174-customer-contacts-in-quo.md) | "Create a separate contact" is **Keep separate**; "Quo shows this one" is **Show this one** until it is chosen | The choices, who decides, and what is stored |

## Alternatives considered

- **Only "The customer isn't contacted automatically."** On its own it is wrong for Book, which texts a customer who agreed to texts.

## Consequences

- A notification sent before the change keeps its old title.
- The log's names for the choices don't change, so older entries read as they did.
