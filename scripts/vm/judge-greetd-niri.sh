#!/usr/bin/env bash
# Guest side: fail unless greetd logged the test user in and niri stays up in
# that logind session, on a KMS output.
#
# The user is the one provision-greetd-deb.sh made. greetd-login.py logs in once
# per boot, so a niri that exits stays gone and cannot be replaced by a new one.
set -euo pipefail

user=gate
start_timeout=${GATE_START_TIMEOUT:-180}
settle=${GATE_SETTLE_SECONDS:-60}

fail() {
    echo "greetd login: $1" >&2
    systemctl status greetd.service --no-pager >&2 || true
    loginctl list-sessions --no-pager >&2 || true
    journalctl -b --no-pager -n 80 >&2 || true
    exit 1
}

# greetd's PID and restart count: both must stay the same.
greetd_state() { systemctl show greetd.service -p ActiveState -p MainPID -p NRestarts | sort | paste -sd ' '; }

# The user's active graphical session that greetd opened on the seat.
login_session() {
    local id
    for id in $(loginctl list-sessions --no-legend | awk -v user="$user" '$3 == user { print $1 }'); do
        if [ "$(loginctl show-session "$id" -p Service -p Class -p Type -p Seat -p State | sort | paste -sd ' ')" \
            = 'Class=user Seat=seat0 Service=greetd State=active Type=wayland' ]; then
            echo "$id"
            return 0
        fi
    done
    return 1
}

niri_pid() { pgrep -o -u "$user" -x niri; }

# niri names its IPC socket niri.<wayland socket>.<its own PID>.sock.
ipc_socket() { find "/run/user/$(id -u "$user")" -maxdepth 1 -type s -name "niri.*.$1.sock" 2> /dev/null | grep .; }

deadline=$((SECONDS + start_timeout))
until systemctl is-active --quiet greetd.service && session=$(login_session) \
    && pid=$(niri_pid) && socket=$(ipc_socket "$pid"); do
    ! systemctl is-failed --quiet greetd.service || fail 'greetd failed'
    [ "$SECONDS" -lt "$deadline" ] || fail "no niri in a greetd login session after ${start_timeout}s"
    sleep 2
done
greetd=$(greetd_state)
echo "greetd login: session $session, niri PID $pid; watching for ${settle}s ($greetd)"

deadline=$((SECONDS + settle))
while [ "$SECONDS" -lt "$deadline" ]; do
    sleep 5
    [ "$(greetd_state)" = "$greetd" ] || fail "greetd exited: was '$greetd', is '$(greetd_state)'"
    [ "$(niri_pid)" = "$pid" ] || fail "niri (PID $pid) exited"
    [ "$(login_session)" = "$session" ] || fail "login session $session ended"
done

# The compositor must answer, and drive a real connector with a mode set.
outputs=$(runuser -u "$user" -- env NIRI_SOCKET="$socket" timeout 20 niri msg --json outputs) \
    || fail 'niri does not answer its IPC'
echo "$outputs"
python3 -c '
import json, sys
outputs = json.loads(sys.argv[1])
sys.exit(not any(o["current_mode"] is not None and o["logical"] for o in outputs.values()))
' "$outputs" || fail 'niri has no active output'

loginctl show-session "$session" --no-pager
echo "greetd login: niri stayed up for ${settle}s in logind session $session"
