#!/bin/bash
# Lay out the crate Sources of an Aurora recipe as a Cargo vendor directory and
# point CARGO_HOME at it, so cargo builds offline from the recorded archives.
#
#   cargo-vendor.sh <crates.list> <sources dir> <cargo home>
#
# crates.list lines: "registry <name> <version> <sha256>" or
# "git <name> <version> <sha256> <url> <rev>".
set -euo pipefail
list=$1 sources=$2 home=$3
vendor=$home/vendor
rm -rf "$home"
mkdir -p "$vendor"
git_sources=""
while read -r kind name version sha url rev; do
    case $kind in
        registry)
            archive=$sources/$name-$version.crate
            echo "$sha  $archive" | sha256sum -c --quiet -
            tar -xzf "$archive" -C "$vendor"
            printf '{"files":{},"package":"%s"}' "$sha" > "$vendor/$name-$version/.cargo-checksum.json"
            ;;
        git)
            archive=$sources/$name-$rev.tar.gz
            echo "$sha  $archive" | sha256sum -c --quiet -
            mkdir "$vendor/$name-$version"
            tar -xzf "$archive" -C "$vendor/$name-$version" --strip-components=1
            printf '{"files":{},"package":null}' > "$vendor/$name-$version/.cargo-checksum.json"
            git_sources+=$(printf '\n[source."git+%s?rev=%s"]\ngit = "%s"\nrev = "%s"\nreplace-with = "vendored"\n' "$url" "$rev" "$url" "$rev")
            git_sources+=$'\n'
            ;;
        '#'* | '') ;;
        *) echo "unknown crate kind: $kind" >&2; exit 1 ;;
    esac
done < "$list"
# -Zbuild-std resolves the standard library's own dependencies from the same
# replaced registry; rust-src ships them already vendored.
std_vendor=$(rustc --print sysroot)/lib/rustlib/src/rust/library/vendor
if [ -d "$std_vendor" ]; then
    for crate in "$std_vendor"/*/; do
        crate=${crate%/}
        [ -e "$vendor/${crate##*/}" ] || ln -s "$crate" "$vendor/${crate##*/}"
    done
fi
cat > "$home/config.toml" <<CONFIG
[source.crates-io]
replace-with = "vendored"

[source.vendored]
directory = "$vendor"
$git_sources
CONFIG
