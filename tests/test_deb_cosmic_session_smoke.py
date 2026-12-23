"""A published COSMIC wave must start a session, not only install (#1259).

manifests/target-queues/cosmic.yaml declares cosmic-session-smoke for the deb
targets and nothing ran it. deb-verify-published.sh now runs
deb-cosmic-session-smoke.sh for a wave that carries cosmic-session. These tests
run the script against stub binaries: it must pass on a stable session and fail
on each way a session can be broken, including a component that crash-loops,
which cosmic-session hides by restarting it.
"""

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SMOKE = ROOT / "scripts" / "deb-cosmic-session-smoke.sh"
VERIFY = ROOT / "scripts" / "deb-verify-published.sh"

COMPONENTS = [
    "cosmic-comp",
    "cosmic-settings-daemon",
    "cosmic-panel",
    "cosmic-notifications",
    "cosmic-bg",
    "cosmic-launcher",
    "cosmic-app-library",
]

# Xvfb writes the display number it chose to the fd it is given.
XVFB = 'echo 99 >&"$2"\nexec sleep 60\n'
DBUS_RUN_SESSION = 'shift\nexec "$@"\n'
SOCKET = (
    "python3 -c 'import os, socket; "
    'socket.socket(socket.AF_UNIX).bind(os.environ["XDG_RUNTIME_DIR"] + "/wayland-1")\'\n'
)


def session(components=COMPONENTS, extra=""):
    starts = "".join(f"(exec -a {name} sleep 60) &\n" for name in components)
    return f"trap 'kill $(jobs -p)' EXIT TERM\n{SOCKET}{starts}{extra}wait\n"


def run_smoke(tmp_path, session_script, randr="echo WINIT-0\n"):
    # Short: a unix socket path has to fit in 108 bytes.
    stubs = tmp_path / "bin"
    stubs.mkdir()
    for name, body in {
        "Xvfb": XVFB,
        "dbus-run-session": DBUS_RUN_SESSION,
        "cosmic-session": session_script,
        "cosmic-randr": randr,
    }.items():
        (stubs / name).write_text("#!/usr/bin/env bash\n" + body, encoding="utf-8")
        (stubs / name).chmod(0o755)
    evidence = tmp_path / "evidence"
    result = subprocess.run(
        ["bash", str(SMOKE), str(evidence)],
        capture_output=True,
        text=True,
        timeout=60,
        env={
            **os.environ,
            "PATH": f"{stubs}:{os.environ['PATH']}",
            "SMOKE_START_TIMEOUT": "4",
            "SMOKE_SETTLE_SECONDS": "3",
        },
    )
    return result, evidence


def test_a_stable_session_passes_and_leaves_evidence(tmp_path):
    result, evidence = run_smoke(tmp_path, session())

    assert result.returncode == 0, result.stderr
    recorded = (evidence / "components.txt").read_text(encoding="utf-8").splitlines()
    assert [line.split()[0] for line in recorded] == COMPONENTS
    assert (evidence / "outputs.txt").read_text(encoding="utf-8") == "WINIT-0\n"


@pytest.mark.parametrize("absent", ["cosmic-comp", "cosmic-launcher"])
def test_a_component_that_never_starts_fails_by_name(tmp_path, absent):
    result, _ = run_smoke(tmp_path, session([c for c in COMPONENTS if c != absent]))

    assert result.returncode != 0
    assert f"missing: {absent}" in result.stderr


def test_a_crash_looping_component_fails(tmp_path):
    rest = [c for c in COMPONENTS if c != "cosmic-panel"]
    loop = "(while :; do (exec -a cosmic-panel sleep 1.5); done) &\n"
    result, _ = run_smoke(tmp_path, session(rest, loop))

    assert result.returncode != 0
    assert "a component restarted" in result.stderr or "a component died" in result.stderr


def test_a_session_that_exits_fails_with_its_log(tmp_path):
    result, _ = run_smoke(tmp_path, "echo 'no EGL display' >&2\nexit 1\n")

    assert result.returncode != 0
    assert "cosmic-session exited during startup" in result.stderr
    assert "no EGL display" in result.stderr


@pytest.mark.parametrize("randr", ["exit 1\n", "exit 0\n"])
def test_a_compositor_without_an_output_fails(tmp_path, randr):
    result, _ = run_smoke(tmp_path, session(), randr)

    assert result.returncode != 0
    assert "compositor" in result.stderr


@pytest.mark.parametrize(
    ("packages", "runs"),
    [
        ("cosmic-comp cosmic-launcher cosmic-session", True),
        ("cosmic-session", True),
        ("cosmic-comp cosmic-settings", False),
        ("tuna-desktop", False),
    ],
)
def test_published_verify_smokes_only_a_wave_with_the_session(tmp_path, packages, runs):
    text = VERIFY.read_text(encoding="utf-8")
    marker = 'if [[ " ${package_names[*]} " == *" cosmic-session "* ]]; then\n'
    assert marker in text, "deb-verify-published.sh never runs the session smoke"
    start = text.index(marker)
    # After the payload checks: starting the session may write to the root
    # those checks compare with the archives.
    assert start > text.index("deb-installed-payload.sh")
    block = text[start : text.index("\nfi\n", start) + len("\nfi\n")]
    script = (
        'set -euo pipefail\napt-get() { echo "apt-get $*"; }\nbash() { echo "bash $*"; }\n'
        f'evidence=/evidence\nread -r -a package_names <<< "{packages}"\n{block}'
    )

    result = subprocess.run(["bash", "-c", script], capture_output=True, text=True)

    assert result.returncode == 0, result.stderr
    smoked = "bash /scripts/deb-cosmic-session-smoke.sh /evidence/cosmic-session/smoke" in result.stdout
    assert smoked is runs
