"""A failed publish leg names each failed package and says why (#1252).

Run 51097566239 built 4 of 14 named packages and kept no reason for the other
ten: the leg uploaded only RPMs, and build-chain.sh's podman backend kept no
log for a mock failure in the first place.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "report-failed-packages.py"
PUBLISHER = ROOT / ".github" / "workflows" / "publish-build-chain-rpms.yml"

DNF = """\
DEBUG util.py:459:  Updating and loading repositories:
DEBUG util.py:459:  Failed to resolve the transaction:
DEBUG util.py:459:  Problem: conflicting requests
DEBUG util.py:459:    - nothing provides pkgconfig(krb5) >= 1.21 needed by samba-4.24.src
DEBUG util.py:459:  No match for argument: libfoo-devel
"""
COMPILE = """\
error: can't create keyring lock on /usr/lib/sysimage/rpm/.rpm.lock (Permission denied)
checking for error: no
src/stc-nettle.c:38:10: fatal error: nettle/sha.h: No such file or directory
make[1]: *** [Makefile:900: src/stc-nettle.lo] Error 1
error: Bad exit status from /var/tmp/rpm-tmp.abc (%build)
"""


@pytest.fixture
def report(tmp_path):
    logs = tmp_path / "failure-logs"
    summary = tmp_path / "summary.md"

    def run(files: dict[str, str] | None = None, results: list[tuple[str, str]] | None = None):
        args = [sys.executable, str(SCRIPT), "--failure-logs", str(logs)]
        if files is not None:
            logs.mkdir()
            for name, text in files.items():
                (logs / name).write_text(text)
        if results is not None:
            path = tmp_path / "results.jsonl"
            path.write_text("".join(
                json.dumps({"package": p, "outcome": o}) + "\n" for p, o in results))
            args += ["--results", str(path)]
        done = subprocess.run(args, capture_output=True, text=True,
                              env={**os.environ, "GITHUB_STEP_SUMMARY": str(summary)})
        assert done.returncode == 0, done.stderr
        done.summary = summary.read_text() if summary.exists() else ""
        done.commands = [line for line in done.stdout.splitlines()
                         if line.lstrip().startswith("::") or "##[" in line]
        return done

    return run


def test_a_dnf_conflict_is_named_with_its_missing_provider(report):
    done = report({"samba.root.log": DNF})
    for out in (done.stdout, done.summary):
        assert "samba" in out
        assert "nothing provides pkgconfig(krb5) >= 1.21" in out
        assert "No match for argument: libfoo-devel" in out
        assert "util.py" not in out
    assert len(done.commands) == 1 and done.commands[0].startswith("::error::")
    assert "nothing provides pkgconfig(krb5)" in done.commands[0]


def test_a_compile_error_is_reported_without_the_harmless_noise(report):
    done = report({"stoken.build.log": COMPILE, "stoken.root.log": "all fine\n"})
    for out in (done.stdout, done.summary):
        assert "nettle/sha.h: No such file" in out
        assert "Bad exit status from" in out
        assert "keyring lock" not in out and "checking for error" not in out


@pytest.mark.parametrize("line", [
    "FAIL: test-nettle",
    " 7/20 fprintd:daemon / TestManager    FAIL    1.20s   exit status 1",
    "FAILED tests/test_x.py::test_y - AssertionError",
    "  3 - parser (Failed)",
    "not ok 4 - decode",
    "error: Bad source: /builddir/SOURCES/a.tar.gz: No such file or directory",
    "ERROR: lookaside checksum mismatch for a.tar.gz (a)",
    "requests.exceptions.HTTPError: 404 Client Error: Not Found for url: https://x.test/a",
    "curl: (22) The requested URL returned error: 404",
    "../meson.build:5:0: ERROR: Dependency \"foo\" not found",
    "error[E0432]: unresolved import `x`",
    "/usr/bin/ld: a.o: undefined reference to `sha1_digest'",
])
def test_decisive_lines(report, line):
    done = report({"p.build.log": f"noise before\n{line}\nnoise after\n"})
    assert line.strip()[:60].split("`")[0] in done.stdout
    assert "noise" not in done.stdout


@pytest.mark.parametrize("line", ["# FAIL:  0", "Fail:               0", "XFAIL: known"])
def test_a_passing_test_summary_is_not_a_failure(report, line):
    done = report({"p.build.log": f"{line}\nfoo.c:1:2: error: boom\n"})
    assert line not in done.stdout


def test_a_retried_mirror_is_weak_evidence(report):
    retry = "Curl error (28): Timeout was reached for https://m.test/x"
    done = report({"p.root.log": f"{retry}\n", "p.build.log": "a.c:1:1: error: real\n"})
    assert "real" in done.stdout and "Curl error" not in done.stdout


def test_a_mirror_error_alone_is_reported(report):
    assert "Curl error (28)" in report({"p.root.log": "Curl error (28): Timeout\n"}).stdout


def test_a_log_with_no_known_error_shows_how_it_ends(report):
    done = report({"p.build.log": "one\ntwo\nKilled\n\n"})
    assert "no known error line" in done.stdout and "Killed" in done.stdout


@pytest.mark.parametrize("files", [None, {}])
def test_no_logs_is_a_short_note(report, files):
    done = report(files)
    assert len(done.stdout.splitlines()) == 1 and not done.commands


def test_results_decide_what_failed(report):
    """A retry that built the package leaves the first attempt's log behind, and
    a package can fail without leaving any log."""
    done = report(
        {"nautilus.build.log": "a.c:1:1: error: raced\n", "samba.root.log": DNF},
        [("src/x/nautilus", "failure"), ("src/x/samba", "failure"),
         ("src/x/nautilus", "success"), ("src/x/samba", "failure"),
         ("src/x/oo7", "failure"), ("src/x/ppp", "success")])
    assert "nautilus" not in done.stdout and "ppp" not in done.stdout
    assert "samba" in done.commands[0] and "oo7" in done.commands[0]
    assert "no log was kept" in done.stdout


def test_a_broken_results_file_falls_back_to_the_logs(report, tmp_path):
    logs = tmp_path / "failure-logs"
    logs.mkdir()
    (logs / "p.build.log").write_text("a.c:1:1: error: real\n")
    bad = tmp_path / "bad.jsonl"
    bad.write_text('[]\n{"package": 3}\nnot json\n')
    done = subprocess.run([sys.executable, str(SCRIPT), "--failure-logs", str(logs),
                           "--results", str(bad)], capture_output=True, text=True)
    assert done.returncode == 0 and "real" in done.stdout


def test_log_text_cannot_inject_a_workflow_command(report):
    done = report({"evil.build.log": (
        "a.c:1:1: error: 100%0A::warning::x\r::set-output name=a::b error: y\n"
        "::error::error: Bad exit status from here\n"
        "::add-mask::a.c:1:1: error: z\n"
        "a.c:2:1: error: ##[command]rm \x1b[31mred\x1b[0m\n"
        "a.c:3:1: error: ```\u2028::stop-commands::t error: q\n")})
    assert len(done.commands) == 1, done.stdout
    command = done.commands[0]
    assert command.startswith("::error::") and "100%250A" in command
    assert "\r" not in done.stdout and "\x1b" not in done.stdout
    assert "```\u2028" not in done.summary
    assert re.findall(r"^```.*$", done.summary, re.M) == ["```text", "```"]


def test_one_bounded_annotation_for_many_failures(report):
    files = {f"pkg{i:02}.build.log": "".join(
        f"a.c:{n}:1: error: {'%' * 400}\n" for n in range(9)) for i in range(40)}
    done = report(files)
    assert len(done.commands) == 1
    body = done.commands[0].removeprefix("::error::")
    assert len(body) <= 3500 and "more" in body
    entries = [e for e in body.split("%0A") if e.startswith("pkg")]
    assert len(entries) >= 10 and all(len(e) <= 300 for e in entries)
    # An escape is never cut in half.
    assert not re.search(r"%(?!25|0A|0D)", body)
    assert "pkg39" in done.summary, "the summary lists every package"


# --- the workflow ------------------------------------------------------------

@pytest.fixture(scope="module")
def jobs():
    return yaml.safe_load(PUBLISHER.read_text(encoding="utf-8"))["jobs"]


def test_failure_logs_are_uploaded_by_every_kind_of_leg(jobs):
    steps = jobs["build"]["steps"]
    built = next(i for i, s in enumerate(steps) if s.get("name") == "Build the cell")
    at, upload = next((i, s) for i, s in enumerate(steps)
                      if (s.get("with") or {}).get("name") == "failure-logs-${{ matrix.id }}")
    assert at > built
    # Exactly always(): no tiers or packages condition.
    assert upload["if"] == "always()"
    assert upload["with"]["path"] == ".factory/${{ matrix.id }}/artifacts/failure-logs/"
    assert upload["with"]["if-no-files-found"] == "ignore"
    assert upload["with"]["retention-days"] == 30
    assert upload["uses"] in {s["uses"] for i, s in enumerate(steps)
                              if i != at and "upload-artifact" in s.get("uses", "")}


def test_the_report_step_always_runs_and_reads_what_the_build_wrote(jobs):
    steps = jobs["build"]["steps"]
    build = next(s for s in steps if s.get("name") == "Build the cell")
    step = next(s for s in steps if "report-failed-packages.py" in s.get("run", ""))
    assert step["if"] == "always()" and step["continue-on-error"] is True
    assert steps.index(step) > steps.index(build)
    assert "${{" not in step["run"]
    assert step["env"]["BUILD_RESULTS_FILE"] == build["env"]["BUILD_RESULTS_FILE"]


def test_no_download_picks_up_the_failure_logs(jobs):
    downloads = [s for job in jobs.values() for s in job.get("steps", [])
                 if "download-artifact" in s.get("uses", "")]
    assert downloads
    for step in downloads:
        assert step["with"]["name"] == "publish-rpm-${{ matrix.id }}"
        assert "pattern" not in step["with"]


# --- build-chain.sh keeps the logs -------------------------------------------

STUB_PODMAN = """\
#!/usr/bin/env bash
for a in "$@"; do [[ $a == *:/builddir:Z ]] && bd=${a%:/builddir:Z}; done
case "$*" in
  *"spectool -g"*) [[ $MODE == fetch ]] && { echo "404 Client Error: Not Found"; exit 1; } ;;
  *"rpmbuild -bs"*) mkdir -p "$bd/SRPMS"; touch "$bd/SRPMS/demo-1-1.src.rpm" ;;
  *--rebuild*)
    echo "a.c:1:1: error: boom" > "$bd/results/build.log"
    echo "root" > "$bd/results/root.log"
    [[ $MODE == mock ]] && exit 1 ;;
esac
exit 0
"""


@pytest.mark.parametrize("mode,kept", [
    ("mock", {"demo.build.log": "error: boom", "demo.root.log": "root"}),
    ("no-rpms", {"demo.build.log": "error: boom", "demo.root.log": "root"}),
    ("fetch", {"demo.spectool.log": "404 Client Error"}),
])
def test_the_podman_backend_keeps_the_logs_of_a_failed_package(tmp_path, mode, kept):
    """The real script, with a stub podman.  `return 1` in build_package_podman
    trips the ERR trap only in its caller, after the build directory is gone."""
    shutil.copytree(ROOT / "scripts", tmp_path / "scripts")
    shutil.copytree(ROOT / "mock", tmp_path / "mock")
    (tmp_path / "scripts" / "ghcr-repo-shim.sh").write_text("exit 0\n")
    (tmp_path / "src" / "demo").mkdir(parents=True)
    (tmp_path / "src" / "demo" / "demo.spec").write_text(
        "Name: demo\nVersion: 1\nRelease: 1\nSummary: x\nLicense: MIT\n%description\nx\n")
    (tmp_path / "order.yml").write_text(
        "target: fedora-44-x86_64\ntiers:\n  - name: one\n    packages:\n      - path: src/demo\n")
    stubs = tmp_path / "bin"
    stubs.mkdir()
    for name, text in {"podman": STUB_PODMAN, "createrepo_c": "#!/bin/sh\n",
                       # A host spectool would be used instead of podman's.
                       "spectool": "#!/bin/sh\n[ \"$MODE\" = fetch ] || exit 0\n"
                                   "echo '404 Client Error: Not Found'; exit 1\n"}.items():
        (stubs / name).write_text(text)
        (stubs / name).chmod(0o755)
    logs = tmp_path / "kept"
    done = subprocess.run(
        ["bash", "scripts/build-chain.sh", "--manifest", "order.yml", "--backend", "podman",
         "--image", "i", "--mock-config", "fedora-44-ci", "--local-repo", str(tmp_path / "repo")],
        cwd=tmp_path, capture_output=True, text=True, timeout=120,
        env={**os.environ, "MODE": mode, "FAILURE_LOGS": str(logs),
             "PATH": f"{stubs}:{Path(sys.executable).parent}:{os.environ['PATH']}"})
    assert done.returncode != 0
    assert logs.is_dir(), done.stdout + done.stderr
    assert {p.name for p in logs.iterdir()} == set(kept)
    for name, text in kept.items():
        assert text in (logs / name).read_text()
