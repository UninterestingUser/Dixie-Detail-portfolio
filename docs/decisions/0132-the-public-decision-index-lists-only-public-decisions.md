---
id: 132
title: "The public decision index lists only public decisions"
summary: "The publish script drops the decisions it leaves out from every version of the decision index, and its checks stop a publish whose index still names one."
date: 2026-11-25
area: repository
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-11-25
supersedes: []
superseded_by: []
related: [docs/decisions/0111-portfolio-from-an-allowlist.md, docs/operations/publishing-the-portfolio.md, tools/publish-portfolio.sh, tools/portfolio_paths.py, tools/test-portfolio.sh]
---

# 0132: The public decision index lists only public decisions

**Status:** accepted · **Date:** 2026-11-25 · **Area:** repository

## Context

The public portfolio copy (decision 0111) leaves restricted decisions out, but published the decision index whole: each left-out decision kept its row, a link that leads nowhere and a title that hints at what it says.

## Decision

- `tools/publish-portfolio.sh` rewrites every version of `docs/decisions/README.md`: a left-out decision's row is dropped, a link to one from another row keeps only its number, and a sentence of the introduction that starts "Record NNNN" about one is dropped.
- A new check stops the publish if any version of the index links to a decision the public copy doesn't hold, or has a "Record NNNN" sentence about one.
- `tools/test-portfolio.sh` tests both.

## Alternatives considered

- **Neutral titles for restricted decisions.** A dead link remains, and a title must still say something.
- **Leave the index out.** It is the public copy's way into the decisions.
- **Rewrite only the newest version.** The history would still show the rows.

## Consequences

- Commits that are already public change, so the next publish needs `--force` or a recreated public repository (docs/operations/publishing-the-portfolio.md).
- A decision that becomes restricted later rewrites the index's history too, as decision 0111 already says for its file.
- In the index's introduction, a sentence about a restricted decision starts with "Record NNNN" and is about that record alone; a sentence about several records names none of a restricted one's details.
- Links to left-out docs from other published docs still lead nowhere. This record adds to decision 0111, which stands.
