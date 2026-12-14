#!/usr/bin/env bash
# Weekly sales tax rate check. Run by dixie-tax-rate-check.service
# (dixie-tax-rate-check.timer, every Monday at 5:15 AM), decision 0173.
#
# Runs `import_tax_rates --check` in a one-off app container: it reads the
# state's rates from the service the TAX_RATES_* settings name, compares
# them with the stored ones, and stores any change to wait for the owner's
# approval on the control app's Sales tax screen, which shows on Alerts. It
# never changes a rate in use, a boundary or a jurisdiction
# (docs/reference/sales-tax.md).
#
# HEALTHCHECKS_TAX_RATES_URL comes from Bitwarden at the start of the run, in
# one call, and lives only in this script's memory. The check is pinged as a
# success only after a completed comparison, whatever it found; the summary
# goes with the ping. Its period and grace time are 7 days each, so the
# owner is emailed only after about two weeks with no completed comparison.
# There is no start ping, which would turn the check down 7 days after a run
# that never finished, and no fail ping:
#   - source unavailable (exit status 3): the state's service is missing or
#     unreachable, or its layer or fields are not what the settings expect.
#     Not urgent. The reason goes to the journal as a warning and to
#     Healthchecks as a log entry, which changes nothing; the run succeeds.
#   - any other failure: the log's tail goes to the journal and to
#     Healthchecks as a log entry, and the run fails.
set -euo pipefail

cd "$(dirname "$0")/.."
# shellcheck source=lib/bws.sh
. ops/lib/bws.sh
# shellcheck source=lib/healthchecks.sh
. ops/lib/healthchecks.sh

: "${RUNTIME_DIRECTORY:?run this from dixie-tax-rate-check.service}"
: "${BWS_PROJECT_ID:?set BWS_PROJECT_ID in .env}"

# If this fails there is no ping URL either; Healthchecks reports the
# missing ping when the grace time runs out.
bws_load "$BWS_PROJECT_ID"
hc_url=$(bws_get_optional HEALTHCHECKS_TAX_RATES_URL)
bws_forget

log="$RUNTIME_DIRECTORY/tax-rate-check.log"
set +e
docker compose run --rm --no-deps -T app python manage.py import_tax_rates --check 2>&1 | tee "$log"
rc=${PIPESTATUS[0]}
set -e

summary=$(grep -E '^Tax rate check:' "$log" | tail -n 1 || true)
if ((rc == 0)); then
	{ printf '%s\n\n' "${summary:-Tax rate check: comparison completed}"; tail -c 8000 "$log"; } >"$log.summary"
	hc_ping "$hc_url" "" "$log.summary"
elif ((rc == 3)); then
	# <4>: a warning in the journal (sd-daemon(3)).
	echo "<4>${summary:-Tax rate check: source unavailable}"
	printf '%s\n' "${summary:-Tax rate check: source unavailable}" >"$log.summary"
	hc_ping "$hc_url" /log "$log.summary"
	rc=0
else
	echo "tax-rate-check: the check failed with exit status $rc" >&2
	{ printf 'Tax rate check failed with exit status %s\n\n' "$rc"; tail -c 10000 "$log"; } >"$log.tail"
	hc_ping "$hc_url" /log "$log.tail"
fi
exit "$rc"
