---
id: 194
title: "GitHub tests Dependabot's pull requests and the server scripts by itself"
summary: "The Tests and Site workflows start by themselves on Dependabot's pull requests, and a Server scripts workflow on changes the Ubuntu 26.04 tests read. Everything else stays by hand."
date: 2026-12-30
area: repository
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-12-30
supersedes: []
superseded_by: []
tags: [tests, github-actions, cost, dependabot]
related: [.github/workflows/tests.yml, .github/workflows/ops.yml, .github/workflows/site.yml, .github/workflows/docs.yml, docs/operations/workstation-setup.md, docs/architecture/keeping-components-current.md, docs/decisions/0122-dependabot-pull-requests-reviewed-and-merged-after-launch.md, docs/decisions/0193-github-tests-run-by-hand.md]
---

# 0194: GitHub tests Dependabot's pull requests and the server scripts by itself

**Status:** accepted · **Date:** 2026-12-30 · **Area:** repository

## Context

Decision 0193 made every workflow start by hand, because the workstation runs the same tests for free. Two cases don't fit. Nobody opens Dependabot's pull requests from the workstation, so someone had to remember to test each one before the maintenance assistant could merge it (decision 0122). And the server scripts' tests on Ubuntu 26.04 can't run on the workstation at all. Jobs used about 3,020 minutes from December 1 to 29, 2026, against 2,000 included; about 1,410 of them were runs on `main` after a merge.

## Decision

- **Dependabot's pull requests** start the Tests workflow by themselves, and the Site workflow when they change `site/`, `data/` or that workflow.
- **The Ubuntu 26.04 job is its own workflow, Server scripts** (`.github/workflows/ops.yml`). It starts by itself on any pull request that changes what its tests read: `ops/`, `tools/`, `compose.yaml`, `site/workers/`, `docs/operations/` or the workflow. This replaces the `ops_only` option.
- **The Docs workflow** starts by itself only when its own file changes.
- **Everything else stays as in 0193:** by hand on GitHub, and on the workstation before each pull request. Nothing runs again after a merge.
- **A skipped check is not a pass.** Tests and Site show as skipped on any other pull request.
- **Every job has a time limit,** and a new push cancels the run it replaces.

## Alternatives considered

- **Every workflow on every pull request, but not after the merge.** About 1,600 minutes at December's pace, which a busy month could take past 2,000, mostly to repeat the workstation's runs. It would be an independent check of each pull request, which this is not.
- **Leave everything by hand.** Free, but it depends on someone remembering the two cases above.

## Consequences

At December's pace this uses roughly 300 minutes a month. For the owner's own pull requests, the app's and the website's tests are still a habit and a line in the pull request, not a check GitHub makes.
