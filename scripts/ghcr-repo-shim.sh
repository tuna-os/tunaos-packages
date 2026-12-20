#!/usr/bin/env bash
# Start scripts/ghcr-repo-shim.py on 127.0.0.1:8735 unless it already answers.
#
# repo.tunaos.org is gone (docs/R2-GHCR-MIGRATION.md, "repo.tunaos.org is
# gone"). Its paths are public GHCR artifacts, and the shim serves them over
# HTTP to this host: mock configs and verifiers read http://127.0.0.1:8735/.
# The shim serves /public.gpg only when it equals the committed public.gpg.
#
# Usage: scripts/ghcr-repo-shim.sh ensure
#        scripts/ghcr-repo-shim.sh map URL...   print the URLs with
#          https://repo.tunaos.org/ mapped to the shim (started if needed)
set -euo pipefail

TUNAOS_REPO_SHIM_PORT="${TUNAOS_REPO_SHIM_PORT:-8735}"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
url="http://127.0.0.1:${TUNAOS_REPO_SHIM_PORT}/healthz"

case "${1:-}" in
ensure) ;;
map)
	shift
	mapped="$*"
	if [[ "$mapped" == *https://repo.tunaos.org/* ]]; then
		"$0" ensure >&2
		mapped="${mapped//https:\/\/repo.tunaos.org\//http://127.0.0.1:${TUNAOS_REPO_SHIM_PORT}/}"
	fi
	printf '%s\n' "$mapped"
	exit 0
	;;
*)
	echo "usage: $0 ensure | map URL..." >&2
	exit 2
	;;
esac
curl -fsS --max-time 2 "$url" >/dev/null 2>&1 && exit 0

log="${RUNNER_TEMP:-${TMPDIR:-/tmp}}/ghcr-repo-shim.log"
# Not tied to this script's lifetime: a workflow step exits long before the
# job's last reader. The runner stops the process with the job.
nohup python3 "$here/ghcr-repo-shim.py" --bind 127.0.0.1 --port "$TUNAOS_REPO_SHIM_PORT" \
	--pin-key "$here/../public.gpg" >"$log" 2>&1 &
for _ in $(seq 1 40); do
	curl -fsS --max-time 2 "$url" >/dev/null 2>&1 && {
		echo "ghcr-repo-shim: serving the tunaOS repositories from GHCR on http://127.0.0.1:${TUNAOS_REPO_SHIM_PORT}/ (log: $log)"
		exit 0
	}
	sleep 0.5
done
cat "$log" >&2
echo "ERROR: the GHCR repository shim did not start" >&2
exit 1
