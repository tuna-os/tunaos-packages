"""A published Niri wave must start a session, not only install (#1271).

manifests/target-queues/niri.yaml declares niri-session-smoke for the deb
targets and nothing ran it. deb-verify-published.sh now runs
deb-niri-session-smoke.sh for a wave that carries niri. These tests run the
script against stub binaries: it must pass on a session that stays up, answers
its IPC and runs an X11 client, and fail on each way one of those can break.
"""

import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SMOKE = ROOT / "scripts" / "deb-niri-session-smoke.sh"
VERIFY = ROOT / "scripts" / "deb-verify-published.sh"

ASSETS = [
    "usr/bin/niri-session",
    "usr/share/wayland-sessions/niri.desktop",
    "usr/share/xdg-desktop-portal/niri-portals.conf",
    "usr/lib/systemd/user/niri.service",
    "usr/lib/systemd/user/niri-shutdown.target",
]

# Xvfb writes the display number it chose to the fd it is given.
XVFB = 'echo 99 >&"$2"\nexec sleep 60\n'
DBUS_RUN_SESSION = 'shift\nexec "$@"\n'
# The compositor: open the IPC socket named after our own PID, then stay up.
COMPOSITOR = (
    "python3 -c 'import os, socket, sys; "
    'socket.socket(socket.AF_UNIX).bind(os.environ["XDG_RUNTIME_DIR"] + sys.argv[1])\' '
    '"/niri.wayland-1.$$.sock"\n'
)
STAY_UP = "exec -a niri sleep 60\n"
OUTPUTS = json.dumps({"winit": {"name": "winit"}})
# Like niri: X11 clients go to the satellite, which starts on first use.
SPAWN = (
    'export XDG_RUNTIME_DIR="${NIRI_SOCKET%/*}"\n'
    "(exec -a xwayland-satellite sleep 5) > /dev/null 2>&1 &\n"
    'DISPLAY=:1 "$@" > /dev/null 2>&1 &\n'
)


def niri(compositor=COMPOSITOR + STAY_UP, outputs=OUTPUTS, spawn=SPAWN):
    return f"""case "$1" in
    --help) echo usage ;;
    msg)
        [ -S "$NIRI_SOCKET" ] || exit 1
        case "$*" in
            "msg --json outputs") echo '{outputs}' ;;
            "msg action spawn -- "*) shift 4
                {spawn} ;;
            *) exit 2 ;;
        esac ;;
    -c) [ -s "$2" ] || exit 3
        [ -z "${{WAYLAND_DISPLAY+set}}" ] || exit 4
        [ "$DISPLAY" = :99 ] || exit 5
        {compositor} ;;
    *) exit 2 ;;
esac
"""


def run_smoke(tmp_path, niri_script, satellite=True, xdpyinfo="echo screens\n", missing=None):
    stubs = tmp_path / "bin"
    stubs.mkdir()
    commands = {
        "Xvfb": XVFB,
        "dbus-run-session": DBUS_RUN_SESSION,
        "niri": niri_script,
        "xdpyinfo": xdpyinfo,
    }
    if satellite:
        commands["xwayland-satellite"] = "exit 0\n"
    for name, body in commands.items():
        (stubs / name).write_text("#!/usr/bin/env bash\n" + body, encoding="utf-8")
        (stubs / name).chmod(0o755)
    root = tmp_path / "root"
    for asset in ASSETS:
        if asset != missing:
            (root / asset).parent.mkdir(parents=True, exist_ok=True)
            (root / asset).write_text("asset\n", encoding="utf-8")
            (root / asset).chmod(0o755)
    evidence = tmp_path / "evidence"
    result = subprocess.run(
        ["bash", str(SMOKE), str(evidence)],
        capture_output=True,
        text=True,
        timeout=60,
        env={
            **os.environ,
            "PATH": f"{stubs}:{os.environ['PATH']}",
            # The caller's own session must not leak into the nested one.
            "WAYLAND_DISPLAY": "wayland-host",
            "SMOKE_ROOT": str(root),
            "SMOKE_START_TIMEOUT": "4",
            "SMOKE_SETTLE_SECONDS": "2",
            "SMOKE_X11_TIMEOUT": "3",
        },
    )
    return result, evidence


def test_a_stable_session_passes_and_leaves_evidence(tmp_path):
    result, evidence = run_smoke(tmp_path, niri())

    assert result.returncode == 0, result.stderr
    assert json.loads((evidence / "outputs.json").read_text(encoding="utf-8")) == json.loads(OUTPUTS)
    assert (evidence / "xdpyinfo.txt").read_text(encoding="utf-8") == "screens\n"
    displays = (evidence / "displays.txt").read_text(encoding="utf-8").splitlines()
    assert displays == ["xvfb :99", "niri :1"]


@pytest.mark.parametrize("missing", ASSETS)
def test_a_missing_session_asset_fails_by_name(tmp_path, missing):
    result, _ = run_smoke(tmp_path, niri(), missing=missing)

    assert result.returncode != 0
    assert f"/{missing}" in result.stderr


def test_niri_that_exits_at_startup_fails_with_its_log(tmp_path):
    result, _ = run_smoke(tmp_path, niri("echo 'no EGL display' >&2; exit 1"))

    assert result.returncode != 0
    assert "niri exited during startup" in result.stderr
    assert "no EGL display" in result.stderr


def test_niri_that_never_opens_its_ipc_socket_fails(tmp_path):
    result, _ = run_smoke(tmp_path, niri(STAY_UP))

    assert result.returncode != 0
    assert "no IPC socket after 4s" in result.stderr


def test_niri_that_dies_while_settling_fails(tmp_path):
    result, _ = run_smoke(tmp_path, niri(COMPOSITOR + "exec -a niri sleep 1\n"))

    assert result.returncode != 0
    assert "died within 2s" in result.stderr


@pytest.mark.parametrize("outputs", ["{}", ""])
def test_a_compositor_without_an_output_fails(tmp_path, outputs):
    result, _ = run_smoke(tmp_path, niri(outputs=outputs))

    assert result.returncode != 0
    assert "niri reports no output" in result.stderr


def test_a_failing_x11_client_fails_with_its_error(tmp_path):
    result, _ = run_smoke(tmp_path, niri(), xdpyinfo="echo 'unable to open display' >&2\nexit 1\n")

    assert result.returncode != 0
    assert "the X11 client did not succeed within 3s" in result.stderr
    assert "unable to open display" in result.stderr


def test_an_x11_client_on_the_outer_xvfb_does_not_count(tmp_path):
    result, _ = run_smoke(tmp_path, niri(spawn=SPAWN.replace("DISPLAY=:1", "DISPLAY=:99")))

    assert result.returncode != 0
    assert "Xvfb's own display" in result.stderr


def test_x11_without_a_running_satellite_fails(tmp_path):
    result, _ = run_smoke(tmp_path, niri(spawn=SPAWN.splitlines()[-1] + "\n"))

    assert result.returncode != 0
    assert "no xwayland-satellite process" in result.stderr


def test_x11_is_skipped_aloud_without_the_satellite(tmp_path):
    result, evidence = run_smoke(tmp_path, niri(), satellite=False)

    assert result.returncode == 0, result.stderr
    assert "X11 check skipped" in result.stdout
    assert not (evidence / "xdpyinfo.txt").exists()


@pytest.mark.parametrize(
    ("packages", "runs"),
    [
        ("niri xwayland-satellite dms", True),
        ("niri", True),
        ("xwayland-satellite", False),
        ("dms", False),
    ],
)
def test_published_verify_smokes_only_a_wave_with_niri(packages, runs):
    text = VERIFY.read_text(encoding="utf-8")
    marker = 'if [[ " ${package_names[*]} " == *" niri "* ]]; then\n'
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
    smoked = "bash /scripts/deb-niri-session-smoke.sh /evidence/niri-session/smoke" in result.stdout
    assert smoked is runs


WAVE_INSTALL = 'apt-get install -y --no-install-recommends "${package_names[@]}"\n'


def test_dlopen_libraries_are_checked_before_any_test_tool_is_installed():
    text = VERIFY.read_text(encoding="utf-8")

    # The test tools bring libegl1, which would hide a missing dependency.
    check = text.index("ctypes.CDLL")
    after_wave = text.index(WAVE_INSTALL) + len(WAVE_INSTALL)
    assert after_wave < check < text.index("libegl1", after_wave)
    assert "apt-get install" not in text[after_wave:check]


@pytest.mark.parametrize(
    ("packages", "missing", "passes"),
    [
        ("niri dms", "", True),
        ("dms niri", "libwayland-server.so.0", False),
        ("niri", "libEGL.so.1", False),
        ("xwayland-satellite dms", "libEGL.so.1", True),
    ],
)
def test_a_library_the_niri_deb_does_not_bring_fails_by_name(tmp_path, packages, missing, passes):
    text = VERIFY.read_text(encoding="utf-8")
    start = text.index(WAVE_INSTALL) + len(WAVE_INSTALL)
    block = text[start : text.index("\ncurl ", start)]
    # Stand in for the dynamic loader, so the host's own libraries do not matter.
    (tmp_path / "ctypes.py").write_text(
        "def CDLL(name):\n"
        f"    if name == {missing!r}:\n"
        "        raise OSError(name + ': cannot open shared object file')\n",
        encoding="utf-8",
    )
    script = f'set -euo pipefail\nread -r -a package_names <<< "{packages}"\n{block}'

    result = subprocess.run(
        ["bash", "-c", script],
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONPATH": str(tmp_path)},
    )

    assert (result.returncode == 0) is passes, result.stderr
    if not passes:
        assert result.returncode == 1
        assert missing in result.stderr
        assert "the niri deb must depend on" in result.stderr
