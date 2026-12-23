---
id: 187
title: "The test records cleanup keeps what is in use and goes on"
summary: "delete_test_records takes every quote for a test customer's address, keeps and names a test customer something else still refers to, deletes photo files only after the records, and its dry run is the real run undone."
date: 2026-12-23
area: control-app
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-12-23
supersedes: []
superseded_by: []
tags: [testing, api, quotes, photos]
related: [app/publicapi/test_records.py, app/control/test_delete_test_records.py, ops/launch-check.sh, docs/reference/public-api.md, docs/decisions/0102-removing-or-canceling-a-job-booked-from-a-request.md, docs/decisions/0150-test-records-cleanup-covers-phase-4.md]
---

# 0187: The test records cleanup keeps what is in use and goes on

**Status:** accepted · **Date:** 2026-12-23 · **Area:** control-app

## Context

`delete_test_records` stopped on the server with a ProtectedError. A test quote request had been priced twice. Each price is a new quote, and the request keeps only the newest, so the cleanup never found the older one, which still held the test customer's address. One such record stopped the whole run.

The photo files were also deleted before the records, so a crash after them would have brought the records back without their files.

## Decision

- **Every quote for a test customer's address** is deleted too, unless something else uses it, as in [decision 0102](0102-removing-or-canceling-a-job-booked-from-a-request.md).
- **Each customer goes in a step of their own,** with their vehicles and addresses. If something still refers to any of it, all of it stays, a "Kept:" line names what by its kind and number, and the run goes on. This adds to the kept gift card buyer of [decision 0150](0150-test-records-cleanup-covers-phase-4.md).
- **Photo files are deleted after the transaction commits.** One that can't be deleted then is logged, and `clean_public_api` removes it as a stray file.
- **The dry run is the real run, undone.** It deletes everything in the transaction and rolls it back, so its counts and "Kept:" lines can't differ from the real run's.
- **The launch check counts what would be kept.** The dry run no longer counts a kept customer as deleted, so without this the check would say OK with a test customer left.

## Alternatives considered

- **Count in the dry run with queries of its own,** as before. It counted a customer the real run keeps, and would need every rule twice.
- **Delete the older quote when a request is priced again.** It would lose the record of what was quoted before, and wouldn't help the quotes already there.

## Consequences

- The dry run holds its locks for as long as a real run, a few seconds at most for a handful of test records.
- A kept customer has already lost their requests, texts and payments; only the customer, vehicles and addresses stay.
