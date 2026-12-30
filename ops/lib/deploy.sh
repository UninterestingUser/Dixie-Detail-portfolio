# shellcheck shell=bash
# The part of ops/deploy.sh after the pull (decision 0125). Source after
# lib/bws.sh, lib/settings.sh and lib/stack.sh, from the repository folder.
#
# The running stack is never taken down first. In order:
#   1. fetch the secrets from Bitwarden into a fresh in-memory folder;
#   2. check the Caddyfile with caddy validate, and build the images;
#   3. only then install the units, timers and folders, and
#   4. swap the new secret files in and recreate only the containers whose
#      image, settings or Caddyfile changed (docker compose up, never down);
#   5. ask the public door for a pay link and a receipt (decision 0196).
# If step 1 or 2 fails, nothing has been touched: the running stack is left
# as it was, and the deploy says so. When the stack isn't running at all,
# step 4 starts it with dixie-stack.service instead.
#
# SYSTEMD_UNIT_DIR, STACK_STAGE_PARENT and STACK_RUN_DIR are changed only by
# tools/test-deploy.sh.

SYSTEMD_UNIT_DIR=${SYSTEMD_UNIT_DIR:-/etc/systemd/system}
STACK_STAGE_PARENT=${STACK_STAGE_PARENT:-/run}

# deploy_unchanged MESSAGE: says the running stack wasn't touched. The caller
# returns 1 itself: under set -e a failing call here would end the shell
# before the staging folder is cleaned up.
deploy_unchanged() {
	echo "deploy.sh: $1. The running stack was left as it was; nothing was changed." >&2
}

# deploy_compare_env: warns, naming the settings (never their values), when
# .env differs from the Bitwarden secret DOT_ENV, the copy a rebuilt host
# starts from (decision 0128). Never fails the deploy. Call after bws_load.
deploy_compare_env() {
	local dot_env differ
	dot_env=$(bws_get_optional DOT_ENV) || return 0
	if [[ -z $dot_env ]]; then
		echo "deploy.sh: WARNING: there's no DOT_ENV secret in Bitwarden, so a rebuilt host has no copy of .env; save it there (docs/operations/building-the-production-host.md)" >&2
		return 0
	fi
	# KEY=value lines only, the last of each key winning, as setting reads them.
	differ=$(awk '
		/^[A-Za-z_][A-Za-z0-9_]*=/ {
			key = substr($0, 1, index($0, "=") - 1)
			if (FNR == NR) saved[key] = $0; else here[key] = $0
		}
		END {
			for (key in here) if (!(key in saved) || saved[key] != here[key]) print key
			for (key in saved) if (!(key in here)) print key
		}' <(printf '%s\n' "$dot_env") .env | sort -u | tr '\n' ' ')
	dot_env=""
	if [[ -n $differ ]]; then
		echo "deploy.sh: WARNING: .env differs from the DOT_ENV secret in Bitwarden, in: ${differ% }. Update whichever is out of date (docs/operations/deploying-changes.md)" >&2
	else
		echo "deploy.sh: .env matches the DOT_ENV secret in Bitwarden"
	fi
}

# deploy_check_caddyfile: caddy validate on the new Caddyfile, in a throwaway
# container of the image compose.yaml names. Not docker compose run: the
# caddy service has a fixed address, which the running one holds.
deploy_check_caddyfile() {
	local image
	image=$(docker compose config --format json | jq -er .services.caddy.image) || return
	docker run --rm --network none --read-only --tmpfs /data --tmpfs /config \
		--cap-drop ALL --cap-add NET_BIND_SERVICE \
		-v "$PWD/caddy/Caddyfile:/etc/caddy/Caddyfile:ro" \
		"$image" caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
}

# deploy_check_door: asks Caddy's public door, as the tunnel does, for a pay
# link and a receipt with a made-up code. Each must get the app's own
# not-found page ("isn't one of ours", publicapi/pay.py and receipt.py):
# Caddy answers 404 too, to a path it doesn't let through (decision 0196).
# From the host, so it works while the tunnel is held.
DOOR=172.31.250.20:8080 # the caddy service's fixed address, compose.yaml
DOOR_RETRY_SECONDS=${DOOR_RETRY_SECONDS:-3} # changed only by tools/test-deploy.sh
deploy_check_door() {
	local host path answer try ok=1
	host=$(setting PUBLIC_HEALTH_URL | sed -E 's|^https?://([^/]+).*|\1|')
	for path in pay receipt; do
		for try in 1 2 3 4 5; do
			answer=$(curl --silent --show-error --max-time 10 --header "Host: $host" \
				--write-out '\n%{http_code}' "http://$DOOR/$path/ZZZZZZZZ" 2>&1) || true
			[[ $answer != *"one of ours"*$'\n'404 ]] || continue 2
			((try == 5)) || sleep "$DOOR_RETRY_SECONDS"
		done
		echo "deploy.sh: the public door doesn't let /$path/ through to the app (last answer: ${answer##*$'\n'}), so customers' links there don't work; see docs/operations/troubleshooting.md" >&2
		ok=0
	done
	((ok)) && echo "deploy.sh: the public door lets /pay/ and /receipt/ through to the app"
}

deploy_apply() {
	local project_id server_url staged changed=0 unit timers timers_ok=1 door_ok=1 timer health_url=""

	project_id=$(setting BWS_PROJECT_ID)
	: "${project_id:?set BWS_PROJECT_ID in .env}"
	server_url=$(setting BWS_SERVER_URL)
	[[ -z $server_url ]] || export BWS_SERVER_URL="$server_url"

	# 1. The secrets, into a fresh folder on tmpfs.
	bws_load "$project_id" || { deploy_unchanged "couldn't fetch the secrets from Bitwarden"; return 1; }
	staged=$(mktemp -d "$STACK_STAGE_PARENT/dixie-deploy.XXXXXX") || return
	# shellcheck disable=SC2064 # expand now: the folder to remove is this one
	trap "rm -rf -- '$staged'" RETURN
	stack_write_secrets "$staged/secrets" || { deploy_unchanged "couldn't write the secret files"; return 1; }
	# The health check's ping URL, kept in memory until step 3 writes its
	# credential, when that is missing.
	if [[ ! -f $HEALTH_CRED ]]; then
		health_url=$(bws_get HEALTHCHECKS_PUBLIC_URL) || { deploy_unchanged "couldn't read HEALTHCHECKS_PUBLIC_URL from Bitwarden"; return 1; }
	fi
	deploy_compare_env
	bws_forget

	# 2. The Caddyfile and the images.
	deploy_check_caddyfile || { deploy_unchanged "caddy/Caddyfile isn't valid, or couldn't be checked"; return 1; }
	docker compose build --pull || { deploy_unchanged "the image build failed"; return 1; }

	# 3. Units, timers, folders and the health check's credential. None of
	# this touches a running container.
	if [[ -n $health_url ]]; then
		printf '%s' "$health_url" | systemd-creds encrypt --with-key=auto --name="$HEALTH_CRED_NAME" - "$HEALTH_CRED"
		health_url=""
		echo "deploy.sh: wrote the health check's credential $HEALTH_CRED"
	fi
	for unit in ops/*.service ops/*.timer; do
		if ! cmp -s "$unit" "$SYSTEMD_UNIT_DIR/${unit#ops/}"; then
			install -m 0644 "$unit" "$SYSTEMD_UNIT_DIR/"
			changed=1
		fi
	done
	((changed == 0)) || systemctl daemon-reload
	systemctl enable --quiet dixie-stack.service
	# The tunnel's firewall (decision 0125), applied again in case its rules
	# changed; it only adds and replaces its own chains.
	systemctl enable --quiet dixie-tunnel-firewall.service
	systemctl restart dixie-tunnel-firewall.service
	# Every timer kept in ops/.
	timers=(ops/*.timer)
	timers=("${timers[@]#ops/}")
	systemctl enable --quiet --now "${timers[@]}"
	# The vehicle data download cache and the quote request photos, owned by
	# the app container's user (uid 10001, app/Dockerfile). An existing
	# folder is left as it is.
	[[ -d /srv/dixie-vehicle-data ]] || install -d -m 0700 -o 10001 -g 10001 /srv/dixie-vehicle-data
	[[ -d /srv/dixie-quote-photos ]] || install -d -m 0700 -o 10001 -g 10001 /srv/dixie-quote-photos

	# 4. Apply.
	if systemctl is-active --quiet dixie-stack.service; then
		# The new secret files replace the old in one rename each; containers
		# left running keep the files they mounted.
		rm -rf -- "$STACK_RUN_DIR/secrets.old"
		[[ ! -e $STACK_RUN_DIR/secrets ]] || mv -- "$STACK_RUN_DIR/secrets" "$STACK_RUN_DIR/secrets.old"
		mv -- "$staged/secrets" "$STACK_RUN_DIR/secrets"
		rm -rf -- "$STACK_RUN_DIR/secrets.old"
		stack_hold_note
		if ! docker compose "${STACK_UP[@]}"; then
			echo "deploy.sh: the changed containers didn't all come up running and healthy; see docker compose ps and docs/operations/troubleshooting.md" >&2
			return 1
		fi
	else
		echo "deploy.sh: the stack wasn't running; starting it"
		systemctl start dixie-stack.service
	fi

	# Check that every timer is enabled and waiting for its next run.
	systemctl list-timers --all --no-pager "${timers[@]}"
	for timer in "${timers[@]}"; do
		if ! systemctl is-enabled --quiet "$timer" || ! systemctl is-active --quiet "$timer"; then
			echo "deploy.sh: $timer is not enabled and active; see docs/operations/troubleshooting.md" >&2
			timers_ok=0
		fi
	done
	((timers_ok)) && echo "deploy.sh: all ${#timers[@]} timers enabled and active"
	systemctl --no-pager --lines=0 status dixie-stack.service || true
	# 5. The public door.
	deploy_check_door || door_ok=0
	# A timer or a path that failed its check fails the deploy.
	((timers_ok && door_ok))
}
