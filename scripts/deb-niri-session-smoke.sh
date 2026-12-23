#!/usr/bin/env bash
# Start an installed Niri session headless and fail unless it stays up.
#
# Runs as root inside the throwaway container deb-verify-published.sh installed
# the served wave in. niri draws into Xvfb through its winit backend with
# llvmpipe, so no GPU or VM is needed. It is started without --session, which
# needs a systemd user manager that a container has not got.
#
# This proves the session files are installed, the compositor stays up and
# answers its IPC, and X11 clients work through xwayland-satellite. It does not
# prove greetd login, logind, real KMS output or the DMS shell UI.
set -euo pipefail

evidence=${1:?usage: deb-niri-session-smoke.sh EVIDENCE_DIR}
start_timeout=${SMOKE_START_TIMEOUT:-90}
settle=${SMOKE_SETTLE_SECONDS:-15}
x11_timeout=${SMOKE_X11_TIMEOUT:-60}
# Where the installed session files are looked up; only the tests change it.
root=${SMOKE_ROOT:-}

mkdir -p "$evidence"
log="$evidence/session.log"
: > "$log"
runtime=$(mktemp -d)
chmod 700 "$runtime"
xvfb_pid='' session_pid=''

cleanup() {
    # The session is its own process group (setsid): its children outlive it.
    [ -z "$session_pid" ] || kill -KILL -- "-$session_pid" 2> /dev/null || true
    [ -z "$xvfb_pid" ] || kill "$xvfb_pid" 2> /dev/null || true
}
trap cleanup EXIT

fail() {
    echo "niri session smoke: $1" >&2
    echo "--- last session log lines ($log) ---" >&2
    tail -n 80 "$log" >&2 || true
    exit 1
}

# niri names its IPC socket niri.<wayland socket>.<its own PID>.sock.
ipc_socket() {
    local socket
    for socket in "$runtime"/niri.*.sock; do
        if [ -S "$socket" ]; then echo "$socket"; return 0; fi
    done
    return 1
}

# An xwayland-satellite of this session, told apart by our runtime directory.
# The kernel cuts comm at 15 characters, so match argv[0] instead.
satellite_running() {
    local dir exe
    for dir in /proc/[0-9]*; do
        exe=''
        IFS= read -r -d '' exe 2> /dev/null < "$dir/cmdline" || true
        if [ "${exe##*/}" = xwayland-satellite ] \
            && grep -qzxF "XDG_RUNTIME_DIR=$runtime" "$dir/environ" 2> /dev/null; then
            return 0
        fi
    done
    return 1
}

# The binary alone is not a session: a display manager needs the entry and the
# launcher, and the launcher needs the user units.
niri --help > "$evidence/niri-help.txt" 2>> "$log" || fail 'niri --help failed'
[ -x "$root/usr/bin/niri-session" ] || fail 'missing executable: /usr/bin/niri-session'
for asset in \
    /usr/share/wayland-sessions/niri.desktop \
    /usr/share/xdg-desktop-portal/niri-portals.conf \
    /usr/lib/systemd/user/niri.service \
    /usr/lib/systemd/user/niri-shutdown.target; do
    [ -f "$root$asset" ] || fail "missing session file: $asset"
done

exec 3> "$evidence/display"
Xvfb -displayfd 3 -screen 0 1280x800x24 -nolisten tcp > "$evidence/xvfb.log" 2>&1 &
xvfb_pid=$!
exec 3>&-
for _ in $(seq 1 30); do
    [ ! -s "$evidence/display" ] || break
    sleep 1
done
[ -s "$evidence/display" ] || fail 'Xvfb did not start'
xvfb_display=":$(cat "$evidence/display")"

# With no config given, niri writes and loads its default one, which starts
# programs this container does not have.
config="$runtime/config.kdl"
printf 'hotkey-overlay {\n    skip-at-startup\n}\n' > "$config"

env -u WAYLAND_DISPLAY -u WAYLAND_SOCKET -u DBUS_SESSION_BUS_ADDRESS \
    DISPLAY="$xvfb_display" LIBGL_ALWAYS_SOFTWARE=1 XDG_RUNTIME_DIR="$runtime" \
    XDG_CURRENT_DESKTOP=niri XDG_SESSION_TYPE=wayland \
    setsid dbus-run-session -- niri -c "$config" >> "$log" 2>&1 &
session_pid=$!

deadline=$((SECONDS + start_timeout))
until socket=$(ipc_socket); do
    kill -0 "$session_pid" 2> /dev/null || fail 'niri exited during startup'
    [ "$SECONDS" -lt "$deadline" ] || fail "no IPC socket after ${start_timeout}s"
    sleep 1
done
niri_pid=${socket%.sock}
niri_pid=${niri_pid##*.}

sleep "$settle"
kill -0 "$niri_pid" 2> /dev/null || fail "niri (PID $niri_pid) died within ${settle}s"

# One real client round trip: the compositor must answer and have an output.
NIRI_SOCKET="$socket" timeout 20 niri msg --json outputs \
    > "$evidence/outputs.json" 2>> "$log" || fail 'niri msg could not query the compositor'
python3 -c 'import json, sys; sys.exit(not json.load(open(sys.argv[1])))' \
    "$evidence/outputs.json" 2>> "$log" || fail 'niri reports no output'

if command -v xwayland-satellite > /dev/null; then
    # niri spawns the client, so it gets the DISPLAY niri exports, and its
    # connection is what makes niri start xwayland-satellite.
    client="$evidence/xdpyinfo.txt"
    # shellcheck disable=SC2016
    NIRI_SOCKET="$socket" timeout 20 niri msg action spawn -- sh -c \
        'echo "${DISPLAY-}" > "$1.display"; xdpyinfo > "$1" 2>&1 && touch "$1.ok"' sh "$client" \
        >> "$log" 2>&1 || fail 'niri msg could not spawn an X11 client'
    deadline=$((SECONDS + x11_timeout))
    until [ -e "$client.ok" ]; do
        if [ "$SECONDS" -ge "$deadline" ]; then
            cat "$client" >> "$log" 2> /dev/null || true
            fail "the X11 client did not succeed within ${x11_timeout}s (DISPLAY: $(cat "$client.display" 2> /dev/null || true))"
        fi
        sleep 1
    done
    niri_display=$(cat "$client.display")
    printf '%s\n' "xvfb $xvfb_display" "niri $niri_display" > "$evidence/displays.txt"
    # On Xvfb's own display the client would pass without the satellite.
    [ "${niri_display%.*}" != "$xvfb_display" ] || fail "the X11 client used Xvfb's own display $xvfb_display"
    satellite_running || fail 'the X11 client ran with no xwayland-satellite process'
    kill -0 "$niri_pid" 2> /dev/null || fail 'niri died while running the X11 client'
    x11="X11 client ran on $niri_display"
else
    x11='X11 check skipped: xwayland-satellite is not installed'
fi

echo "niri session smoke: niri stable for ${settle}s on ${socket##*/}; $x11"
