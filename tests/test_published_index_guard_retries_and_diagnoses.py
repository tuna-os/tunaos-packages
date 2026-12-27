"""The published-index guard retries transient fetch failures (including a
non-zero `apt-get update` exit) and, when it still fails, prints apt errors and
apt-helper probes before the final exit 1. Runs the block lifted from the
runner under `set -euo pipefail` with stub apt binaries."""
from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

HELPER_BODY = "#!/bin/bash\necho \"helper $*\"; exit 7\n"
HELPER_403 = (
    "#!/bin/bash\necho 'HTTP/1.1 403 Forbidden'\n"
    "echo 'E: Failed to fetch https://repo.example/sid/x 403 Forbidden'\nexit 100\n"
)
HELPER_NO_HTTP = "#!/bin/bash\necho 'boom, no http line'\nexit 100\n"

RUNNER = Path(__file__).resolve().parents[1] / "scripts" / "run-package-factory-cell.sh"


def guard() -> str:
    t = RUNNER.read_text(encoding="utf-8")
    a = t.index('if [ "$published_n" -gt 0 ]; then')
    b = t.index('cd "$(cat /work/source-dir)"', a)
    return t[a:b]


def run(mode: str):
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        bin_ = d / "bin"
        bin_.mkdir()
        counter = d / "count"
        counter.write_text("0")
        (bin_ / "apt-get").write_text(f"""#!/bin/bash
n=$(cat {counter}); n=$((n+1)); echo $n > {counter}
case "{mode}" in
  transient) if [ $n -eq 1 ]; then echo "W: Failed to fetch http://x/InRelease"; exit 100; fi; echo ok;;
  persistent) echo "Err:1 https://repo.example/sid ./ InRelease boom"; echo "W: Failed to fetch https://repo.example/sid/./InRelease"; exit 0;;
  archive) echo "Err:1 http://deb.debian.org/debian sid InRelease boom"; echo "W: Failed to fetch http://deb.debian.org/debian/dists/sid/InRelease"; exit 0;;
esac
""")
        (bin_ / "sleep").write_text("#!/bin/bash\nexit 0\n")
        (bin_ / "apt").write_text("#!/bin/bash\necho 'apt 9.9 (stub)'\n")
        helper = d / "apt-helper"
        helper.write_text(HELPER_BODY)
        for f in list(bin_.iterdir()) + [helper]:
            f.chmod(0o755)
        src = guard().replace("/tmp/", f"{d}/").replace("/usr/lib/apt/apt-helper", str(helper))
        script = f'PUBLISHED_INDEX="https://repo.example/sid/"\npublished_n=1\n{src}\necho REACHED_END\n'
        env = dict(os.environ, PATH=f"{bin_}:{os.environ['PATH']}")
        r = subprocess.run(["bash", "-euo", "pipefail", "-c", script], env=env,
                           capture_output=True, text=True)
        return r, int(counter.read_text())


def test_nonzero_exit_then_success_is_retried():
    r, n = run("transient")
    assert r.returncode == 0 and "REACHED_END" in r.stdout
    assert n == 2


def test_persistent_failure_diagnoses_and_exits_1_last():
    r, n = run("persistent")
    assert r.returncode == 1 and "REACHED_END" not in r.stdout
    assert n == 3
    err = r.stderr
    assert err.index("ERROR: a declared") < err.index("Err:1 https://repo.example/sid ./ InRelease boom")
    assert "apt 9.9" in err
    assert "download-file https://repo.example/sid/InRelease" in err
    assert "download-file https://repo.example/sid/Release " in err + " "
    assert err.count("probe exit status: 7") == 2


def test_archive_only_failure_is_not_blamed_on_the_index():
    r, n = run("archive")
    assert r.returncode == 1 and "REACHED_END" not in r.stdout
    assert n == 3
    err = r.stderr
    assert err.index("the distro archive could not be fetched") < err.index(
        "Err:1 http://deb.debian.org/debian sid")
    assert "ERROR: a declared" not in err


# ---- the verify phases carry the same guard (#1259) ------------------------

VERIFIER = Path(__file__).resolve().parents[1] / "scripts" / "verify-package-factory-cell.sh"
DEB_VERIFY = Path(__file__).resolve().parents[1] / "scripts" / "deb-verify-published.sh"


def _stubs(d: Path, mode: str):
    bin_ = d / "bin"
    bin_.mkdir()
    counter = d / "count"
    counter.write_text("0")
    (bin_ / "apt-get").write_text(f"""#!/bin/bash
n=$(cat {counter}); n=$((n+1)); echo $n > {counter}
case "{mode}" in
  transient) if [ $n -eq 1 ]; then echo "W: Failed to fetch http://x/InRelease"; exit 100; fi; echo ok;;
  persistent) echo "Err:1 https://repo.example/sid ./ InRelease boom"; echo "W: Failed to fetch https://repo.example/sid/./InRelease"; exit 100;;
esac
""")
    (bin_ / "sleep").write_text("#!/bin/bash\nexit 0\n")
    (bin_ / "apt").write_text("#!/bin/bash\necho 'apt 9.9 (stub)'\n")
    helper = d / "apt-helper"
    helper.write_text(HELPER_BODY)
    for f in list(bin_.iterdir()) + [helper]:
        f.chmod(0o755)
    return bin_, counter, helper


def _run_block(src: str, mode: str):
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        bin_, counter, helper = _stubs(d, mode)
        src = src.replace("/tmp/", f"{d}/").replace("/usr/lib/apt/apt-helper", str(helper))
        script = f'PUBLISHED_INDEX="https://repo.example/sid/"\npublished_n=1\nurl="https://repo.example/sid/"\n{src}\necho REACHED_END\n'
        env = dict(os.environ, PATH=f"{bin_}:{os.environ['PATH']}")
        r = subprocess.run(["bash", "-euo", "pipefail", "-c", script], env=env,
                           capture_output=True, text=True)
        return r, int(counter.read_text())


def verifier_block() -> str:
    t = VERIFIER.read_text(encoding="utf-8")
    a = t.index('if [ "$published_n" -gt 0 ]; then', t.index("tunaos-published-"))
    b = t.index('apt-get install -y "$INSTALL_NAME"', a)
    return t[a:b]


def deb_verify_block() -> str:
    t = DEB_VERIFY.read_text(encoding="utf-8")
    a = t.index("tideforge_attempt=1")
    b = t.index("read -r -a package_names", a)
    return t[a:b]


def _check_retry(block: str):
    r, n = _run_block(block, "transient")
    assert r.returncode == 0 and "REACHED_END" in r.stdout
    assert n == 2


def _check_diagnose(block: str):
    r, n = _run_block(block, "persistent")
    assert r.returncode == 1 and "REACHED_END" not in r.stdout
    assert n == 3
    err = r.stderr
    assert "Err:1 https://repo.example/sid ./ InRelease boom" in err
    assert "apt 9.9" in err
    assert "download-file https://repo.example/sid/InRelease" in err
    assert "download-file https://repo.example/sid/Release " in err + " "
    assert err.count("probe exit status: 7") == 2


def test_verifier_retries_transient_failure():
    _check_retry(verifier_block())


def test_verifier_persistent_failure_diagnoses():
    _check_diagnose(verifier_block())


def test_deb_verify_published_retries_transient_failure():
    _check_retry(deb_verify_block())


def test_deb_verify_published_persistent_failure_diagnoses():
    _check_diagnose(deb_verify_block())


# ---- the failure output ends with a one-line-per-probe summary --------------

def _summary_lines(block: str, helper_body: str):
    global HELPER_BODY
    old, HELPER_BODY = HELPER_BODY, helper_body
    try:
        r, _ = _run_block(block, "persistent")
    finally:
        HELPER_BODY = old
    assert r.returncode == 1 and "REACHED_END" not in r.stdout
    return [ln for ln in r.stderr.splitlines() if ln.strip()]


def _check_summary(block: str):
    lines = _summary_lines(block, HELPER_403)
    base = "https://repo.example/sid"
    assert lines[-3:] == [
        f"published-index probe summary: {base}/InRelease rc=100 status=HTTP/1.1 403 Forbidden"
        f" err=E: Failed to fetch {base}/x 403 Forbidden",
        f"published-index probe summary: {base}/Release rc=100 status=HTTP/1.1 403 Forbidden"
        f" err=E: Failed to fetch {base}/x 403 Forbidden",
        f"published-index apt summary: {base} err=W: Failed to fetch {base}/./InRelease",
    ]
    lines = _summary_lines(block, HELPER_NO_HTTP)
    assert lines[-3].startswith(f"published-index probe summary: {base}/InRelease rc=100 status=none err=none")


def test_verifier_ends_with_summary():
    _check_summary(verifier_block())


def test_deb_verify_published_ends_with_summary():
    _check_summary(deb_verify_block())


def test_runner_ends_with_summary():
    global HELPER_BODY
    old, HELPER_BODY = HELPER_BODY, HELPER_403
    try:
        r, _ = run("persistent")
    finally:
        HELPER_BODY = old
    lines = [ln for ln in r.stderr.splitlines() if ln.strip()]
    assert r.returncode == 1
    assert lines[-3].endswith("status=HTTP/1.1 403 Forbidden err=E: Failed to fetch https://repo.example/sid/x 403 Forbidden")
    assert lines[-3].startswith("published-index probe summary: https://repo.example/sid/InRelease rc=100 ")
    assert lines[-1].startswith("published-index apt summary: https://repo.example/sid err=")
