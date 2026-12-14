---
id: 173
title: "A weekly tax rate check that tells an unavailable source from a rate change"
summary: "The tax rate check runs weekly. An unavailable state service is logged, not an urgent failure; a changed rate waits for approval. Healthchecks hears only of completed comparisons. The source is settings."
date: 2026-12-14
area: tax
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-12-14
supersedes: [docs/decisions/0090-tax-rates-from-the-state-boundaries.md]
superseded_by: []
related: [docs/reference/sales-tax.md, docs/operations/addresses-and-sales-tax.md, docs/operations/monitoring.md, docs/operations/troubleshooting.md, docs/reference/configuration.md, data/configuration.yaml, app/billing/tax_rates.py, app/billing/management/commands/import_tax_rates.py, app/billing/management/commands/tax_rate_source.py, ops/tax-rate-check.sh, ops/dixie-tax-rate-check.timer, docs/decisions/0140-push-notifications-in-the-control-app.md]
---

# 0173: A weekly tax rate check that tells an unavailable source from a rate change

**Status:** accepted · **Date:** 2026-12-14 · **Area:** tax

## Context

Decision 0090 set up a check every morning that compares the stored Tennessee sales tax rates with the Department of Revenue's map service. Any trouble with that service failed the check: a network error, the service answering "Service not found", or a layer or field that was not where the code expected. Each failure sent a Healthchecks failure email the same morning, the same kind of email as a real problem. The state's service is outside the business's control. A day or a week without it changes nothing for customers, because every booking, estimate and invoice uses the stored, approved rates. The service address, layer and field names were also written into the code, so following a move by the state needed a code change.

The check also sent a failure ping while a rate change waited for approval, so the owner got an email. Since Phase 4 a waiting rate is an action item on **Alerts** with a push notification (decision 0140), which does that job.

The state updates its rates quarterly, and changes are announced ahead of the quarter they take effect in.

## Decision

This replaces the daily check of decision 0090: the morning schedule in its point 5, and its point 6, the Healthchecks failure ping while a change waits. The rest of point 5, a changed rate waiting for the owner, stands. Nothing changes in how stored rates are used for bookings, estimates or invoices, and the check keeps reading the same state service.

1. **Weekly.** `dixie-tax-rate-check.timer` runs the check every Monday at 5:15 AM Eastern, and still runs at boot after a missed week.
2. **Two outcomes, kept apart.**
   - **Source unavailable.** The state's service is missing or unreachable, the configured layer is not there or is not a layer or table, a field the settings name is missing, an area cannot be read, or the service lists no areas. The check compares nothing and changes nothing. `import_tax_rates --check` prints "Tax rate check: source unavailable, nothing compared:" with the reason and exits with status 3. `ops/tax-rate-check.sh` writes the reason to the journal as a warning and to Healthchecks as a log entry, which changes nothing there, and the run succeeds. It is not an urgent failure.
   - **Rate differs.** As before: the new rate is stored to wait for the owner's approval on the Sales tax screen, shows on **Alerts** with a push notification, and is never used until approved. The comparison is complete, so the check exits with status 0.
3. **Healthchecks is pinged only after a completed comparison**, whatever it found, with the summary in the ping. The check has a period of 7 days and a grace time of 7 days, so the owner is emailed only after about two weeks without a completed comparison: two missed weeks of the source being unavailable, of the server being off, or of the check failing for any other reason. There is no start ping, which would turn the check down 7 days after a run that never finished, and no failure ping. It keeps the Bitwarden secret `HEALTHCHECKS_TAX_RATES_URL`; the Healthchecks check itself is created again with the new period, and because a new check does not alert until its first ping, the owner pings it once by hand when creating it.
4. **The source is settings.** `TAX_RATES_SERVICE_URL`, `TAX_RATES_LAYER` and `TAX_RATES_FIELD_CODE`, `_COUNTY`, `_CITY` and `_RATE` in `.env` name the service, the layer or table number and the four fields, each defaulting to today's values. Before reading any area, the check reads the layer's description and confirms it is a layer or table with every field; the import also needs polygon boundaries. A setting that is not an https address, a whole number or a field name makes the source unavailable rather than stopping the app.
5. **A command to test the source.** `python manage.py tax_rate_source` prints the settings, the layer and its fields, and each area in the five counties with its local rate, then "Tax rate source: OK" or "Tax rate source: unavailable:" with the reason. It changes nothing.

## Consequences

- An outage of the state's service, or a change in its layers or fields, no longer emails the owner the same morning. If it lasts two weeks, the Healthchecks email arrives, and `tax_rate_source` shows what is wrong. If the state has moved its data, pointing the settings at the new place is an `.env` change, tested with `tax_rate_source` before the next check.
- A waiting rate no longer sends a Healthchecks email; Alerts and its push notification are how the owner hears of it. An area the state lists that the import has not loaded is reported in the check's summary, in the journal and in the Healthchecks ping, but sends no email.
- A rate change is found up to a week later than with a daily check. Rate changes take effect at the start of a quarter and are announced ahead, so a weekly check normally finds one before it takes effect; the owner approves each with its effective date.
- Switching to a different state service is a separate decision.
