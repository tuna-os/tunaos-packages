#!/usr/bin/env bash
# Start an installed COSMIC session headless and fail unless it stays up.
#
# Runs as root inside the throwaway container deb-verify-published.sh installed
# the served wave in. cosmic-session is started as start-cosmic's last line
# starts it; start-cosmic itself needs a systemd user manager, which a container
# has not got. cosmic-comp draws into Xvfb through its winit backend with
# llvmpipe, so no GPU or VM is needed.
#
# This proves the compositor, the session manager and the core shell clients
# run together. It does not prove greetd login, logind or real KMS output.
set -euo pipefail

evidence=${1:?usage: deb-cosmic-session-smoke.sh EVIDENCE_DIR}
start_timeout=${SMOKE_START_TIMEOUT:-90}
settle=${SMOKE_SETTLE_SECONDS:-15}
# What a user cannot do without: compositor, settings, panel, notifications,
# wallpaper, launcher and application library.
components=(cosmic-comp cosmic-settings-daemon cosmic-panel cosmic-notifications
    cosmic-bg cosmic-launcher cosmic-app-library)

mkdir -p "$evidence"
log="$evidence/session.log"
: > "$log"
runtime=$(mktemp -d)
chmod 700 "$runtime"
xvfb_pid='' session_pid=''

cleanup() {
    # The session is its own process group (setsid): its components outlive it.
    [ -z "$session_pid" ] || kill -KILL -- "-$session_pid" 2> /dev/null || true
    [ -z "$xvfb_pid" ] || kill "$xvfb_pid" 2> /dev/null || true
}
trap cleanup EXIT

fail() {
    echo "cosmic session smoke: $1" >&2
    echo "--- last session log lines ($log) ---" >&2
    tail -n 80 "$log" >&2 || true
    exit 1
}

# Print "NAME PID" for each component, or return 1 and print what is missing.
# The kernel cuts comm at 15 characters, so match argv[0] instead.
component_pids() {
    local name dir exe found missing=()
    for name in "${components[@]}"; do
        found=''
        for dir in /proc/[0-9]*; do
            exe=''
            IFS= read -r -d '' exe 2> /dev/null < "$dir/cmdline" || true
            if [ "${exe##*/}" = "$name" ]; then
                found="$found,${dir#/proc/}"
            fi
        done
        if [ -n "$found" ]; then echo "$name ${found#,}"; else missing+=("$name"); fi
    done
    [ "${#missing[@]}" -eq 0 ] || { echo "missing: ${missing[*]}"; return 1; }
}

# The wayland socket cosmic-comp opened in our private runtime directory.
wayland_socket() {
    local socket
    for socket in "$runtime"/wayland-*; do
        if [ -S "$socket" ]; then echo "${socket##*/}"; return 0; fi
    done
    return 1
}

exec 3> "$evidence/display"
Xvfb -displayfd 3 -screen 0 1280x800x24 -nolisten tcp > "$evidence/xvfb.log" 2>&1 &
xvfb_pid=$!
exec 3>&-
for _ in $(seq 1 30); do
    [ ! -s "$evidence/display" ] || break
    sleep 1
done
[ -s "$evidence/display" ] || fail 'Xvfb did not start'

# cosmic-session drops what its compositor prints, which is the one line that
# explains a failed start. It takes the compositor command as arguments, so
# start the same cosmic-comp with its output going to the log.
# shellcheck disable=SC2016
env -u WAYLAND_DISPLAY -u DBUS_SESSION_BUS_ADDRESS \
    DISPLAY=":$(cat "$evidence/display")" COSMIC_BACKEND=winit LIBGL_ALWAYS_SOFTWARE=1 \
    XDG_RUNTIME_DIR="$runtime" XDG_CURRENT_DESKTOP=COSMIC XDG_SESSION_DESKTOP=COSMIC \
    XDG_SESSION_TYPE=wayland DCONF_PROFILE=cosmic \
    setsid dbus-run-session -- cosmic-session \
    sh -c 'exec cosmic-comp >> "$0" 2>&1' "$log" >> "$log" 2>&1 &
session_pid=$!

deadline=$((SECONDS + start_timeout))
until socket=$(wayland_socket) && before=$(component_pids); do
    kill -0 "$session_pid" 2> /dev/null || fail 'cosmic-session exited during startup'
    if [ "$SECONDS" -ge "$deadline" ]; then
        fail "not up after ${start_timeout}s (socket: ${socket:-none}; ${before:-components not checked})"
    fi
    sleep 1
done

# cosmic-session restarts whatever crashes, so "running" is not enough: the
# same processes must still be there after the settle time.
sleep "$settle"
kill -0 "$session_pid" 2> /dev/null || fail 'cosmic-session exited after startup'
after=$(component_pids) || fail "a component died: ${after##*$'\n'}"
if [ "$before" != "$after" ]; then
    fail "a component restarted within ${settle}s: before [${before//$'\n'/; }] after [${after//$'\n'/; }]"
fi
printf '%s\n' "$after" > "$evidence/components.txt"

# One real client round trip: the compositor must answer and have an output.
XDG_RUNTIME_DIR="$runtime" WAYLAND_DISPLAY="$socket" \
    timeout 20 cosmic-randr list > "$evidence/outputs.txt" 2>> "$log" \
    || fail 'cosmic-randr could not query the compositor'
[ -s "$evidence/outputs.txt" ] || fail 'the compositor has no output'

echo "cosmic session smoke: ${#components[@]} components stable for ${settle}s on $socket"
