---
title: System overview
summary: The parts of the Dixie Detail business system, how they connect, how data moves between them, and the principles every part follows.
audience: [owner, staff, developer]
visibility: internal
status: current
updated: 2026-12-14
tags: [architecture, overview]
related: [docs/decisions/0133-texting-through-quo.md, docs/architecture/server-and-stack.md, docs/architecture/network-and-access.md, docs/architecture/integrations.md, docs/overview/project-goals.md]
---

# System overview

One database feeds the website, the control app and every outside service. Customers only ever touch the website on Cloudflare. The production host sits behind an outbound tunnel, and every outside service connects through the core app, never straight to the database.

Phase 0 built the foundation: the server stack, private and public access, backups and monitoring. Phases 1 to 3 added the business screens, the vehicle data, scheduling, the calendars and the website. Parts not built yet are marked "planned" below.

```mermaid
flowchart TB
    customers["Customers<br/>any phone or computer"] --> website["Public website<br/>Astro on Cloudflare"]
    staff["Owner and staff<br/>Fedora desktops, Pixel"] -- "Tailscale<br/>private door" --> caddy
    website -- "Cloudflare Tunnel<br/>public door" --> caddy

    subgraph server["Production host, Docker stack 'dixie'"]
        caddy["Caddy<br/>reverse proxy"]
        core["Core app (Django)<br/>API, control app, scheduled jobs"]
        db[("PostgreSQL<br/>single source of truth")]
        caddy --> core
        core <--> db
    end

    core -. planned .-> stripe["Stripe"]
    core <--> quo["Quo texts"]
    core --> google["Google Workspace calendars<br/>and Maps Platform"]
    core --> govdata["EPA, NHTSA, Census,<br/>Tennessee Revenue"]
    db --> backups["Hourly backups to the backup host<br/>nightly to Backblaze B2"]
```

## Components

| Component | Choice | Why | Status |
| --- | --- | --- | --- |
| Database | PostgreSQL | One relational store for all business data. Free, mature, simple to back up | Running |
| Core app | Django (Python) | Logins, permissions, migrations and an admin screen for every table come built in | Running: the pricebook, pricing engine and control app (Phase 1) |
| Control app | Web app served by the core app | Runs in a browser on Fedora and installs to the Pixel's home screen; nothing to install per machine | Running (Phase 1) |
| Reverse proxy | Caddy | Gives the app two separate doors, one private and one public | Running |
| Private access | Tailscale, with `tailscale serve` | Already in use by the owner; the control app is never on the public internet | Running |
| Public access | Cloudflare Tunnel | Outbound-only connection: no open ports, no static IP | Running |
| Public website | Astro static site on Cloudflare's free plan | Plain HTML is fast and strong for search; the site stays up when the server is down | Running on a staging address (Phase 3); public at the Phase 5 launch |
| Scheduling | Built into the core app | Services, durations and availability live in the same database; replaces Setmore at the Phase 5 launch | Running (Phase 3) |
| Secrets | Bitwarden Secrets Manager | The owner's standard; nothing secret stored in plaintext | Running |
| Backups | pg_dump and restic: hourly to an append-only backup server on the backup host, nightly to Backblaze B2 (decision 0127) | The database is the business, and a dead production host must not take its backups with it | Running |
| Monitoring | Healthchecks.io | Emails the owner when backups, the vehicle data refresh or the calendar check stop, the tax rate check completes no comparison for two weeks, or the public path breaks | Running |

## How data moves

- **Prices and service descriptions** are published into the website when it is built. Publishing a pricebook change in the control app triggers a site rebuild, live within a few minutes.
- **The booking flow** reads live prices, quotes and open slots from the public API through the tunnel ([../reference/public-api.md](../reference/public-api.md)). The final price is always calculated on the server; the website only displays it.
- **If the server is unreachable,** the website and its prices still load, and the booking form switches to a "request a time" form that Cloudflare holds and delivers when the server returns.
- **Texts** go out through Quo's API from the calendar worker's outbox, and Quo's replies and delivery updates come back by webhook through the tunnel (decision 0133). Stripe reports payments the same way (decision 0144).
- **Calendars** receive one event per appointment from the core app, through a queue and a calendar worker; the Time Off calendar is read back every few minutes to block time (decision 0098).
- **GnuCash** receives a CSV export that the owner imports. Nothing writes to GnuCash directly.

## Principles every part follows

1. **PostgreSQL is the single source of truth.** The website, calendars and outside services are mirrors or consumers, never sources.
2. **Prices come only from the pricebook.** No price is ever hard-coded.
3. **The control app is private.** The public API serves the booking form and nothing else: services and prices, the vehicle lookup, addresses, quotes, open slots and bookings, plus quote requests with photos and replayed offline requests ([../reference/public-api.md](../reference/public-api.md)).
4. **Secrets live only in Bitwarden.** See [secrets.md](secrets.md).
5. **Card details never touch the server.** Stripe handles them.
6. **Texts go only to customers with the right recorded consent.** See [../reference/text-messages.md](../reference/text-messages.md).
7. **Linux-first.** Anything the owner runs locally works on Fedora.
