---
id: 160
title: "Launch readiness: one indexable address, old addresses redirected, a quiet final import and consent by phone"
summary: "Only dixiedetail.com is indexable (a Pages middleware keeps other hosts noindex, www redirects); old WordPress addresses redirect; LAUNCH_DATE; a quiet final import; phone consent; a launch check."
date: 2026-12-04
area: website
status: superseded
audience: [owner, developer]
visibility: internal
updated: 2026-12-08
supersedes: []
superseded_by: [docs/decisions/0165-how-each-customer-agreed-to-texts.md]
related: [docs/operations/launch.md, ops/launch-check.sh, docs/reference/website-and-seo.md, site/functions/_middleware.js, site/shared/hosts.js, data/site-pages.yaml, docs/operations/importing-baserow.md, app/importer/run.py, docs/reference/text-messages.md, app/control/consent_views.py, data/consent-wording.yaml, docs/decisions/0105-the-website-on-cloudflare-pages.md, docs/decisions/0095-canceling-and-removing-jobs.md, docs/decisions/0136-the-reminder-and-the-review-request.md]
---

# 0160: Launch readiness: one indexable address, old addresses redirected, a quiet final import and consent by phone

**Status:** superseded in part by [0165](0165-how-each-customer-agreed-to-texts.md): a consent recorded in the control app records how the customer agreed (in person or on the phone, or by text), when, a note and who; the rest stands · **Date:** 2026-12-04 · **Area:** website

## Context

Phase 5 replaces the WordPress site on `dixiedetail.com` with the new one on Cloudflare Pages, and Setmore and Baserow with the control app. Until now the site kept itself out of search with a `noindex` header and a `robots.txt` that disallowed everything, both meant to be removed at the launch. But the same Pages deployment also answers on `dixie-detail.pages.dev` and on every preview build's address, and removing them would open those to search too, competing with `dixiedetail.com`.

The owner asked for everything the launch needs in one pull request that changes nothing live until launch day: the search rules, redirects for the old WordPress addresses, the policy pages' effective date, a final import that reports its changes, a way to record text consent taken on the phone, a launch check and a runbook.

## Decision

- **Only `dixiedetail.com` is indexable, by host.** A Pages Function run before every request (`site/functions/_middleware.js`, rules in `site/shared/hosts.js`):
  - `dixiedetail.com` is served as built: `robots.txt` allows everything and names `sitemap.xml`, and no page has `noindex`;
  - `www.dixiedetail.com` redirects permanently (301) to the same path and query on `https://dixiedetail.com`;
  - every other host, `dixie-detail.pages.dev` and the preview builds included, gets `X-Robots-Tag: noindex, nofollow` on every response and a `robots.txt` that disallows everything.

  So the staging address behaves as before, and launch day needs no code change. A header rule in `_headers` can't tell hosts apart, which is why this is a Function.
- **A sitemap of every public page.** `sitemap.xml` is written at build time from `data/site-pages.yaml`: the pages and the three city pages, at their canonical `https://dixiedetail.com` addresses.
- **Old WordPress addresses.** The ten pages of the WordPress sitemap keep their addresses, and the tests check each. WordPress's own addresses redirect permanently to the closest page (`old_addresses` in `data/site-pages.yaml`): the feeds to the page they belong to or the homepage, the WordPress sitemaps to `/sitemap.xml`, and `/wp-login.php` and `/wp-admin/` to the homepage. The five old category pages keep their redirects to their sections of `/services/`. An address with a query string, such as `/?p=123`, can't be matched, because Pages' `_redirects` matches the path only.
- **`LAUNCH_DATE`.** This optional build setting (YYYY-MM-DD) puts the effective date under each policy page's heading. Unset, the pages keep saying "Effective [the day the new site goes live]". A value that isn't a real date stops the build. It is set for Production on launch day.
- **The final import reports what changes since the last import, by kind:**
  - new customers and vehicles;
  - new and changed booked jobs, each change old then new;
  - completed jobs and their payments, already in GnuCash, so the GnuCash export never sends them;
  - cancellations;
  - booked jobs missing from the export.

  `--apply` writes it all in one transaction, as before.
- **The import never queues a text or a push, whatever the settings say:**
  - it sends nothing and records no consent;
  - imported booked jobs are confirmed;
  - a job that becomes completed in the import is marked "Don't ask for a review", since a job done the day before would otherwise get a review request;
  - each action item that is new after the import is recorded as already announced, so the worker pushes nothing about it.

  A booked job imported before its reminder time still gets the evening-before reminder, as any booked job does, when its customer agreed and texts are live.
- **Consent by phone.**
  - **Record text consent (by phone),** on a customer's page, shows the question from `text-messages.md` (kept as `phone_question` in `data/consent-wording.yaml`, with its own version). It records the answer as appointment-text consent with the source "Asked on the phone", the words and the version.
  - **Need text consent,** under Customers, lists customers with a booked job from today on and no consent on record, with a call button each.
- **`ops/launch-check.sh`.** A read-only check reports each launch setting and address, the backups and the test records, each line OK or CHECK.

## Alternatives considered

- **Remove `noindex` and `Disallow` at the launch, as planned before.** That would open `dixie-detail.pages.dev` and the preview builds to search alongside `dixiedetail.com`, and it would need a code change on launch day.
- **Redirect `dixie-detail.pages.dev` to `dixiedetail.com`.** The staging address is where the site is checked before and during the launch, and where it stays if the launch is rolled back, so it keeps serving with `noindex`.
- **Cloudflare Bulk Redirects or a Page Rule for `www`.** These are account settings outside the repository. The middleware keeps the rule in code, with tests.
- **Let the scheduler and the worker treat imported records like any others.** A job completed the day before the import would get a review request, and a new action item a push, from an import.
- **Leave the old review-request window to handle imported jobs.** It skips only jobs completed more than two days ago.

## Consequences

- Launch day is settings and two custom domains (`docs/operations/launch.md`), and the rollback is removing them and restoring the WordPress DNS records.
- Every request to the site runs the middleware. Pages Functions on the free plan allow 100,000 requests a day, far above the site's traffic.
- `site/tests/serve.mjs` applies the same host rules and the redirects' placeholders, so the browser tests check them, and `tools/check_docs.py` checks that the phone question matches `text-messages.md`.
- After the final import, `link_vehicles` runs again, as after any re-run, to put back the vehicles' size classes.
