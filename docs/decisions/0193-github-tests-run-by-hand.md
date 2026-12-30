---
id: 193
title: "GitHub runs the tests only when started by hand"
summary: "The Tests, Site and Docs workflows no longer start on pull requests or merges, to stay within GitHub's included minutes. The tests run on the workstation before each pull request."
date: 2026-12-29
area: repository
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-12-29
supersedes: []
superseded_by: []
tags: [tests, github-actions, cost, dependabot]
related: [.github/workflows/tests.yml, .github/workflows/site.yml, .github/workflows/docs.yml, tools/run-tests.sh, docs/operations/workstation-setup.md, docs/guides/previewing-and-deploying-the-website.md, docs/architecture/keeping-components-current.md, docs/decisions/0118-dependabot-and-a-maintenance-list.md, docs/decisions/0122-dependabot-pull-requests-reviewed-and-merged-after-launch.md]
---

# 0193: GitHub runs the tests only when started by hand

**Status:** superseded in part by [0194](0194-github-tests-dependabot-and-server-scripts-by-itself.md): Dependabot's pull requests and the server scripts are tested by themselves; the rest stands · **Date:** 2026-12-29 · **Area:** repository

## Context

The repository is private, so its GitHub Actions runs count against the account's monthly minutes. The app's tests take 13 to 21 minutes and the website's about 6, and each change ran them twice: on the pull request and again on `main` after the merge. In December 2026 GitHub stopped starting jobs over a billing problem, and the owner does not want to pay for the runs. The same tests run on the workstation for free. `main` never had required checks, because this account's plan doesn't offer them on a private repository, and Cloudflare builds the website without Actions.

## Decision

- **The Tests, Site and Docs workflows start only by hand** (`workflow_dispatch`), never on a pull request or a push to `main`.
- **The tests run on the workstation before each pull request:** `tools/run-tests.sh` for `app/`, `ops/`, `tools/` and `data/`, the website's checks for `site/` and `data/`, and `tools/check_docs.py` for every one. The pull request says what ran and how it ended.
- **A change in `ops/` also runs on GitHub,** because the servers run Ubuntu 26.04 and the workstation runs Fedora. The Tests workflow's `ops_only` option runs that job alone, without the long app tests.
- **Dependabot's pull requests** are merged only after the tests have been run on their branch and passed. This changes how decision 0122's condition is met, not who may merge what.

## Alternatives considered

- **Keep paying for the minutes.** The runs repeat what the workstation already does.
- **Run on pull requests, but not again after the merge.** About half the minutes, but a busy month could still go over.
- **Remove the workflows.** Free as well, but it loses the only test of the server scripts on the servers' own release.
- **Stop testing.** The tests protect prices, bookings, texts and backups.

## Consequences

Nothing on GitHub warns about an untested pull request: one with no checks has not been tested there. Running the tests first is a habit, not a lock. Two changes that each pass can still break each other once both are merged, and the next local run finds that, not GitHub.
