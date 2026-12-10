#!/bin/sh
# Regression tests for the shipped Anubis policy, Traefik middleware and Forgejo
# rate-limit variant. Needs Docker with Compose. Starts a throwaway project
# ("anubis-policy-test"), publishes no ports, and removes it afterwards.
#
#   ./run.sh              run everything
#   KEEP=1 ./run.sh       leave the containers running for debugging
#
# TEST_ANUBIS_TAG, TEST_TRAEFIK_TAG and TEST_FORGEJO_TAG select other versions.
#
# Do not run it next to a live Traefik that reads this Docker host: the test
# Forgejo carries the real router names from forgejo/compose.features.yml, and
# a Traefik that sees a router defined twice with different rules drops it, so
# the live Forgejo would be unreachable during the run. The script stops when
# it finds another Traefik container. ALLOW_OTHER_TRAEFIK=1 skips that check;
# use it only if that Traefik ignores these containers (a provider constraint).
set -eu
cd "$(dirname "$0")"

if [ -z "${ALLOW_OTHER_TRAEFIK:-}" ]; then
	others=$(docker ps --format '{{.Label "com.docker.compose.project"}}\t{{.Image}}\t{{.Names}}' |
		awk -F '\t' '$1 != "anubis-policy-test" && tolower($2) ~ /traefik/ { print $3 " (" $2 ")" }')
	if [ -n "$others" ]; then
		echo "Another Traefik runs on this Docker host:" >&2
		echo "$others" >&2
		echo "It would drop the live Forgejo router while the tests run. See the top of $0." >&2
		exit 1
	fi
fi

# BookWyrm's rules ship commented out; test them uncommented, everything else
# exactly as shipped.
policy_dir=$(mktemp -d)
export TEST_POLICY="$policy_dir/policy.yml"
awk '
	/^  # - name: bookwyrm-/ { on = 1 }
	on && !/^  # (- |  )/ { on = 0 }
	on { sub(/^  # /, "  ") }
	{ print }
' ../config/policy.yml.dist > "$TEST_POLICY"
chmod a+r "$TEST_POLICY"

export TRAEFIK_HOST=git.domain.tld
export TRAEFIK_ACCESS_POLICY=test-access@file,anubis@file
export TRAEFIK_NETWORK=anubis-policy-test

# $1..$3: rate average, burst, max in flight (same for web and API)
limits() {
	export FORGEJO_WEB_RATE_AVERAGE="$1" FORGEJO_API_RATE_AVERAGE="$1"
	export FORGEJO_WEB_RATE_BURST="$2" FORGEJO_API_RATE_BURST="$2"
	export FORGEJO_WEB_MAX_INFLIGHT="$3" FORGEJO_API_MAX_INFLIGHT="$3"
}

cleanup() {
	status=$?
	if [ "$status" -ne 0 ]; then
		docker compose logs --tail=10 traefik anubis | cut -c1-300 || true
	fi
	if [ -z "${KEEP:-}" ]; then
		docker compose down --volumes --remove-orphans >/dev/null 2>&1 || true
		rm -rf "$policy_dir"
	fi
}

start_forgejo() {
	# /data is a tmpfs, so every (re)creation needs the test user again
	if ! out=$(docker compose up -d --quiet-pull "$@" 2>&1); then
		printf '%s\n' "$out" >&2
		exit 1
	fi
	i=0
	until docker compose exec -T forgejo curl -fs http://127.0.0.1:3000/api/healthz >/dev/null 2>&1; do
		i=$((i + 1))
		[ "$i" -lt 90 ] || { echo "Forgejo did not start"; exit 1; }
		sleep 1
	done
	docker compose exec -T -u git forgejo forgejo admin user create --admin \
		--username tester --password Test-pass-123456 --email tester@example.com \
		--must-change-password=false >/dev/null
}

run_phase() {
	docker compose exec -T runner python /test_policy.py "$1"
}

# a real Git client, through Traefik and Anubis
git_test() {
	docker compose exec -T -e GIT_SSL_NO_VERIFY=1 forgejo sh -eu -c '
		auth=$(printf "tester:Test-pass-123456" | base64)
		g() { git -c http.extraHeader="Host: git.domain.tld" "$@"; }
		rm -rf /tmp/anon /tmp/push
		g clone -q https://traefik/tester/demo.git /tmp/anon
		g clone -q https://traefik/tester/demo /tmp/push
		cd /tmp/push
		date > pushed.txt
		git add pushed.txt
		git -c user.name=tester -c user.email=tester@example.com commit -qm push-test
		g -c http.extraHeader="Authorization: Basic $auth" push -q origin HEAD
	'
	echo "git: anonymous clone (with and without .git) and push passed"
}

trap cleanup EXIT
trap 'exit 130' INT TERM

limits 1000 100000 1000
docker compose down --volumes --remove-orphans >/dev/null 2>&1 || true
start_forgejo
run_phase policy
git_test

limits 1 5 1000
start_forgejo --force-recreate forgejo
run_phase ratelimit

limits 1000 100000 1
start_forgejo --force-recreate forgejo
run_phase inflight

echo "All tests passed"
