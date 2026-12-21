#!/usr/bin/env bash
# Install named packages in this EL10 container from ONE served index, and
# prove that they came from it. Read-only for the index: nothing is published.
#
# Runs as root inside a disposable container (check-el10-aarch64-closures.yml):
#   PREFIX    index path on the GHCR shim, e.g. gnome50/10-stream-aarch64
#   PACKAGES  space-separated names to install
#   EXTRA_PREFIXES  optional space-separated index paths that may supply
#             dependencies, never the named packages
#   MINIMUM   optional NAME=MAJOR: the installed major version must be >= MAJOR
#   REPORT    file that receives a Markdown table of the result
#
# Package and repodata signatures are both required. A package that resolves
# only from another repository (EPEL ships some XFCE names) is a failure:
# the question is what this index serves. A name the index lacks is reported and
# fails the run, but the others are still installed and measured.
set -euo pipefail

: "${PREFIX:?}" "${PACKAGES:?}" "${REPORT:?}"
SHIM="${SHIM:-http://127.0.0.1:8735}"
REPO_FILE="${REPO_FILE:-/etc/yum.repos.d/tunaos-closure.repo}"
read -ra packages <<<"$PACKAGES"
read -ra extras <<<"${EXTRA_PREFIXES:-}"

dnf -y install epel-release "dnf-command(config-manager)"
dnf config-manager --set-enabled crb

# write_repo ID PREFIX: one signed repository section on stdout.
write_repo() {
	cat <<REPO
[$1]
name=TunaOS $2
baseurl=${SHIM}/$2/
enabled=1
gpgcheck=1
repo_gpgcheck=1
gpgkey=${SHIM}/public.gpg
skip_if_unavailable=0

REPO
}

{
	write_repo tunaos-closure "$PREFIX"
	for index in "${!extras[@]}"; do
		write_repo "tunaos-extra-$((index + 1))" "${extras[index]}"
	done
} >"$REPO_FILE"

# One absent name aborts a whole dnf transaction. Find those first, so that the
# report still says how the other packages did.
failed=0
served=()
printf '| Package | Source repository |\n|---|---|\n' >"$REPORT"
for name in "${packages[@]}"; do
	# A separate assignment: an index that cannot be read must stop the script,
	# not look like an absent package.
	found="$(dnf -q -y --repo=tunaos-closure repoquery --qf '%{name}\n' "$name")"
	if grep -Fxq -- "$name" <<<"$found"; then
		served+=("$name")
	else
		echo "ERROR: ${name} is not in ${PREFIX}" >&2
		echo "| ${name} | not in the index |" >>"$REPORT"
		failed=1
	fi
done
((${#served[@]} > 0)) || exit 1

if ! dnf -y install "${served[@]}"; then
	echo "ERROR: the install from ${PREFIX} failed" >&2
	printf '| %s | in the index, but the install failed |\n' "${served[@]}" >>"$REPORT"
	exit 1
fi

for name in "${served[@]}"; do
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
