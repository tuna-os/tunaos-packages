"""The greetd-login gate must log in through greetd and notice every exit (#1521).

The gate needs a VM, so its CI job is the real proof. These tests hold the parts
that decide the verdict: greetd-login.py against a fake greetd,
judge-greetd-niri.sh and boot-and-judge.sh against stub binaries, and the wiring
of the two workflows to the niri queue.
"""

import json
import os
import re
import shlex
import socket
import struct
import subprocess
import sys
import threading
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
VM = ROOT / "scripts" / "vm"
WORKFLOWS = ROOT / ".github" / "workflows"
SUCCESS = {"type": "success"}
PASSWORD_PROMPT = {"type": "auth_message", "auth_message_type": "secret", "auth_message": "Password: "}


# --- the greeter -----------------------------------------------------------


def run_greeter(tmp_path, replies, timeout=20):
    """Run greetd-login.py against a greetd that gives these replies; None hangs up."""
    sessions = tmp_path / "sessions"
    sessions.mkdir(exist_ok=True)
    (sessions / "niri.desktop").write_text(
        "[Desktop Entry]\nName=Niri\nExec=niri-session\nDesktopNames=niri\n", encoding="utf-8"
    )
    credentials = tmp_path / "credentials"
    credentials.write_text("gate\nsecret\nniri\n", encoding="utf-8")
    received = []
    server = socket.socket(socket.AF_UNIX)
    server.bind(str(tmp_path / "greetd.sock"))
    server.listen()

    def serve():
        connection, _ = server.accept()
        with connection:
            for reply in replies:
                header = connection.recv(4, socket.MSG_WAITALL)
                if len(header) < 4:
                    return
                (size,) = struct.unpack("=I", header)
                received.append(json.loads(connection.recv(size, socket.MSG_WAITALL)))
                if reply is None:
                    return
                payload = json.dumps(reply).encode()
                connection.sendall(struct.pack("=I", len(payload)) + payload)

    threading.Thread(target=serve, daemon=True).start()
    try:
        result = subprocess.run(
            [sys.executable, str(VM / "greetd-login.py"), str(credentials)],
            capture_output=True,
            text=True,
            timeout=timeout,
            env={
                **os.environ,
                "GREETD_SOCK": str(tmp_path / "greetd.sock"),
                "GREETD_LOGIN_MARKER": str(tmp_path / "attempted"),
                "GREETD_LOGIN_SESSIONS": str(sessions),
            },
        )
    finally:
        server.close()
    return result, received


def test_the_greeter_authenticates_and_starts_the_session_entry(tmp_path):
    info = {"type": "auth_message", "auth_message_type": "info", "auth_message": "hello"}
    result, received = run_greeter(tmp_path, [info, PASSWORD_PROMPT, SUCCESS, SUCCESS])
    assert result.returncode == 0, result.stderr
    assert received == [
        {"type": "create_session", "username": "gate"},
        {"type": "post_auth_message_response", "response": None},
        {"type": "post_auth_message_response", "response": "secret"},
        {
            "type": "start_session",
            "cmd": ["niri-session"],
            "env": ["XDG_SESSION_TYPE=wayland", "XDG_SESSION_DESKTOP=niri", "XDG_CURRENT_DESKTOP=niri"],
        },
    ]
    assert "secret" not in result.stdout.replace("PAM secret", "")


def test_a_refused_login_starts_no_session(tmp_path):
    refusal = {"type": "error", "error_type": "auth_error", "description": "no"}
    result, received = run_greeter(tmp_path, [PASSWORD_PROMPT, refusal])
    assert result.returncode != 0
    assert [message["type"] for message in received] == ["create_session", "post_auth_message_response"]


@pytest.mark.parametrize(
    "last_reply, message",
    [
        ({"type": "error", "error_type": "error", "description": "no"}, "session refused"),
        (None, "greetd closed the connection"),
    ],
)
def test_a_session_that_greetd_does_not_start_is_an_error(tmp_path, last_reply, message):
    result, _ = run_greeter(tmp_path, [PASSWORD_PROMPT, SUCCESS, last_reply])
    assert result.returncode != 0
    assert message in result.stderr


def test_the_greeter_does_not_log_in_twice(tmp_path):
    (tmp_path / "attempted").touch()
    with pytest.raises(subprocess.TimeoutExpired) as waiting:
        run_greeter(tmp_path, [], timeout=2)
    assert b"not logging in again" in waiting.value.stdout


# --- the judge -------------------------------------------------------------

OUTPUTS = json.dumps({"Virtual-1": {"current_mode": 0, "logical": {"width": 1280}}})
GREETD = "ActiveState=active\nMainPID=700\nNRestarts=0\n"
SESSION = "Service=greetd\nClass=user\nType=wayland\nSeat=seat0\nState=active\n"
SOCKET = "/run/user/1000/niri.wayland-1.900.sock"


def write_stubs(directory, bodies):
    """Write one bash stub per name. Its body may read $CALLS, the number of its earlier calls."""
    directory.mkdir()
    for name, body in bodies.items():
        counter = directory / f"{name}.calls"
        (directory / name).write_text(
            f"#!/bin/bash\nCALLS=$(cat {counter} 2>/dev/null || echo 0)\necho $((CALLS + 1)) > {counter}\n{body}\n",
            encoding="utf-8",
        )
        (directory / name).chmod(0o755)


def printf(text):
    return f"printf %s {shlex.quote(text)}"


def from_call(calls, before, after):
    """A stub body that changes its output after this many calls."""
    return f'if [ "$CALLS" -lt {calls} ]; then {before}; else {after}; fi'


def run_judge(
    tmp_path,
    *,
    settle=2,
    active=0,
    greetd=printf(GREETD),
    session=printf(SESSION),
    niri="echo 900",
    ipc_socket=f"echo {SOCKET}",
    outputs=printf(OUTPUTS),
):
    """`active` is the exit status of `systemctl is-active`; the other stubs are bash bodies."""
    stubs = tmp_path / "bin"
    write_stubs(
        stubs,
        {
            "systemctl": f'''case "$*" in
  "is-active --quiet greetd.service") exit {active} ;;
  "is-failed --quiet greetd.service") exit {int(not active)} ;;
  show*) {greetd} ;;
esac''',
            "loginctl": f'''case "$1" in
  list-sessions) echo '1 0 root - 400 manager - no -'; echo '3 1000 gate seat0 800 user tty7 no -' ;;
  show-session) {session} ;;
esac''',
            "pgrep": niri,
            "find": ipc_socket,
            "id": "echo 1000",
            "runuser": outputs,
            "journalctl": "exit 0",
            "sleep": "exec /bin/sleep 0.2",
        },
    )
    return subprocess.run(
        ["bash", str(VM / "judge-greetd-niri.sh")],
        capture_output=True,
        text=True,
        timeout=60,
        env={
            **os.environ,
            "PATH": f"{stubs}:{os.environ['PATH']}",
            "GATE_START_TIMEOUT": "2",
            "GATE_SETTLE_SECONDS": str(settle),
        },
    )


def test_a_stable_login_passes(tmp_path):
    result = run_judge(tmp_path)
    assert result.returncode == 0, result.stderr
    assert "stayed up for 2s in logind session 3" in result.stdout


NO_LOGIN = "no niri in a greetd login session"


@pytest.mark.parametrize(
    "broken, message",
    [
        ({"active": 3}, "greetd failed"),
        ({"niri": "exit 1"}, NO_LOGIN),
        ({"ipc_socket": "exit 0"}, NO_LOGIN),
        # Another login path, or a session that is not on the seat, is no proof.
        ({"session": printf(SESSION.replace("greetd", "sshd"))}, NO_LOGIN),
        ({"session": printf(SESSION.replace("Class=user", "Class=greeter"))}, NO_LOGIN),
        ({"session": printf(SESSION.replace("wayland", "tty"))}, NO_LOGIN),
        ({"session": printf(SESSION.replace("seat0", ""))}, NO_LOGIN),
        ({"session": printf(SESSION.replace("active", "closing"))}, NO_LOGIN),
        # A compositor that still runs but hangs, or that answers without an output.
        ({"outputs": "exit 124"}, "niri does not answer its IPC"),
        ({"outputs": printf("{}")}, "niri has no active output"),
        ({"outputs": printf(OUTPUTS.replace('"current_mode": 0', '"current_mode": null'))}, "niri has no active output"),
        ({"outputs": printf(json.dumps({"Virtual-1": {"current_mode": 0, "logical": None}}))}, "niri has no active output"),
    ],
)
def test_the_judge_fails_on_each_broken_part(tmp_path, broken, message):
    result = run_judge(tmp_path, **broken)
    assert result.returncode != 0, result.stdout
    assert message in result.stderr


@pytest.mark.parametrize(
    "broken, message",
    [
        ({"niri": from_call(2, "echo 900", "exit 1")}, "niri (PID 900) exited"),
        ({"niri": from_call(2, "echo 900", "echo 901")}, "niri (PID 900) exited"),
        ({"greetd": from_call(3, printf(GREETD), printf(GREETD.replace("active", "failed")))}, "greetd exited"),
        ({"greetd": from_call(3, printf(GREETD), printf(GREETD.replace("700", "701")))}, "greetd exited"),
        ({"greetd": from_call(3, printf(GREETD), printf(GREETD.replace("NRestarts=0", "NRestarts=1")))}, "greetd exited"),
        (
            {"session": from_call(4, printf(SESSION), printf(SESSION.replace("active", "closing")))},
            "login session 3 ended",
        ),
    ],
)
def test_the_judge_notices_a_change_after_the_login(tmp_path, broken, message):
    """Each part is good at the login and in the first pass, and breaks in the second.

    The judge stops at the fault, so the long settle time costs nothing. It
    keeps a slow machine from ending the watch before the second pass.
    """
    result = run_judge(tmp_path, settle=20, **broken)
    assert "watching for 20s" in result.stdout, result.stderr
    assert result.returncode != 0, result.stdout
    assert message in result.stderr


# --- the harness -----------------------------------------------------------


@pytest.mark.parametrize("verdict", [0, 1])
def test_the_harness_returns_the_verdict_and_keeps_the_journal(tmp_path, verdict):
    boot_id = tmp_path / "boot_id"
    boot_id.write_text("first", encoding="utf-8")
    write_stubs(
        tmp_path / "bin",
        {
            "ssh": f'''case "$*" in
  *boot_id) cat {boot_id} ;;
  *"systemctl reboot") echo second > {boot_id} ;;
  *"journalctl "*) echo "the journal of the $(cat {boot_id}) boot" ;;
  *judge.sh) echo judged; exit {verdict} ;;
  *"tar -C"* | *repo-key.asc*) cat > /dev/null ;;
esac''',
            "ssh-keygen": 'for path; do :; done; touch "$path" "$path.pub"',
            "xorriso": "exit 0",
            "qemu-img": "exit 0",
            "Xvfb": "echo 99 >&3; exec sleep 60",
            "qemu-system-x86_64": "exec sleep 60",
        },
    )
    evidence = tmp_path / "evidence"
    result = subprocess.run(
        ["bash", str(VM / "boot-and-judge.sh")],
        capture_output=True,
        text=True,
        timeout=60,
        env={
            **os.environ,
            "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}",
            "IMAGE": str(tmp_path / "image.qcow2"),
            "PROVISION": "provision.sh",
            "JUDGE": "judge.sh",
            "EVIDENCE_DIR": str(evidence),
        },
    )
    assert (result.returncode == 0) == (verdict == 0), result.stderr
    assert (evidence / "judge.log").read_text(encoding="utf-8") == "judged\n"
    assert (evidence / "journal.txt").read_text(encoding="utf-8") == "the journal of the second boot\n"


# --- the wiring ------------------------------------------------------------


def workflow(name):
    document = yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))
    # YAML 1.1 reads the key `on` as true.
    return document, document[True]


def test_the_gate_covers_the_debian_roots_of_the_niri_queue():
    document, _ = workflow("greetd-login-gate.yml")
    payload = document["jobs"]["debian-sid-niri"]["with"]
    queue = yaml.safe_load((ROOT / "manifests/target-queues/niri.yaml").read_text(encoding="utf-8"))
    debian = queue["queues"]["debian"]
    assert "greetd-login" in debian["gates"]
    assert set(payload["packages"].split() + payload["archive_packages"].split()) == set(debian["roots"])
    for script in (payload["provision"], payload["judge"]):
        assert (ROOT / script).is_file()


def test_the_harness_keeps_the_journal_after_a_failure_and_holds_no_secret():
    document, triggers = workflow("vm-boot-and-judge.yml")
    assert list(triggers) == ["workflow_call"]
    assert document["permissions"] == {"contents": "read"}
    upload = document["jobs"]["judge"]["steps"][-1]
    assert upload["uses"].startswith("actions/upload-artifact@")
    assert upload["if"] == "always()"
    for name in ("vm-boot-and-judge.yml", "greetd-login-gate.yml"):
        assert not re.search(r"\bsecrets(\.\w|:|\[)", (WORKFLOWS / name).read_text(encoding="utf-8"))
