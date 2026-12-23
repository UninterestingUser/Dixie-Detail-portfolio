#!/usr/bin/env bash
# The launch check (docs/operations/launch.md, decision 0160). Read-only: it
# changes nothing, sends nothing and reads no secret. Run it on the
# production host, before and after the cutover:
#
#   cd /srv/dixie-detail && sudo ops/launch-check.sh
#
# Each line ends OK or CHECK. It reports:
#   - TEXTS_MODE and PAYMENTS_LIVE (.env), OK when live and on;
#   - the public API's CORS origins and Django's allowed hosts, OK when they
#     hold https://dixiedetail.com and the public health check's host;
#   - whether https://dixiedetail.com serves the new site and www redirects
#     permanently to it;
#   - robots and noindex on each address: dixiedetail.com open to search,
#     the pages.dev address closed to it;
#   - the policy pages' effective date, OK once LAUNCH_DATE set it;
#   - the public health check through the domain (PUBLIC_HEALTH_URL);
#   - the newest backup's age, from the local dump the hourly backup
#     writes, and whether the last backup run succeeded;
#   - the number of test records left, from delete_test_records --dry-run
#     --json (the records delete_test_records removes).
# It exits 0 when every line is OK and 1 otherwise.
#
# The addresses and commands can be changed for tools/test-launch-check.sh:
# LAUNCH_CHECK_SITE, LAUNCH_CHECK_WWW, LAUNCH_CHECK_STAGING, and MANAGE, the
# command that runs manage.py in the running app container.
set -uo pipefail

cd "${DIXIE_DIR:-$(dirname "$0")/..}" || exit 2
# shellcheck source=lib/settings.sh
. ops/lib/settings.sh

site=${LAUNCH_CHECK_SITE:-https://dixiedetail.com}
www=${LAUNCH_CHECK_WWW:-https://www.dixiedetail.com}
staging=${LAUNCH_CHECK_STAGING:-https://dixie-detail.pages.dev}
read -r -a manage <<<"${MANAGE:-docker compose exec -T app python manage.py}"
# The newest local dump may be this old, in minutes: the hourly backup
# runs at 5 past and can take up to about an hour (ops/backup.sh).
backup_max_minutes=${BACKUP_MAX_MINUTES:-130}

checks=0
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

# line OK|CHECK TEXT
line() {
	[[ $1 == OK ]] || checks=$((checks + 1))
	printf '%-62s %s\n' "$2" "$1"
}

# verdict CONDITION: OK when it holds, CHECK otherwise.
verdict() { if "$@"; then echo OK; else echo CHECK; fi; }

# fetch NAME URL: the response's headers and body into $work/NAME.h and
# $work/NAME.b, never following a redirect. False when nothing answered.
fetch() {
	: >"$work/$1.h"
	: >"$work/$1.b"
	curl --silent --max-time 20 --dump-header "$work/$1.h" \
		--output "$work/$1.b" -- "$2" 2>/dev/null
}

# status NAME: the HTTP status code of a fetched response.
status() { sed -n '1s/^HTTP\/[0-9.]* \([0-9]*\).*/\1/p' "$work/$1.h"; }

# header NAME FIELD: a response header's value, without the line end.
header() {
	sed -n "s/^$2: *//Ip" "$work/$1.h" | tr -d '\r' | tail -n 1
}

# has LIST ITEM: true when the comma-separated LIST holds ITEM.
has() { [[ ",${1// /}," == *",$2,"* ]]; }

echo "Launch check, $(date '+%a %b %-d, %Y, %-I:%M %p %Z')"
echo

# ------------------------------------------------------------ settings
texts=$(setting TEXTS_MODE)
line "$(verdict test "${texts:-test}" = live)" "TEXTS_MODE: ${texts:-test (unset)}"
payments=$(setting PAYMENTS_LIVE)
on() { [[ ${1,,} =~ ^(1|true|yes|on)$ ]]; }
line "$(verdict on "${payments// /}")" "PAYMENTS_LIVE: ${payments:-off (unset)}"

health_url=$(setting PUBLIC_HEALTH_URL)
api_host=${health_url#*://}
api_host=${api_host%%/*}
cors=$(setting PUBLIC_API_CORS_ORIGINS)
line "$(verdict has "$cors" "$site")" "CORS origins: ${cors:-none}"
hosts=$(setting DJANGO_ALLOWED_HOSTS)
line "$(verdict has "$hosts" "${api_host:-the API host}")" \
	"Allowed hosts: ${hosts:-none}"

# ------------------------------------------------------------ the site
if fetch home "$site/" && [[ $(status home) == 200 ]] &&
	grep -q '/_astro/' "$work/home.b" &&
	! grep -q 'wp-content' "$work/home.b"; then
	line OK "$site serves the new site"
else
	line CHECK "$site serves the new site (status $(status home 2>/dev/null))"
fi
if [[ -z $(header home X-Robots-Tag) ]]; then
	line OK "$site has no noindex"
else
	line CHECK "$site has X-Robots-Tag: $(header home X-Robots-Tag)"
fi
if fetch robots "$site/robots.txt" && [[ $(status robots) == 200 ]] &&
	grep -q '^Allow: /' "$work/robots.b" &&
	! grep -q '^Disallow: /' "$work/robots.b" &&
	grep -q "^Sitemap: $site/sitemap.xml" "$work/robots.b"; then
	line OK "$site/robots.txt allows search, names the sitemap"
else
	line CHECK "$site/robots.txt allows search, names the sitemap"
fi
if fetch sitemap "$site/sitemap.xml" && [[ $(status sitemap) == 200 ]]; then
	pages=$(grep -c '<loc>' "$work/sitemap.b")
	line "$(verdict test "$pages" -gt 0)" "$site/sitemap.xml: $pages pages"
else
	line CHECK "$site/sitemap.xml answers"
fi

fetch www "$www/about/?launch-check=1"
location=$(header www Location)
if [[ $(status www) == 301 && $location == "$site/about/?launch-check=1" ]]
then
	line OK "$www redirects permanently to $site"
else
	line CHECK "$www: status $(status www), to ${location:-nowhere}"
fi

fetch staging "$staging/"
robots_tag=$(header staging X-Robots-Tag)
line "$(verdict test "$robots_tag" = "noindex, nofollow")" \
	"$staging has noindex: ${robots_tag:-none}"
if fetch staging_robots "$staging/robots.txt" &&
	grep -q '^Disallow: /$' "$work/staging_robots.b"; then
	line OK "$staging/robots.txt disallows everything"
else
	line CHECK "$staging/robots.txt disallows everything"
fi

for page in privacy-policy sms-terms; do
	fetch "$page" "$site/$page/"
	effective=$(grep -o 'Effective [^<]*' "$work/$page.b" | head -n 1)
	if [[ $effective =~ ^Effective\ [A-Z][a-z]+\ [0-9]{1,2},\ [0-9]{4}$ ]]
	then
		line OK "/$page/: $effective"
	else
		line CHECK "/$page/: ${effective:-no effective date}"
	fi
done

# ------------------------------------------------------------ the server
if [[ -n $health_url ]] && fetch health "$health_url" &&
	jq -e '.status == "ok"' "$work/health.b" >/dev/null 2>&1; then
	line OK "Public health check: $health_url"
else
	line CHECK "Public health check: ${health_url:-PUBLIC_HEALTH_URL unset}"
fi

dump="$(setting BACKUP_DIR)/dixie-detail-latest.dump"
if [[ -f $dump ]]; then
	minutes=$((($(date +%s) - $(stat -c %Y -- "$dump")) / 60))
	line "$(verdict test "$minutes" -le "$backup_max_minutes")" \
		"Newest backup: $minutes minutes old"
else
	line CHECK "Newest backup: no dump at $dump"
fi
result=$(systemctl show --property=Result --value dixie-backup.service \
	2>/dev/null)
line "$(verdict test "$result" = success)" \
	"Last backup run: ${result:-unknown}"

# The test records left, as delete_test_records --dry-run counts them: one
# line of JSON, every count a whole number, and what it would keep because
# something still refers to it, which is left too. Anything else, such as a banner
# or a traceback, is CHECK with the first line of what came back.
counts=$("${manage[@]}" delete_test_records --dry-run --json 2>/dev/null)
if summary=$(jq -er 'select(type == "object" and (.customers | type) == "number"
		and (.appointments | type) == "number"
		and ([to_entries[] | select(.key != "kept") | .value | type == "number"
			and . >= 0 and . == floor] | all))
	| [.customers, .appointments, (.kept // [] | length),
	   ([to_entries[] | select(.key != "kept" and .key != "customers"
		and .key != "appointments") | .value] | add // 0),
	   ([to_entries[] | select(.key != "kept" and .key != "customers"
		and .key != "appointments" and .value > 0)
		| "\(.key | gsub("_"; " ")) \(.value)"] | join(", "))]
	| @tsv' <<<"$counts" 2>/dev/null) &&
	IFS=$'\t' read -r customers jobs kept others detail <<<"$summary" &&
	[[ $customers =~ ^[0-9]+$ && $jobs =~ ^[0-9]+$ && $kept =~ ^[0-9]+$ &&
		$others =~ ^[0-9]+$ ]]
then
	text="Test records left: $customers customers, $jobs jobs"
	((others == 0)) || text+=", $others other ($detail)"
	((kept == 0)) || text+=", $kept it would keep"
	line "$(verdict test "$((customers + jobs + kept + others))" -eq 0)" "$text"
else
	first=${counts%%$'\n'*}
	line CHECK "Test records left: no count from delete_test_records${first:+ (got: ${first:0:60})}"
fi

echo
if ((checks == 0)); then
	echo "Every line is OK."
	exit 0
fi
echo "$checks line(s) to CHECK: see docs/operations/launch.md."
exit 1
