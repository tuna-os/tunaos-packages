#!/usr/bin/env bash
# Install named packages in this EL10 container from ONE served index, and
# prove that they came from it. Read-only for the index: nothing is published.
#
# Runs as root inside a disposable container (check-el10-aarch64-closures.yml):
#   PREFIX    index path on the GHCR shim, e.g. gnome50/10-stream-aarch64
#   PACKAGES  space-separated names to install
#   MINIMUM   optional NAME=MAJOR: the installed major version must be >= MAJOR
#   REPORT    file that receives a Markdown table of the result
#
# Package and repodata signatures are both required. A package that resolves
# only from another repository (EPEL ships some XFCE names) is a failure:
# the question is what this index serves.
set -euo pipefail

: "${PREFIX:?}" "${PACKAGES:?}" "${REPORT:?}"
SHIM="${SHIM:-http://127.0.0.1:8735}"
REPO_FILE="${REPO_FILE:-/etc/yum.repos.d/tunaos-closure.repo}"
read -ra packages <<<"$PACKAGES"

dnf -y install epel-release "dnf-command(config-manager)"
dnf config-manager --set-enabled crb

cat >"$REPO_FILE" <<REPO
[tunaos-closure]
name=TunaOS ${PREFIX}
baseurl=${SHIM}/${PREFIX}/
enabled=1
gpgcheck=1
repo_gpgcheck=1
gpgkey=${SHIM}/public.gpg
skip_if_unavailable=0
REPO

dnf -y install "${packages[@]}"

failed=0
printf '| Package | Source repository |\n|---|---|\n' >"$REPORT"
for name in "${packages[@]}"; do
	nevra="$(rpm -q "$name")"
	origin="$(dnf -q repoquery --installed --qf '%{from_repo}' "$name")"
	origin="${origin#@}" # some dnf 4 releases print @repo
	echo "${nevra} from ${origin:-unknown}"
	echo "| ${nevra} | ${origin:-unknown} |" >>"$REPORT"
	if [[ "$origin" != tunaos-closure ]]; then
		echo "ERROR: ${name} did not come from ${PREFIX}" >&2
		failed=1
	fi
done

if [[ -n "${MINIMUM:-}" ]]; then
	version="$(rpm -q --qf '%{VERSION}' "${MINIMUM%%=*}")"
	if ((${version%%[!0-9]*} < ${MINIMUM##*=})); then
		echo "ERROR: ${MINIMUM%%=*} is ${version}, below ${MINIMUM##*=}" >&2
		failed=1
	fi
fi
exit "$failed"
