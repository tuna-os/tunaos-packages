"""The greetd-login gate must log in through greetd and notice every exit (#1521).

scripts/vm/boot-and-judge.sh needs a VM, so its CI job is the real proof. These
tests hold the parts that decide the verdict: greetd-login.py against a fake
greetd, judge-greetd-niri.sh against stub binaries, and the wiring of the two
workflows to the niri queue.
"""

import json
import os
import re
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
    """Run greetd-login.py against a greetd that gives these replies."""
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


def test_the_greeter_does_not_log_in_twice(tmp_path):
    (tmp_path / "attempted").touch()
    with pytest.raises(subprocess.TimeoutExpired) as waiting:
        run_greeter(tmp_path, [], timeout=2)
    assert b"not logging in again" in waiting.value.stdout


# --- the judge -------------------------------------------------------------

OUTPUTS = json.dumps({"Virtual-1": {"current_mode": 0, "logical": {"width": 1280}}})
GREETD = "ActiveState=active\nMainPID=700\nNRestarts=0\n"
SESSION = "Service=greetd\nClass=user\nType=wayland\nSeat=seat0\nState=active\n"


def run_judge(tmp_path, *, greetd=GREETD, session=SESSION, niri="echo 900", outputs=OUTPUTS, active=0):
    """Each value is a stub's output; `niri` is the body of the pgrep stub.

    A stub may read $CALLS, the number of its earlier calls.
    """
    stubs = tmp_path / "bin"
    stubs.mkdir()
    bodies = {
        "systemctl": f'case "$*" in\n'
        f'  "is-active --quiet greetd.service") exit {active} ;;\n'
        f'  "is-failed --quiet greetd.service") exit {int(not active)} ;;\n'
        f"  show*) {greetd if 'CALLS' in greetd else 'printf %s ' + repr(greetd)} ;;\nesac\n",
        "loginctl": 'case "$1" in\n'
        "  list-sessions) echo '1 0 root - 400 manager - no -'; echo '3 1000 gate seat0 800 user tty7 no -' ;;\n"
        f"  show-session) printf %s '{session}' ;;\nesac\n",
        "pgrep": niri + "\n",
        "find": 'for last; do :; done; echo "/run/user/1000/niri.wayland-1.900.sock"\n',
        "id": "echo 1000\n",
        "runuser": f"echo '{outputs}'\n",
        "journalctl": "exit 0\n",
        "sleep": "/usr/bin/env -i /bin/sleep 0.2\n",
    }
    for name, body in bodies.items():
        counter = tmp_path / f"{name}.calls"
        (stubs / name).write_text(
            f"#!/bin/bash\nCALLS=$(cat {counter} 2>/dev/null || echo 0)\necho $((CALLS + 1)) > {counter}\n{body}",
            encoding="utf-8",
        )
        (stubs / name).chmod(0o755)
    return subprocess.run(
        ["bash", str(VM / "judge-greetd-niri.sh")],
        capture_output=True,
        text=True,
        timeout=30,
        env={
            **os.environ,
            "PATH": f"{stubs}:{os.environ['PATH']}",
            "GATE_START_TIMEOUT": "2",
            "GATE_SETTLE_SECONDS": "2",
        },
    )


def test_a_stable_login_passes(tmp_path):
    result = run_judge(tmp_path)
    assert result.returncode == 0, result.stderr
    assert "stayed up for 2s in logind session 3" in result.stdout


@pytest.mark.parametrize(
    "broken, message",
    [
        ({"active": 3}, "greetd failed"),
        ({"niri": "exit 1"}, "no niri in a greetd login session"),
        # Another login path, or a session that is not on the seat, is no proof.
        ({"session": SESSION.replace("greetd", "sshd")}, "no niri in a greetd login session"),
        ({"session": SESSION.replace("wayland", "tty")}, "no niri in a greetd login session"),
        ({"niri": '[ "$CALLS" -lt 3 ] && echo 900'}, "niri (PID 900) exited"),
        ({"niri": '[ "$CALLS" -lt 3 ] && echo 900 || echo 901'}, "niri (PID 900) exited"),
        (
            {"greetd": 'echo "ActiveState=active"; echo "NRestarts=$((CALLS > 4))"'},
            "greetd exited",
        ),
        ({"outputs": "{}"}, "niri has no active output"),
        (
            {"outputs": json.dumps({"Virtual-1": {"current_mode": None, "logical": None}})},
            "niri has no active output",
        ),
    ],
)
def test_the_judge_fails_on_each_broken_part(tmp_path, broken, message):
    result = run_judge(tmp_path, **broken)
    assert result.returncode != 0, result.stdout
    assert message in result.stderr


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
