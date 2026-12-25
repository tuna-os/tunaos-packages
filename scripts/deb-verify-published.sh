#!/usr/bin/env bash
# Install a deb wave from its signed flat repository and collect exact evidence.
# The receipt consumer binds this evidence to the gated ActionResult.
set -euo pipefail

packages=${PACKAGES:?PACKAGES is required}
url=${URL:?URL is required}
evidence=${EVIDENCE_DIR:?EVIDENCE_DIR is required}
keyring=${KEYRING:-/keys/tunaos-public.gpg}

case "$url" in
    http://127.0.0.1:8735/tideforge/*/) ;; # the GHCR shim (scripts/ghcr-repo-shim.sh)
    *) echo "unexpected served repository: $url" >&2; exit 1 ;;
esac
[ -s "$keyring" ] || { echo "missing pinned repository key: $keyring" >&2; exit 1; }
mkdir -p "$evidence"
rm -rf -- "${evidence:?}"/*

# Minimized images (ubuntu:26.04) ship /etc/dpkg/dpkg.cfg.d/excludes, which
# drops /usr/share/doc, man pages and .mo catalogues at unpack time. A real
# install keeps them, and deb-installed-payload.sh below compares every archive
# member with the installed root, so it failed with "missing installed file:
# usr/share/doc/tuna-desktop/nested-session.md.gz". Lift the exclusions before
# the published package is unpacked.
for dpkg_cfg in /etc/dpkg/dpkg.cfg.d/*; do
    if [ -f "$dpkg_cfg" ]; then
        sed -i -E '/^[[:space:]]*path-(exclude|include)([[:space:]]|=)/d' "$dpkg_cfg"
    fi
done
if grep -rqsE '^[[:space:]]*path-exclude' /etc/dpkg/dpkg.cfg /etc/dpkg/dpkg.cfg.d; then
    echo 'dpkg path-exclude still active; the installed payload cannot be complete' >&2
    exit 1
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y --no-install-recommends ca-certificates curl gpg gzip python3 libglib2.0-bin

printf 'deb [signed-by=%s] %s ./' "$keyring" "${url%/}" \
    > /etc/apt/sources.list.d/tideforge.list
printf 'Package: *\nPin: origin ""\nPin-Priority: 1001\n' \
    > /etc/apt/preferences.d/tideforge.pref
# Retry transient or rate-limited fetches (parallel waves hit the host at
# once): 3 attempts, 10s then 30s apart.
tideforge_attempt=1
while :; do
    tideforge_rc=0
    apt-get update > /tmp/tideforge-apt-update.log 2>&1 || tideforge_rc=$?
    cat /tmp/tideforge-apt-update.log
    if [ "$tideforge_rc" -eq 0 ] && ! grep -q 'Failed to fetch' /tmp/tideforge-apt-update.log; then
        break
    fi
    if [ "$tideforge_attempt" -ge 3 ]; then
        echo 'declared served index could not be fetched' >&2
        echo '--- apt errors (/tmp/tideforge-apt-update.log) ---' >&2
        grep -E 'Failed to fetch|Err:|W:|E:|Warning:|Error:' /tmp/tideforge-apt-update.log >&2 || true
        echo '--- apt version ---' >&2
        apt --version >&2 || true
        rm -f /tmp/probe-summary.log
        for probe_file in InRelease Release; do
            echo "--- probe: apt-helper download-file ${url%/}/${probe_file} ---" >&2
            rm -f "/tmp/probe-${probe_file}"
            probe_rc=0
            /usr/lib/apt/apt-helper -o Debug::Acquire::https=true -o Debug::Acquire::http=true download-file "${url%/}/${probe_file}" "/tmp/probe-${probe_file}" > "/tmp/probe-${probe_file}.log" 2>&1 || probe_rc=$?
            cat "/tmp/probe-${probe_file}.log" >&2 || true
            echo "probe exit status: $probe_rc" >&2
            probe_status=$(grep -E "^HTTP/[0-9.]+ [0-9]{3}" "/tmp/probe-${probe_file}.log" | tail -n 1 | tr -d "\r" | sed -e "s/^[[:space:]]*//" -e "s/[[:space:]]*\$//") || true
            probe_err=$(grep -E "^(Err|E):|Failed to fetch" "/tmp/probe-${probe_file}.log" | tail -n 1 | tr -d "\r" | sed -e "s/^[[:space:]]*//" -e "s/[[:space:]]*\$//") || true
            printf "%s\n" "published-index probe summary: ${url%/}/${probe_file} rc=${probe_rc} status=${probe_status:-none} err=${probe_err:-none}" >> /tmp/probe-summary.log
        done
        apt_err=$(grep -F "${url%/}" /tmp/tideforge-apt-update.log | grep -E "^(Err|E):|Failed to fetch" | tail -n 1 | tr -d "\r") || true
        printf "%s\n" "published-index apt summary: ${url%/} err=${apt_err:-none}" >> /tmp/probe-summary.log
        cat /tmp/probe-summary.log >&2 || true
        exit 1
    fi
    tideforge_wait=10
    [ "$tideforge_attempt" -eq 2 ] && tideforge_wait=30
    echo "WARN: served index fetch failed (attempt $tideforge_attempt/3); retrying in ${tideforge_wait}s" >&2
    sleep "$tideforge_wait"
    tideforge_attempt=$((tideforge_attempt + 1))
done

read -r -a package_names <<< "$packages"
[ "${#package_names[@]}" -gt 0 ] || { echo 'empty package list' >&2; exit 1; }
for package in "${package_names[@]}"; do
    [[ "$package" =~ ^[A-Za-z0-9][A-Za-z0-9+.-]*$ ]] || {
        echo "unsafe package name: $package" >&2
        exit 1
    }
done
apt-get install -y --no-install-recommends "${package_names[@]}"

# niri opens these with dlopen, so dh_shlibdeps cannot add them to its Depends.
# Check before any test tool is installed: the session smokes below bring
# libEGL themselves and would hide a missing dependency (#1271).
case " ${package_names[*]} " in
    *" niri "*)
        python3 - <<'PY'
import ctypes
import sys

missing = False
for library in ("libwayland-server.so.0", "libEGL.so.1"):
    try:
        ctypes.CDLL(library)
    except OSError as error:
        print(
            f"niri cannot load {library}: the niri deb must depend on the package that ships it ({error})",
            file=sys.stderr,
        )
        missing = True
sys.exit(1 if missing else 0)
PY
        ;;
esac

curl --fail --location --silent --show-error --retry 3 \
    "${url%/}/InRelease" -o "$evidence/InRelease"
# --no-options stops gpg from creating its home directory, and a clean
# container has none, so gpg would exit "Fatal: /root/.gnupg: directory does
# not exist" before it reports the signature (#951).
gnupg_home=$(mktemp -d)
gpg --homedir "$gnupg_home" --batch --no-options --no-default-keyring --keyring "$keyring" \
    --status-fd 1 --verify "$evidence/InRelease" \
    > "$evidence/signature-status.txt" 2> "$evidence/signature.stderr"
curl --fail --location --silent --show-error --retry 3 \
    "${url%/}/Packages.gz" -o "$evidence/Packages.gz"
gzip -dc "$evidence/Packages.gz" > "$evidence/Packages"

for package in "${package_names[@]}"; do
    observed="$evidence/$package"
    mkdir -p "$observed"
    version=$(dpkg-query -W -f='${Version}' "$package")
    installed_arch=$(dpkg-query -W -f='${Architecture}' "$package")
    fields=$(python3 - "$evidence/Packages" "$package" "$version" "$installed_arch" <<'PY'
import sys
from pathlib import Path

path, wanted_package, wanted_version, wanted_arch = sys.argv[1:]
rows = []
for raw in Path(path).read_text(encoding="utf-8").split("\n\n"):
    fields = {}
    for line in raw.splitlines():
        if line and not line[0].isspace() and ": " in line:
            key, value = line.split(": ", 1)
            fields[key] = value
    if (fields.get("Package"), fields.get("Version"), fields.get("Architecture")) == (
        wanted_package,
        wanted_version,
        wanted_arch,
    ):
        rows.append(fields)
if len(rows) != 1:
    raise SystemExit(
        f"expected one served Packages entry for {wanted_package} {wanted_version} {wanted_arch}, found {len(rows)}"
    )
entry = rows[0]
for key in ("Filename", "SHA256", "Size"):
    if not entry.get(key):
        raise SystemExit(f"served Packages entry lacks {key}")
print("\t".join(entry[key] for key in ("Filename", "SHA256", "Size")))
PY
)
IFS=$'\t' read -r filename expected_sha expected_size <<< "$fields"
case "$filename" in
    /*|../*|*/../*|*//*|*$'\n'*|*$'\t'*)
        echo "unsafe served filename: $filename" >&2
        exit 1
        ;;
esac
archive_name=${filename##*/}
[[ "$archive_name" =~ ^[A-Za-z0-9][A-Za-z0-9+_.~-]*\.deb$ ]] || {
    echo "unsafe served archive basename: $archive_name" >&2
    exit 1
}
[[ "$expected_sha" =~ ^[0-9a-f]{64}$ ]] || { echo 'invalid served SHA256' >&2; exit 1; }
[[ "$expected_size" =~ ^[0-9]+$ ]] || { echo 'invalid served size' >&2; exit 1; }
archive="$observed/$archive_name"
curl --fail --location --silent --show-error --retry 3 \
    "${url%/}/$filename" -o "$archive"
actual_sha=$(sha256sum "$archive" | awk '{print $1}')
actual_size=$(stat -c '%s' "$archive")
[ "$actual_sha" = "$expected_sha" ] || { echo "served bytes changed: $package" >&2; exit 1; }
[ "$actual_size" = "$expected_size" ] || { echo "served size changed: $package" >&2; exit 1; }

printf '%s\n' "Package: $package" "Version: $version" \
    "Architecture: $installed_arch" "Filename: $filename" \
    "SHA256: $actual_sha" "Size: $actual_size" > "$observed/index-entry.txt"
dpkg-deb -f "$archive" Package Version Architecture Depends > "$observed/package-info.txt"
dpkg-query -W -f='${binary:Package}\t${Version}\t${Architecture}\n' \
    | sort > "$observed/installed-packages.tsv"
bash /scripts/deb-installed-payload.sh "$archive" / "$observed/installed-payload.tsv"
# The archive basename, which is what the ActionResult names; the served
# pool/ path is in index-entry.txt. deb-verification-receipt.py matches this
# field against both and refused the full "pool/..." Filename.
printf '%s\t%s\t%s\t%s\t%s\t%s\n' \
    "$package" "$version" "$installed_arch" "$archive_name" "$actual_sha" "$actual_size" \
    > "$observed/installed.tsv"

if [ "$package" = tuna-desktop ]; then
    gsettings list-schemas > "$observed/installed-schemas.txt"
    command -v canberra-gtk-play > "$observed/canberra-command.txt"
    for sound in \
        /usr/share/sounds/freedesktop/stereo/bell.oga \
        /usr/share/sounds/freedesktop/stereo/audio-volume-change.oga; do
        test -s "$sound"
        printf '%s\n' "$sound" >> "$observed/sound-files.txt"
    done
fi
done

# cosmic-session depends on the whole desktop, so a wave that carries it can
# start one. Last, because a running session may write to the installed root.
if [[ " ${package_names[*]} " == *" cosmic-session "* ]]; then
    # The X11 libraries are for cosmic-comp's nested backend, which loads them
    # at run time; a real login uses KMS and does not need them.
    apt-get install -y --no-install-recommends xvfb dbus libegl1 libgl1-mesa-dri \
        libx11-xcb1 libxcursor1 libxi6 libxrandr2 libxkbcommon-x11-0
    bash /scripts/deb-cosmic-session-smoke.sh "$evidence/cosmic-session/smoke"
fi

# The same for a wave that carries niri. The X11 check inside runs only when
# the wave also installed xwayland-satellite.
if [[ " ${package_names[*]} " == *" niri "* ]]; then
    # The X11 libraries are for niri's nested backend, as above; x11-utils has
    # the xdpyinfo client.
    apt-get install -y --no-install-recommends xvfb dbus libegl1 libgl1-mesa-dri x11-utils \
        libx11-xcb1 libxcursor1 libxi6 libxrandr2 libxkbcommon-x11-0
    bash /scripts/deb-niri-session-smoke.sh "$evidence/niri-session/smoke"
fi
