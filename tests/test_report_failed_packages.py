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
FACTORY_CELL = ROOT / ".github" / "workflows" / "package-factory-cell.yml"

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


def child_env(**extra: str) -> dict[str, str]:
    """Only what a child needs. build-chain.sh and the report read settings from
    the environment, and in CI the report would append to the test job's own
    GITHUB_STEP_SUMMARY."""
    kept = ("PATH", "HOME", "PYTHONPATH")
    return {**{name: os.environ[name] for name in kept if name in os.environ}, **extra}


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
                              env=child_env(GITHUB_STEP_SUMMARY=str(summary)))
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


@pytest.mark.parametrize("line", [
    f"/{'d' * 250}/a.c:10:5: error: boom",
    f"/{'d' * 220}/a.c:10:5: error: boom {'t' * 300}",
    f"/usr/bin/ld: {'o' * 300}.o: undefined reference to `boom'",
    f" 7/20 {'n' * 300} FAIL boom",
    f"{'x' * 5000} nothing provides boom needed by {'y' * 5000}",
])
def test_an_error_after_a_long_path_is_found_and_shown(report, line):
    done = report({"p.build.log": f"make: start\n{line}\nmake: done\nend\n"})
    quotes = [q for q in done.stdout.splitlines() if q.startswith("  | ")]
    assert len(quotes) == 1 and "boom" in quotes[0] and len(quotes[0]) <= 244
    assert "boom" in done.summary and "boom" in done.commands[0]


def test_a_long_line_with_an_early_error_keeps_its_start(report):
    done = report({"p.build.log": f"a.c:1:1: error: boom {'t' * 300}\n"})
    assert "  | a.c:1:1: error: boom" in done.stdout and "t..." in done.stdout


def test_the_chain_reason_comes_before_the_log(report):
    done = report({"p.build.log": "".join(f"a.c:{n}:1: error: x\n" for n in range(9)),
                   "p.chain.log": "build-chain: mock for p was killed\n"})
    assert done.stdout.splitlines()[1] == "  | build-chain: mock for p was killed"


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


def test_the_children_do_not_see_the_settings_of_the_test_job(monkeypatch):
    for name in ("GITHUB_STEP_SUMMARY", "BUILD_RESULTS_FILE", "CHAIN_BUDGET_SECONDS",
                 "MOCK_TIMEOUT_MINUTES", "UTAH_REPO_DIR"):
        monkeypatch.setenv(name, "1")
        assert name not in child_env()


def test_a_broken_results_file_falls_back_to_the_logs(report, tmp_path):
    logs = tmp_path / "failure-logs"
    logs.mkdir()
    (logs / "p.build.log").write_text("a.c:1:1: error: real\n")
    bad = tmp_path / "bad.jsonl"
    bad.write_text('[]\n{"package": 3}\nnot json\n')
    done = subprocess.run([sys.executable, str(SCRIPT), "--failure-logs", str(logs),
                           "--results", str(bad)], capture_output=True, text=True, env=child_env())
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


def test_the_factory_cell_says_why_a_failed_package_failed():
    steps = yaml.safe_load(FACTORY_CELL.read_text(encoding="utf-8"))["jobs"]["build"]["steps"]
    names = [s.get("name") for s in steps]
    build = next(s for s in steps if s.get("id") == "build")
    step = next(s for s in steps if s.get("name") == "Say why each failed package failed")
    at = steps.index(step)
    assert at == steps.index(build) + 1
    assert at < names.index("Inventory native Alma candidate snapshot")
    assert at < names.index("Require complete output from a single attempt")
    assert step["if"] == (
        "always() && matrix.engine == 'build-chain' && steps.verdict.outputs.hit != 'true'"
    )
    assert step["continue-on-error"] is True
    assert "${{" not in step["run"]
    assert "report-failed-packages.py" in step["run"]
    assert '--failure-logs ".factory/${MATRIX_ID}/artifacts/failure-logs"' in step["run"]
    assert '--results "$BUILD_RESULTS_FILE"' in step["run"]
    assert '--counts "$BUILD_RESULTS_FILE"' in step["run"]
    assert "GITHUB_STEP_SUMMARY" in step["run"]
    assert step["env"]["MATRIX_ID"] == "${{ matrix.id }}"
    assert step["env"]["CHAIN_DEFERRED_FILE"] == ".factory/${{ matrix.id }}/chain-deferred"
    results = "${{ runner.temp }}/build-results-${{ matrix.id }}.jsonl"
    assert build["env"]["BUILD_RESULTS_FILE"] == results
    assert step["env"]["BUILD_RESULTS_FILE"] == results


def test_counts_take_the_last_outcome_of_each_package(tmp_path):
    results = tmp_path / "results.jsonl"
    rows = [("a", "failure"), ("a", "success"), ("b", "success"), ("b", "failure"),
            ("c", "failure"), ("c", "failure"), ("d", "success")]
    results.write_text("not json\n" + "".join(
        json.dumps({"package": p, "outcome": o}) + "\n" for p, o in rows))
    out = subprocess.run([sys.executable, str(SCRIPT), "--counts", str(results)],
                         env=child_env(), capture_output=True, text=True, check=True)
    assert out.stdout.split() == ["2", "2"]
    missing = subprocess.run([sys.executable, str(SCRIPT), "--counts", str(tmp_path / "none")],
                             env=child_env(), capture_output=True, text=True, check=True)
    assert missing.stdout.split() == ["0", "0"]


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
[[ -n ${bd:-} ]] && pkg=$(basename "$bd"/SPECS/*.spec .spec)
[[ ${pkg:-} == helper ]] && MODE=ok
case "$*" in
  *"rpmbuild -bs"*)
    [[ $MODE == no-srpm ]] && { echo "nothing written"; exit 0; }
    [[ $MODE == srpm ]] && {
      echo "error: Bad file: /builddir/SOURCES/x.patch: No such file or directory" >&2; exit 1; }
    mkdir -p "$bd/SRPMS"; touch "$bd/SRPMS/$pkg-1-1.src.rpm" ;;
  *--rebuild*)
    [[ $MODE == ok ]] && { touch "$bd/results/$pkg-1-1.noarch.rpm"; exit 0; }
    [[ $MODE == no-mock-log ]] && exit 1
    [[ $MODE == killed-unreadable ]] && { rm -rf "$bd"/*; exit 137; }
    [[ $MODE == killed ]] && { echo "compiling" > "$bd/results/build.log"; exit 124; }
    if [[ $MODE == dnf5* ]]; then
      if [[ $* == *dynamic_buildrequires=False* ]]; then
        echo "compiling again" > "$bd/results/build.log"; exit 124
      fi
      printf 'Failed to resolve the transaction:\\nPackage "x" is already installed.\\n' \
        > "$bd/results/root.log"
      exit 1
    fi
    echo "a.c:1:1: error: boom" > "$bd/results/build.log"
    echo "root" > "$bd/results/root.log"
    [[ $MODE == no-rpms ]] || exit 1 ;;
esac
exit 0
"""
# A host spectool is used instead of podman's.
STUB_SPECTOOL = """\
#!/usr/bin/env bash
[[ $* == *helper.spec* ]] && exit 0
if [[ $1 == -l ]]; then
  [[ $MODE != sourced ]] || echo "Source0: https://x.test/demo-1.tar.gz"
  exit 0
fi
fetches=$(cat "$STATE" 2>/dev/null || echo 0); echo $((fetches + 1)) > "$STATE"
case $MODE in
  fetch) echo "404 Client Error: Not Found"; exit 1 ;;
  dns) echo "could not resolve host: x.test"; exit 1 ;;
  refused) echo "ConnectionError: Connection refused"; exit 1 ;;
  stall) exec sleep 30 ;;
  retry-fetch) (( fetches == 0 )) || { echo "404 Client Error: Not Found"; exit 1; } ;;
esac
echo "Downloaded: https://x.test/demo-1.tar.gz"
"""
STUB_CURL = """\
#!/bin/sh
echo "curl: (22) The requested URL returned error: 403" >&2
exit 22
"""
SPEC = "Name: {0}\nVersion: 1\nRelease: 1\nSummary: x\nLicense: MIT\n%description\nx\n"


@pytest.fixture
def chain(tmp_path):
    """The real build-chain.sh with stub tools; returns the kept logs and the report."""
    def run(mode: str, packages=("demo",), sources: str = "", backend: str = "podman",
            extra_stubs: dict[str, str] | None = None):
        shutil.copytree(ROOT / "scripts", tmp_path / "scripts")
        shutil.copytree(ROOT / "mock", tmp_path / "mock")
        shutil.copy(ROOT / "public.gpg", tmp_path)
        (tmp_path / "scripts" / "ghcr-repo-shim.sh").write_text("exit 0\n")
        order = "target: fedora-44-x86_64\ntiers:\n  - name: one\n    packages:\n"
        for name in packages:
            (tmp_path / "src" / name).mkdir(parents=True)
            (tmp_path / "src" / name / f"{name}.spec").write_text(SPEC.format(name))
            order += f"      - path: src/{name}\n"
        if sources:
            (tmp_path / "src" / "demo" / "sources").write_text(sources)
        (tmp_path / "order.yml").write_text(order)
        stubs = tmp_path / "bin"
        stubs.mkdir()
        # Every stub goes in this one directory, ahead of the interpreter's (the
        # one with PyYAML), which is /usr/bin for a system Python.
        path = f"{stubs}:{Path(sys.executable).parent}:{os.environ['PATH']}"
        for name, text in {"podman": STUB_PODMAN, "createrepo_c": "#!/bin/sh\n",
                           "spectool": STUB_SPECTOOL, "curl": STUB_CURL,
                           **(extra_stubs or {})}.items():
            (stubs / name).write_text(text)
            (stubs / name).chmod(0o755)
            assert shutil.which(name, path=path) == str(stubs / name)
        logs = tmp_path / "kept"
        done = subprocess.run(
            ["bash", "scripts/build-chain.sh", "--manifest", "order.yml", "--backend", backend,
             "--image", "i", "--mock-config", "fedora-44-ci",
             "--local-repo", str(tmp_path / "repo")],
            cwd=tmp_path, capture_output=True, text=True, timeout=120,
            env=child_env(MODE=mode, FAILURE_LOGS=str(logs), STATE=str(tmp_path / "fetches"),
                          SPECTOOL_TIMEOUT="1s" if mode == "stall" else "1m",
                          SPECTOOL_ATTEMPTS="2", SPECTOOL_DELAY="0", PATH=path))
        assert done.returncode != 0, done.stdout + done.stderr
        kept = {p.name: p.read_text() for p in logs.iterdir()} if logs.is_dir() else {}
        said = subprocess.run([sys.executable, str(SCRIPT), "--failure-logs", str(logs)],
                              capture_output=True, text=True, check=True, env=child_env()).stdout
        return kept, said, done

    return run


@pytest.mark.parametrize("mode,kept,reason", [
    ("mock", {"build", "root"}, "error: boom"),
    ("no-rpms", {"build", "root", "chain"}, "build-chain: No RPMs produced for demo"),
    ("no-mock-log", {"chain"}, "mock wrote no log"),
    ("killed", {"build", "chain"}, "mock for demo was killed (exit 124; the time limit is 180m)"),
    ("killed-unreadable", {"chain"}, "mock for demo was killed (exit 137"),
    ("dnf5-then-killed", {"build", "root", "chain"}, "mock for demo was killed (exit 124"),
    ("srpm", {"srpm"}, "error: Bad file: /builddir/SOURCES/x.patch"),
    ("no-srpm", {"srpm", "chain"}, "build-chain: No SRPM produced for demo"),
    ("fetch", {"spectool"}, "404 Client Error"),
    ("fetch", {"spectool"}, "spec URL needs updating"),
    ("dns", {"spectool"}, "host name does not resolve"),
    ("refused", {"spectool"}, "ConnectionError: Connection refused"),
    ("refused", {"spectool"}, "after 2 attempts (connection error)"),
    ("stall", {"spectool"}, "stopped after 1s: a source host stalled"),
])
def test_the_podman_backend_keeps_the_logs_of_a_failed_package(chain, mode, kept, reason):
    """`return 1` in build_package_podman trips the ERR trap only in its caller,
    after the build directory is gone, and the log kept must be the failed step's."""
    logs, said, done = chain(mode)
    assert set(logs) == {f"demo.{kind}.log" for kind in kept}, done.stdout + done.stderr
    assert reason in said
    assert "no known error line" not in said and "Downloaded:" not in said
    if kept & {"spectool", "srpm"}:
        # Kept as well as printed, not instead of it.
        assert reason.removeprefix("build-chain: ") in done.stdout + done.stderr


def test_the_reason_of_a_failed_lookaside_fetch_is_kept(chain):
    logs, said, done = chain("sourced", sources=f"SHA512 (demo-1.tar.gz) = {'0' * 128}\n")
    assert set(logs) == {"demo.spectool.log"}
    assert "requested URL returned error: 403" in said
    assert "lookaside fetch failed for demo-1.tar.gz" in said
    assert "returned error: 403" in done.stdout + done.stderr


def test_the_name_of_an_unrecorded_download_is_kept(chain):
    logs, report, done = chain("sourced")
    assert set(logs) == {"demo.spectool.log"}
    for said in (logs["demo.spectool.log"], report, done.stdout + done.stderr):
        assert "demo: demo-1.tar.gz is fetched from https://x.test/demo-1.tar.gz" in said


def test_the_retry_pass_replaces_the_logs_of_the_first_attempt(chain):
    """helper builds, so the tier retries demo, with set -e off. demo failed in
    mock first and now fails in the download."""
    logs, said, done = chain("retry-fetch", packages=("helper", "demo"))
    assert "retrying them once" in done.stdout + done.stderr
    assert set(logs) == {"demo.spectool.log"}
    assert "404 Client Error" in said and "boom" not in said


@pytest.mark.parametrize("mode,kept,reason", [
    ("srpm", "srpm", "error: Bad file:"), ("no-srpm", "chain", "No SRPM produced")])
def test_the_mock_backend_keeps_an_srpm_failure(chain, mode, kept, reason):
    # mock, and the install of its signing key, which needs root.
    logs, said, _ = chain(mode, backend="mock",
                          extra_stubs={"mock": "#!/bin/sh\n", "install": "#!/bin/sh\n"})
    assert f"demo.{kept}.log" in logs and reason in said
