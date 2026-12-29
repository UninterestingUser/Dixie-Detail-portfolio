---
id: 191
title: "An unlisted page for the job sign's QR code"
summary: "The QR code on the sign at a job opens /drive-by/, a phone-only page with the homepage's hero and vehicle picker. It is unlisted: no links, not in the sitemap, noindex. Its address never changes."
date: 2026-12-28
area: website
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-12-28
supersedes: []
superseded_by: []
tags: [website, seo, design, booking]
related: [site/src/pages/drive-by.astro, site/src/components/Hero.astro, site/src/components/HeroPicker.astro, site/src/lib/hero.js, site/src/layouts/Base.astro, data/site-pages.yaml, docs/reference/website-and-seo.md, docs/reference/booking-flow.md]
---

# 0191: An unlisted page for the job sign's QR code

**Status:** accepted · **Date:** 2026-12-28 · **Area:** website

## Context

The owner puts a sign with a QR code at the street during a job. Someone passing has the car in view and a phone in hand; the homepage doesn't speak to that moment.

## Decision

`/drive-by/` opens with the homepage's hero, headed "We're busy restoring the showroom shine on this car", and the vehicle picker, which hands the vehicle to `/book/`.

- **It is made for phones only.** The picker and its button fit the first screen from 360 x 616 up.
- **It is unlisted.** Nothing links to it, it isn't in the sitemap, and it carries `noindex`. It isn't in `robots.txt` either: search engines must be able to read the page to see its `noindex`.
- **It shares the homepage's components,** so a change there reaches it.

## Alternatives considered

- **Point the code at the homepage.** It says nothing about the car they just passed.
- **Point it straight at `/book/`.** There is no introduction to who we are.
- **Let search index it.** It would compete with the homepage for the same words.

## Consequences

- The address can't change, or be redirected, while signs carry it.
- The site measures no visits, so nothing records that a booking came from the sign.
