"""build-chain.sh must say why it died, as the last thing in the log.

`set -e` kills the script the moment an unhandled command fails -- before the
end-of-run summary that names failed packages. When that happens partway
through a tier, the reason sits in the middle of a log that can be hundreds of
MB, and every practical way of reading a CI log returns the TAIL.

Measured: six independent retrieval paths were tried against one failed
Hummingbird run -- job logs three ways, check-run annotations twice, and the
web UI -- and not one returned the failing line. The run reduced to "Process
completed with exit code 1" with no package named. Four candidate causes were
proposed and eliminated without ever seeing the actual error.

An ERR trap costs nothing on the happy path and puts the failure last, so the
tail always carries it.
"""
from __future__ import annotations

import os
import re
import subprocess
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "build-chain.sh"


def test_errtrace_is_enabled() -> None:
    """Without -E the trap never fires for a failure inside a function.

    Every real failure is inside build_package_podman, so a trap without
    errtrace is decorative. Verified by regression: with plain `set -e` the
    trap did not print for a command-not-found inside ensure_local_repo.
    """
    text = SCRIPT.read_text()
    assert "set -eEuo pipefail" in text, (
        "build-chain.sh does not enable errtrace (-E), so the ERR trap is not "
        "inherited by functions or subshells and will not fire where failures "
        "actually happen"
    )


def test_an_err_trap_is_installed() -> None:
    text = SCRIPT.read_text()
    assert "trap _on_error ERR" in text, "no ERR trap -- failures die silently"


def test_the_handler_reports_what_is_needed_to_act() -> None:
    """Exit status alone is what made the original run unactionable."""
    text = SCRIPT.read_text()
    for field in ("exit status", "at line", "command", "tier filter", "package"):
        assert field in text, f"the failure handler never reports {field!r}"


def test_the_handler_cannot_itself_fail(tmp_path: Path) -> None:
    """A diagnostic that dies while reporting a death tells you less than none.

    Drives the real handler with no build directory and no package in scope --
    the state it is in when the script dies early, which is exactly when it
    matters most.
    """
    harness = tmp_path / "harness.sh"
    body = SCRIPT.read_text().split("SCRIPT_DIR=", 1)[0]
    harness.write_text(body + textwrap.dedent("""
        FILTER_TIER=demo
        false
    """))
    proc = subprocess.run(["bash", str(harness)], capture_output=True, text=True)
    assert proc.returncode != 0
    assert "build-chain.sh FAILED" in proc.stderr, (
        f"handler produced no report: {proc.stderr!r}"
    )
    assert "tier filter : demo" in proc.stderr


def _drive_handler(tmp_path: Path, epilogue: str) -> subprocess.CompletedProcess:
    """Run the real trap preamble followed by `epilogue`."""
    harness = tmp_path / "harness.sh"
    body = SCRIPT.read_text().split("SCRIPT_DIR=", 1)[0]
    harness.write_text(body + textwrap.dedent(epilogue))
    return subprocess.run(["bash", str(harness)], capture_output=True, text=True)


def test_it_names_the_command_that_actually_failed(tmp_path: Path) -> None:
    """`command : main` is not a diagnostic.

    The handler used to read a DEBUG trap. DEBUG is not inherited by functions
    or subshells without `set -T`, so it only ever recorded the top-level
    `main "$@"` -- i.e. every in-function death, which is all of them. Run
    31264779379 died inside build_package_podman and reported `main`.

    `set -T` is not the fix: functrace also makes RETURN traps inherited, and
    this script hangs `rm -rf "$builddir"` off RETURN.
    """
    proc = _drive_handler(tmp_path, """
        FILTER_TIER=demo
        inner() { nosuchcommand_xyz --flag; }
        outer() { inner; }
        outer
    """)
    assert proc.returncode != 0
    assert "command     : nosuchcommand_xyz --flag" in proc.stderr, (
        f"handler did not name the failing command: {proc.stderr!r}"
    )
    assert "command     : main" not in proc.stderr


def test_a_failed_package_does_not_claim_the_script_died(tmp_path: Path) -> None:
    """Packages build in background subshells, which -E hands this trap too.

    Run 31264779379 printed "build-chain.sh FAILED" three times and died of
    none of them: each was one worker exiting on an ordinary package failure
    that the tier loop recorded and carried on from. A banner that cries abort
    during normal operation trains the reader to ignore it.
    """
    proc = _drive_handler(tmp_path, """
        FILTER_TIER=demo
        pkg_name=somepkg
        ( false ) &
        wait $! || echo "parent still running" >&2
        echo "reached the end" >&2
    """)
    assert proc.returncode == 0, (
        f"a worker failure must not kill the script: {proc.stderr!r}"
    )
    assert "reached the end" in proc.stderr
    assert "build-chain.sh FAILED" not in proc.stderr, (
        f"worker failure claimed the script died: {proc.stderr!r}"
    )
    assert "package build FAILED (worker)" in proc.stderr, (
        f"worker failure went unreported: {proc.stderr!r}"
    )
    assert "package     : somepkg" in proc.stderr


def test_the_reason_is_pulled_out_of_the_middle_of_root_log(tmp_path: Path) -> None:
    """A tail of root.log is the dnf summary, not the reason.

    dnf prints the "Problem:" chain when it gives up resolving, then keeps
    going for hundreds of lines of transaction bookkeeping. `tail -n 40`
    therefore reliably returns the part that says nothing. Getting at the real
    line meant downloading the run's whole log archive -- which, for one
    Hummingbird run, was a multi-megabyte zip that failed to transfer twice
    before being abandoned.

    So the handler greps the reasons out and prints them ahead of the tail.
    """
    builddir = tmp_path / "build"
    (builddir / "results").mkdir(parents=True)
    (builddir / "results" / "root.log").write_text(
        "\n".join(
            ["DEBUG util.py:1 preparing transaction"]
            + ["Problem: conflicting requests"]
            + ["  - nothing provides perl(:MODULE_COMPAT_5.42.0) needed by libfoo-1.0"]
            # Enough bookkeeping after it to push the reason clear of any tail.
            + [f"DEBUG util.py:{i} Installing : filler-{i}.noarch" for i in range(200)]
        )
    )

    proc = _drive_handler(tmp_path, f"""
        FILTER_TIER=demo
        builddir={builddir}
        pkg_name=libfoo
        false
    """)

    assert proc.returncode != 0
    assert "why" in proc.stderr and "root.log" in proc.stderr, (
        f"no reason section emitted: {proc.stderr!r}"
    )
    assert "nothing provides perl(:MODULE_COMPAT_5.42.0)" in proc.stderr, (
        "the handler printed a tail but not the line that explains the "
        f"failure: {proc.stderr!r}"
    )
    assert "Problem: conflicting requests" in proc.stderr


def test_a_tail_alone_would_have_missed_it(tmp_path: Path) -> None:
    """Guards the premise of the test above rather than assuming it.

    If the filler ever stops being long enough to push the reason out of the
    last 40 lines, the test above would pass on a handler that only tails, and
    silently stop testing anything.
    """
    builddir = tmp_path / "build"
    (builddir / "results").mkdir(parents=True)
    log = builddir / "results" / "root.log"
    log.write_text(
        "\n".join(
            ["Problem: conflicting requests"]
            + [f"DEBUG util.py:{i} Installing : filler-{i}.noarch" for i in range(200)]
        )
    )
    tail = log.read_text().splitlines()[-40:]
    assert not any("Problem:" in line for line in tail), (
        "the reason is inside the last 40 lines, so this fixture no longer "
        "distinguishes a grep from a tail"
    )


def test_a_log_with_no_reason_in_it_still_gets_its_tail(tmp_path: Path) -> None:
    """grep exits 1 on no match, and it must not cost us the tail.

    Note what does NOT protect this: `_on_error` runs `set +e` on its first
    line, so `set -e` is already off by the time the grep runs. The `|| true`
    on that line is defence for a future edit that removes the `set +e`, not
    the thing keeping this green today -- removing it changes nothing
    observable, so this test deliberately does not claim to pin it.

    What this does pin is the shape of the output when a log holds no
    recognised reason, which is the common case for a package that failed at
    compile time rather than in the buildroot: the tail still appears, and no
    empty "why" banner appears above it promising an explanation that is not
    there.
    """
    builddir = tmp_path / "build"
    (builddir / "results").mkdir(parents=True)
    (builddir / "results" / "build.log").write_text("everything was fine here\n")

    proc = _drive_handler(tmp_path, f"""
        FILTER_TIER=demo
        builddir={builddir}
        false
    """)
    assert "build-chain.sh FAILED" in proc.stderr
    assert "tail of" in proc.stderr, (
        f"handler stopped short after an empty grep: {proc.stderr!r}"
    )
    assert "why" not in proc.stderr, (
        "an empty reason section was printed for a log with no reason in it, "
        f"which reads as 'the cause is nothing': {proc.stderr!r}"
    )


def test_a_failed_package_keeps_its_logs_not_only_a_tail(tmp_path: Path) -> None:
    """Printing 40 lines into the job log is not keeping the evidence.

    The GNOME 51.beta bump failed 25 packages in one chain. Each printed its
    own tail at its own time, hours apart, into a 590KB job log -- and every
    practical retrieval path serves only the END of that log, so none of the
    25 errors could be read back afterwards. That is the same archaeology
    BUILDROOT_MANIFESTS exists to end, and mock had already written the answer
    into build.log and root.log both times.

    So when FAILURE_LOGS is set, the handler KEEPS those files, named for the
    package, where the cell's artifact will carry them.
    """
    kept = tmp_path / "kept"
    builddir = tmp_path / "bd" / "results"
    builddir.mkdir(parents=True)
    (builddir / "build.log").write_text("error: Bad exit status from %build\n")
    (builddir / "root.log").write_text("Problem: nothing provides libfoo\n")
    proc = _drive_handler(tmp_path, f"""
        FAILURE_LOGS={kept}
        builddir={tmp_path / "bd"}
        pkg_name=pango
        ( false ) &
        wait $! || true
        echo "reached the end" >&2
    """)
    assert proc.returncode == 0, proc.stderr
    assert (kept / "pango.build.log").read_text() == (
        "error: Bad exit status from %build\n")
    assert (kept / "pango.root.log").read_text() == (
        "Problem: nothing provides libfoo\n")


def test_keeping_logs_is_opt_in_and_never_fatal(tmp_path: Path) -> None:
    """Unset FAILURE_LOGS keeps today's behaviour; an unwritable one must not
    change how the build failed -- a diagnostic that turns a package failure
    into a different failure is worse than none."""
    builddir = tmp_path / "bd" / "results"
    builddir.mkdir(parents=True)
    (builddir / "build.log").write_text("error: boom\n")

    proc = _drive_handler(tmp_path, f"""
        builddir={tmp_path / "bd"}
        pkg_name=pango
        ( false ) &
        wait $! || true
        echo "reached the end" >&2
    """)
    assert proc.returncode == 0 and "reached the end" in proc.stderr

    blocked = tmp_path / "blocked"
    blocked.write_text("I am a file, not a directory")
    proc = _drive_handler(tmp_path, f"""
        FAILURE_LOGS={blocked / "sub"}
        builddir={tmp_path / "bd"}
        pkg_name=pango
        ( false ) &
        wait $! || true
        echo "reached the end" >&2
    """)
    assert proc.returncode == 0, (
        f"an unwritable FAILURE_LOGS changed the outcome: {proc.stderr!r}")
    assert "reached the end" in proc.stderr


def _failure_summary(actions: str | None) -> subprocess.CompletedProcess:
    """Run the real end-of-run failure block for three failed packages."""
    text = SCRIPT.read_text()
    start = text.index("    if [[ ${#failed[@]} -gt 0 ]]; then")
    block = text[start:text.index("\n    fi\n", start) + len("\n    fi\n")]
    env = {k: v for k, v in os.environ.items() if k != "GITHUB_ACTIONS"}
    if actions is not None:
        env["GITHUB_ACTIONS"] = actions
    return subprocess.run(
        ["bash", "-c", 'set -euo pipefail\nerr() { echo "ERROR: $*" >&2; }\n'
         f"failed=(src/a src/b src/c)\nmain() {{\n{block}}}\nmain"],
        capture_output=True, text=True, env=env)


def test_failed_packages_become_one_job_annotation() -> None:
    """The log tail of a long chain does not show the list; annotations do (#1308)."""
    proc = _failure_summary("true")
    assert proc.returncode == 1
    assert proc.stdout.splitlines() == [
        "::error title=build-chain::Failed packages (3): src/a, src/b, src/c"]
    assert "ERROR:   - src/b" in proc.stderr


def test_no_annotation_outside_github_actions() -> None:
    for actions in (None, "false"):
        proc = _failure_summary(actions)
        assert proc.returncode == 1
        assert proc.stdout == ""
        assert "ERROR: Failed packages (3):" in proc.stderr


def _function(name: str) -> str:
    match = re.search(rf"^{name}\(\) \{{.*?^\}}$", SCRIPT.read_text(), re.S | re.M)
    assert match, f"build-chain.sh defines no {name}"
    return match.group(0)


def _annotations(tmp_path: Path, logs: dict[str, str], actions: str = "true",
                 script_dir: Path = ROOT / "scripts") -> list[str]:
    """What the real helpers print for these failed packages and their logs."""
    lines = ["set -eEuo pipefail", f"SCRIPT_DIR={script_dir}", "declare -A FAILURE_REASONS=()",
             _function("_note_failure_reason"), _function("_annotate_failed_packages")]
    for index, (path, text) in enumerate(logs.items()):
        log = tmp_path / f"{index}.log"
        log.write_text(text)
        lines.append(f"_note_failure_reason '{path}' '{log}'")
    lines += ["_annotate_failed_packages " + " ".join(f"'{p}'" for p in logs), "echo survived"]
    proc = subprocess.run(["bash", "-c", "\n".join(lines)], capture_output=True, text=True,
                          env={**os.environ, "GITHUB_ACTIONS": actions})
    assert proc.returncode == 0, proc.stderr
    printed = proc.stdout.splitlines()
    assert printed.pop() == "survived"
    return printed


def test_each_failed_package_says_why_in_its_own_annotation(tmp_path: Path) -> None:
    """libvorbis and libsoup3 failed in run 51335185694 and nothing readable
    said why (#1308)."""
    assert _annotations(tmp_path, {"src/hummingbird/samba": (
        "DEBUG util.py:459:  Curl error (22): The requested URL returned error: 404\n"
        "ERROR: mock failed. Printing build.log:\n"
        "ERROR: Printing root.log:\n"
        "DEBUG util.py:459:  Problem: conflicting requests\n"
        "DEBUG util.py:459:    - nothing provides libicuuc.so.77 needed by librgw2\n"
        "filler\n")}) == [
            "::error title=build-chain samba::Problem: conflicting requests | "
            "- nothing provides libicuuc.so.77 needed by librgw2"]


def test_the_last_reasons_win_and_the_line_is_capped(tmp_path: Path) -> None:
    log = "".join(f"src/file{i}.c:1:2: error: {'x' * 400} \n" for i in range(30))
    (line,) = _annotations(tmp_path, {"src/a": log + "error: Bad exit status from (%build)\n"})
    message = line.removeprefix("::error title=build-chain a::")
    assert len(message) <= 600
    assert message.endswith("error: Bad exit status from (%25build)")
    assert "file29.c" in message and "file0.c" not in message


def test_the_annotation_escapes_workflow_command_characters(tmp_path: Path) -> None:
    (line,) = _annotations(tmp_path, {
        "src/a": "error: 100% broken\rtail\n::error::forged error: two\n"})
    message = line.removeprefix("::error title=build-chain a::")
    assert "100%25 broken" in message
    assert "%" not in message.replace("%25", "")
    assert "\r" not in message


def test_a_log_with_no_known_error_line_shows_how_it_ended(tmp_path: Path) -> None:
    """The end of a worker's log is the ERR trap's banner, which says nothing."""
    log = "compiling\nstopped at step 7\n" + (
        "\n=============== package build FAILED (worker) ===============\n"
        "exit status : 1\nat line     : 612\ncommand     : return 1\n"
        "tier filter : <all>\npackage     : <none in scope>\n" + "=" * 61 + "\n")
    assert _annotations(tmp_path, {"src/a": log}) == [
        "::error title=build-chain a::no known error line; the log ends: "
        "compiling | stopped at step 7"]


def test_only_the_first_eight_packages_are_annotated(tmp_path: Path) -> None:
    """GitHub drops annotations past ten per step."""
    printed = _annotations(tmp_path, {f"src/p{i}": "error: x\n" for i in range(12)})
    assert [line.split("::")[1] for line in printed] == [
        f"error title=build-chain p{i}" for i in range(8)]


def test_no_package_annotation_outside_github_actions(tmp_path: Path) -> None:
    assert _annotations(tmp_path, {"src/a": "error: x\n"}, actions="false") == []


def test_a_broken_report_does_not_change_the_result(tmp_path: Path) -> None:
    assert _annotations(tmp_path, {"src/a": "error: x\n"}, script_dir=tmp_path / "gone") == [
        "::error title=build-chain a::no reason could be read from its log"]


@pytest.mark.parametrize(("mode", "builds_ok"), [("tier", False), ("stream", False), ("tier", True)])
def test_the_final_attempt_supplies_the_reason(tmp_path: Path, mode: str, builds_ok: bool) -> None:
    """A retried package is reported for its second failure, whose output still
    reaches the job log; one that builds on retry is not reported."""
    final = "true" if builds_ok else "{ echo 'error: second'; false; }"
    call = "build_tier t total failed" if mode == "tier" else "build_stream total failed"
    harness = "\n".join([
        "set -eEuo pipefail",
        f"SCRIPT_DIR={tmp_path}/scripts MANIFEST=m JOBS=1 DRY_RUN=false DEADLINE_HIT=false",
        "FILTER_TIERS= FACTORY_TARGET= total=0 failed=()",
        "declare -A FAILURE_REASONS=()",
        "log() { :; }; err() { :; }; _record_result() { :; }; update_local_repo() { :; }",
        "_package_filtered_out() { false; }; _past_deadline() { false; }",
        f"_repo_rpm_count() {{ ls {tmp_path}/rpms | wc -l; }}",
        f"build_package() {{ if [[ -e {tmp_path}/rpms/x ]]; then {final}; "
        f"else touch {tmp_path}/rpms/x; echo 'error: first'; false; fi; }}",
        _function("_note_failure_reason"), _function("_annotate_failed_packages"),
        _function(f"build_{mode}"), call,
        '_annotate_failed_packages "${failed[@]}"',
        'echo "failed=${#failed[@]}"'])
    (tmp_path / "rpms").mkdir()
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "parse-build-order.py").write_text("print('src/a\\t')\n")
    (tmp_path / "scripts" / "report-failed-packages.py").symlink_to(
        ROOT / "scripts" / "report-failed-packages.py")
    proc = subprocess.run(["bash", "-c", harness], capture_output=True, text=True,
                          env={**os.environ, "GITHUB_ACTIONS": "true"})
    assert proc.returncode == 0, proc.stderr
    printed = proc.stdout.splitlines()
    assert printed[0] == "error: first"
    assert printed[1:] == (["failed=0"] if builds_ok else [
        "error: second", "::error title=build-chain a::error: second", "failed=1"])
