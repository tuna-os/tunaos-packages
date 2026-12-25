#!/usr/bin/env bash
#
# Rewrite the `sources` file of one package directory so that it names, with a
# SHA512, every archive its specs fetch by URL. Run it after a version or
# commit bump: build-chain.sh refuses a fetched file that `sources` does not
# record (#1031).
#
#   scripts/record-source-hashes.sh src/gnome-50/mutter
#
# It hashes what the URL serves now, so read the diff before you commit it.
# Each value is first compared with a second source where one exists: the
# .sha256sum file beside a download.gnome.org tarball, and the Fedora lookaside
# entry for the same file name. A disagreement stops the script.
#
# Needs rpmspec (rpm-build), curl and sha512sum. Fedora's macros must be
# present; the mock-runner image has them all.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# For source_url_basename: the recorder and the check must agree on names.
# shellcheck source-path=SCRIPTDIR
# shellcheck source=lib/build-chain/sources.sh
source "${SCRIPT_DIR}/lib/build-chain/sources.sh"

LOOKASIDE="https://src.fedoraproject.org/repo/pkgs/rpms"

die() { echo "ERROR: $*" >&2; exit 1; }
fetch() { curl -fsSL --retry 3 --connect-timeout 30 --speed-limit 1 --speed-time 60 "$@"; }

[[ $# -eq 1 && -d "$1" ]] || die "usage: $0 <package-directory>"
pkg_dir="$(cd "$1" && pwd)"
sources_file="${pkg_dir}/sources"

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
mkdir "${work}/files"

# Both architectures: a spec may choose its Source by %ifarch (src/deps/yq),
# and one `sources` file serves every build.
declare -A url_of=() declared=()
shopt -s nullglob
specs=("${pkg_dir}"/*.spec)
[[ ${#specs[@]} -gt 0 ]] || die "no spec in ${pkg_dir}"
for spec in "${specs[@]}"; do
    # Not a build input: an upstream copy kept beside the spec that is built.
    [[ "$spec" == *-rawhide.spec ]] && continue
    for arch in x86_64 aarch64; do
        rpmspec --target "$arch" -P "$spec" > "${work}/expanded" \
            || die "rpmspec cannot parse ${spec}"
        while read -r value; do
            name="$(source_url_basename "$value")"
            declared["$name"]=1
            if [[ "$value" == *://* && ! -f "${pkg_dir}/${name}" ]]; then
                url_of["$name"]="$value"
            fi
        done < <(sed -nE 's/^(source|patch)[0-9]*:[[:space:]]*([^[:space:]]+).*/\2/Ip' "${work}/expanded")
    done
done

# Lines for files no URL gives us (lookaside-only artifacts) stay as they are.
# So does any line the specs still declare, until its URL is hashed below.
declare -A line_of=()
if [[ -f "$sources_file" ]]; then
    while IFS= read -r line; do
        if [[ "$line" =~ ^SHA512\ \((.+)\)\ =\ [0-9a-f]{128}$ ]] \
            || [[ "$line" =~ ^[0-9a-f]{32}\ \ (.+)$ ]]; then
            name="${BASH_REMATCH[1]}"
            [[ -z "${declared[$name]:-}" ]] || line_of["$name"]="$line"
        fi
    done < "$sources_file"
fi

for name in "${!url_of[@]}"; do
    url="${url_of[$name]}"
    file="${work}/files/${name}"
    fetch -o "$file" "${url%%#*}" || die "cannot fetch ${url}"
    sha512="$(sha512sum "$file" | cut -d' ' -f1)"
    checked=""

    # A 404 means Fedora never uploaded this name; anything it did upload
    # under this name must be the same bytes. Except our own release assets:
    # we generate those vendor archives, and Fedora generates its own.
    package="$(basename "$pkg_dir")"
    if [[ "$url" != https://github.com/tuna-os/tunaos-packages/* ]] \
        && listing="$(fetch "${LOOKASIDE}/${package}/${name}/sha512/" 2>/dev/null)"; then
        if grep -qF "$sha512" <<< "$listing"; then
            checked="Fedora lookaside"
        elif [[ "${line_of[$name]:-}" =~ ([0-9a-f]{128})$ ]] \
            && grep -qF "${BASH_REMATCH[1]}" <<< "$listing"; then
            # The URL is a moving ref and Fedora pins one state of it. The
            # build takes the pinned copy from the lookaside, so keep the pin.
            echo "kept      ${name} (the URL has moved on; pinned to the Fedora lookaside copy)"
            continue
        else
            die "${name}: ${url} serves sha512 ${sha512}, which is not what the Fedora lookaside holds"
        fi
    fi
    if [[ "$url" == https://download.gnome.org/* ]]; then
        sums="$(fetch "${url%.tar.*}.sha256sum")" || die "cannot fetch the .sha256sum of ${url}"
        grep -qE "^$(sha256sum "$file" | cut -d' ' -f1)[[:space:]]+\*?${name//./\\.}\$" <<< "$sums" \
            || die "${name}: ${url} does not match its .sha256sum"
        checked="${checked:+${checked}, }download.gnome.org sha256sum"
    fi

    line_of["$name"]="SHA512 (${name}) = ${sha512}"
    echo "recorded  ${name} (${checked:-no second source to compare with})"
done

if [[ ${#line_of[@]} -eq 0 ]]; then
    echo "nothing to record: no spec here fetches a file by URL"
    exit 0
fi
printf '%s\n' "${line_of[@]}" | LC_ALL=C sort > "$sources_file"
