---
id: 195
title: "A test ends a temporary npm override"
summary: "Each npm override's reason is recorded in the maintenance list, and the website's unit tests fail when it changes, so a temporary override is removed instead of forgotten."
date: 2026-12-30
area: website
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-12-30
supersedes: []
superseded_by: []
tags: [dependencies, npm, security, dependabot, tests]
related: [site/package.json, site/tests/unit/overrides.test.mjs, data/maintenance.yaml, docs/architecture/keeping-components-current.md, docs/decisions/0118-dependabot-and-a-maintenance-list.md]
---

# 0195: A test ends a temporary npm override

**Status:** accepted · **Date:** 2026-12-30 · **Area:** website

## Context

Six Dependabot alerts on `domutils` can't be fixed by an update: Astro's `svgo` 4.1.0 asks for `css-select` ^6, which needs the vulnerable `domutils` 3, and Dependabot's only route was to downgrade Astro. An override of `css-select` fixes them, as the one of `css-what` did for three earlier alerts. Both are meant to be temporary, but nothing said when one was no longer needed, and a forgotten override can hold a package back.

## Decision

- **`css-select` is overridden to 7.0.0,** beside `css-what` 8.1.0.
- **Every override has an entry in `data/maintenance.yaml`** with an `override` block: the package, and every installed package that asks for it with the range it asks for.
- **A unit test, `site/tests/unit/overrides.test.mjs`, compares that with `package-lock.json`.** It fails when a range changes, when nothing asks for the package any more, and when an override has no entry or an entry no override. The Site workflow runs it on Dependabot's pull requests (decision 0194), so the update that ends an override's reason shows it.
- **Each entry has a review date,** first 2027-03-31, which Grok Bot watches. It is a reminder only.

## Alternatives considered

- **A test that fails after a date.** It would turn unrelated pull requests red on a day when nothing changed.
- **Dismiss the alerts.** `svgo` isn't used on the site's own pictures, so the risk is small, but the fix is one line and leaves the alert list meaning something.
- **A note only.** That is what the first override had, and nothing read it.

## Consequences

An update that changes `svgo`'s requirements needs a second change before it passes, so the maintenance assistant can't merge it alone. GitHub can't block a merge on this account's plan, so a red check can still be merged by hand.
