#!/usr/bin/env bash
# pass always succeeds, so "test && pass || fail" is safe in this file.
# shellcheck disable=SC2015
# Tests ops/launch-check.sh (decision 0160) against fakes: a curl that
# answers from canned responses, a systemctl and the app's manage.py.
#   - launched: every line OK, exit 0;
#   - before the launch: the staging state, each line that needs it CHECK,
#     exit 1;
#   - read-only: it calls curl, systemctl show and one
#     delete_test_records --dry-run --json only;
#   - a count it can't read, such as Django's shell banner, is CHECK.
# Needs bash, coreutils, jq; no network.
# Run by tools/run-tests.sh, or on its own:  tools/test-launch-check.sh
set -euo pipefail

repo=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
failures=0
pass() { echo "  ok: $1"; }
fail() { echo "  FAIL: $1" >&2; failures=$((failures + 1)); }

mkdir -p "$work/bin" "$work/dixie" "$work/web" "$work/backups"
cp -r "$repo/ops" "$work/dixie/"
export FAKE_LOG="$work/log" FAKE_WEB="$work/web"

# A fake curl: the response for URL is $FAKE_WEB/<URL with every
# character but letters and digits as _>.h (headers) and .b (body); none
# means nothing answered.
cat >"$work/bin/curl" <<'FAKE'
#!/usr/bin/env bash
echo "curl $*" >>"$FAKE_LOG"
while (($#)); do
	case $1 in
	--dump-header) headers=$2; shift 2 ;;
	--output) body=$2; shift 2 ;;
	--) url=$2; shift 2 ;;
	*) shift ;;
	esac
done
key=${url//[^a-zA-Z0-9]/_}
[[ -f $FAKE_WEB/$key.h ]] || exit 7
cp "$FAKE_WEB/$key.h" "$headers"
cp "$FAKE_WEB/$key.b" "$body"
FAKE
cat >"$work/bin/systemctl" <<'FAKE'
#!/usr/bin/env bash
echo "systemctl $*" >>"$FAKE_LOG"
echo "${FAKE_BACKUP_RESULT:-success}"
FAKE
cat >"$work/bin/manage" <<'FAKE'
#!/usr/bin/env bash
echo "manage $*" >>"$FAKE_LOG"
printf '%s\n' "${FAKE_TEST_RECORDS-$(records 0 0)}"
FAKE
chmod +x "$work/bin/"*

# records CUSTOMERS JOBS [TEXTS] [KEPT]: delete_test_records --dry-run --json.
records() {
	printf '{"customers": %s, "appointments": %s, "quote_requests": 0, "photos": 0, "time_requests": 0, "second_vehicle_requests": 0, "quotes": 0, "texts": %s, "pushes": 0, "payments": 0, "refunds": 0, "stripe_charges": 0, "gift_cards": 0, "kept": [%s]}' \
		"$1" "$2" "${3:-0}" "${4:-}"
}
export -f records

# respond URL STATUS BODY [HEADER...]
respond() {
	local key=${1//[^a-zA-Z0-9]/_}
	{
		printf 'HTTP/2 %s\r\n' "$2"
		local extra
		for extra in "${@:4}"; do printf '%s\r\n' "$extra"; done
		printf '\r\n'
	} >"$FAKE_WEB/$key.h"
	printf '%s' "$3" >"$FAKE_WEB/$key.b"
}

env_file() {
	cat >"$work/dixie/.env" <<ENV
TEXTS_MODE=$1
PAYMENTS_LIVE=$2
PUBLIC_HEALTH_URL=https://api.dixiedetail.com/health
PUBLIC_API_CORS_ORIGINS=https://dixiedetail.com,https://www.dixiedetail.com,https://dixie-detail.pages.dev
DJANGO_ALLOWED_HOSTS=server.example.ts.net,api.dixiedetail.com
BACKUP_DIR=$work/backups
ENV
}

new_site='<html><link rel="stylesheet" href="/_astro/index.css"></html>'
launched() {
	rm -f "$FAKE_WEB"/*
	respond https://dixiedetail.com/ 200 "$new_site"
	respond https://dixiedetail.com/robots.txt 200 \
		$'User-agent: *\nAllow: /\n\nSitemap: https://dixiedetail.com/sitemap.xml\n'
	respond https://dixiedetail.com/sitemap.xml 200 \
		'<urlset><url><loc>https://dixiedetail.com/</loc></url></urlset>'
	respond "https://www.dixiedetail.com/about/?launch-check=1" 301 "" \
		"location: https://dixiedetail.com/about/?launch-check=1"
	respond https://dixie-detail.pages.dev/ 200 "$new_site" \
		"x-robots-tag: noindex, nofollow"
	respond https://dixie-detail.pages.dev/robots.txt 200 \
		$'User-agent: *\nDisallow: /\n'
	for page in privacy-policy sms-terms; do
		respond "https://dixiedetail.com/$page/" 200 \
			'<p class="effective"><strong>Effective December 10, 2026</strong></p>'
	done
	respond https://api.dixiedetail.com/health 200 '{"status":"ok"}'
	touch "$work/backups/dixie-detail-latest.dump"
}

run() {
	: >"$FAKE_LOG"
	set +e
	env PATH="$work/bin:$PATH" DIXIE_DIR="$work/dixie" MANAGE=manage \
		"$work/dixie/ops/launch-check.sh" >"$work/out" 2>&1
	code=$?
	set -e
}
says() { grep -qE -- "$1" "$work/out"; }

echo "test-launch-check: launched, every line OK"
env_file live true
launched
run
[[ $code == 0 ]] && pass "exit 0" || { fail "exit $code"; cat "$work/out" >&2; }
[[ $(grep -c ' OK$' "$work/out") == 17 ]] && pass "17 lines OK" ||
	fail "$(grep -c ' OK$' "$work/out") lines OK, not 17"
! says ' CHECK$' && pass "no line CHECK" || fail "a line CHECK"
says '^TEXTS_MODE: live +OK$' && pass "TEXTS_MODE live" || fail "TEXTS_MODE"
says '^PAYMENTS_LIVE: true +OK$' && pass "PAYMENTS_LIVE" || fail "PAYMENTS_LIVE"
says '^/privacy-policy/: Effective December 10, 2026 +OK$' &&
	pass "the effective date" || fail "the effective date"
says '^Test records left: 0 customers, 0 jobs +OK$' &&
	pass "no test records" || fail "test records"
says 'Every line is OK' && pass "the summary" || fail "the summary"

echo "test-launch-check: read-only"
grep -vE '^(curl --silent --max-time 20 --dump-header |systemctl show --property=Result --value dixie-backup.service$|manage delete_test_records --dry-run --json$)' \
	"$FAKE_LOG" | grep -q . && fail "an unexpected call: $(cat "$FAKE_LOG")" ||
	pass "only fetches, systemctl show and a count"
grep -q -- '-L\|--location\|-X\|--request\|--data' "$FAKE_LOG" &&
	fail "curl follows a redirect or sends something" ||
	pass "curl never follows a redirect or sends anything"

echo "test-launch-check: before the launch, the staging state"
env_file test ""
launched
# WordPress still on the domain, which is noindex everywhere.
respond https://dixiedetail.com/ 200 \
	'<html><link href="/wp-content/themes/x.css"></html>' \
	"x-robots-tag: noindex, nofollow"
respond https://dixiedetail.com/robots.txt 200 $'User-agent: *\nDisallow: /\n'
rm -f "$FAKE_WEB"/https___dixiedetail_com_sitemap_xml.*
respond "https://www.dixiedetail.com/about/?launch-check=1" 200 "$new_site"
respond https://dixie-detail.pages.dev/ 200 "$new_site"
for page in privacy-policy sms-terms; do
	respond "https://dixiedetail.com/$page/" 200 \
		'<strong>Effective [the day the new site goes live]</strong>'
done
rm -f "$FAKE_WEB"/https___api_dixiedetail_com_health.*
touch -d '-5 hours' "$work/backups/dixie-detail-latest.dump"
FAKE_BACKUP_RESULT=exit-code FAKE_TEST_RECORDS="$(records 2 3 4)" run
[[ $code == 1 ]] && pass "exit 1" || fail "exit $code"
for expected in \
	'^TEXTS_MODE: test +CHECK$' \
	'^PAYMENTS_LIVE: off \(unset\) +CHECK$' \
	'^https://dixiedetail.com serves the new site \(status 200\) +CHECK$' \
	'^https://dixiedetail.com has X-Robots-Tag: noindex, nofollow +CHECK$' \
	'^https://dixiedetail.com/robots.txt allows search, names the sitemap +CHECK$' \
	'^https://dixiedetail.com/sitemap.xml answers +CHECK$' \
	'^https://www.dixiedetail.com: status 200, to nowhere +CHECK$' \
	'^https://dixie-detail.pages.dev has noindex: none +CHECK$' \
	'^/sms-terms/: Effective \[the day the new site goes live\] +CHECK$' \
	'^Public health check: https://api.dixiedetail.com/health +CHECK$' \
	'^Newest backup: 30[0-9] minutes old +CHECK$' \
	'^Last backup run: exit-code +CHECK$' \
	'^Test records left: 2 customers, 3 jobs, 4 other \(texts 4\) +CHECK$' \
	'^CORS origins: .* +OK$' \
	'^Allowed hosts: .* +OK$' \
	'line\(s\) to CHECK: see docs/operations/launch.md'; do
	says "$expected" && pass "$expected" || fail "missing: $expected"
done

echo "test-launch-check: settings that leave the domain out"
env_file live 1
sed -i 's|^PUBLIC_API_CORS_ORIGINS=.*|PUBLIC_API_CORS_ORIGINS=https://dixie-detail.pages.dev|; s|^DJANGO_ALLOWED_HOSTS=.*|DJANGO_ALLOWED_HOSTS=server.example.ts.net|' \
	"$work/dixie/.env"
launched
run
says '^CORS origins: https://dixie-detail.pages.dev +CHECK$' &&
	pass "CORS without dixiedetail.com" || fail "CORS"
says '^Allowed hosts: server.example.ts.net +CHECK$' &&
	pass "allowed hosts without the API host" || fail "allowed hosts"
says '^PAYMENTS_LIVE: 1 +OK$' && pass "PAYMENTS_LIVE=1 is on" || fail "PAYMENTS_LIVE=1"

echo "test-launch-check: a test customer it would keep is CHECK"
env_file live true
launched
FAKE_TEST_RECORDS=$(records 0 0 0 '"customer 5: still used by quote 7"') run
says '^Test records left: 0 customers, 0 jobs, 1 it would keep +CHECK$' &&
	pass "kept records are CHECK" || fail "kept records"

echo "test-launch-check: a count it can't read is CHECK, not an error"
env_file live true
launched
# Django 5.2's shell banner, which an earlier version read as the count.
FAKE_TEST_RECORDS=$'139 objects imported automatically (use -v 2 for details).\n0 0' run
says '^Test records left: no count from delete_test_records \(got: 139 objects' &&
	pass "a banner is CHECK" || fail "a banner"
! says 'unbound variable' && pass "no shell error" || fail "a shell error"
[[ $code == 1 ]] && pass "exit 1" || fail "exit $code"
# shellcheck disable=SC2016 # the $(reboot) is meant literally
for bad in '' 'Traceback (most recent call last):' '{"customers": "x", "appointments": 0}' \
	'{"customers": 0, "appointments": 0, "texts": "$(reboot)"}' '{"customers": -1, "appointments": 0}'; do
	FAKE_TEST_RECORDS=$bad run
	says '^Test records left: no count from delete_test_records' &&
		! says 'unbound variable|syntax error' && pass "CHECK for: ${bad:-nothing}" ||
		fail "not CHECK for: ${bad:-nothing}"
done

if ((failures)); then
	echo "test-launch-check: $failures failure(s)" >&2
	cat "$work/out" >&2
	exit 1
fi
echo "test-launch-check: all passed"
