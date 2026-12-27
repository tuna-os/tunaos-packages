#!/usr/bin/env python3
"""Say why each failed package of a build-chain leg failed (#1252).

Reads the logs build-chain.sh keeps in $FAILURE_LOGS and, when given, the
outcomes it writes to $BUILD_RESULTS_FILE. For each failed package it prints
the first few decisive log lines to the job log and $GITHUB_STEP_SUMMARY, and
emits ONE ::error annotation for all of them, because GitHub caps annotations
per step.

classify-chain-failures.py answers another question (one class and one evidence
line per root cause, for the blocker queue); this one quotes the logs.

With --last-reasons LOG it prints one escaped line for that log instead:
build-chain.sh puts it in the failed package's own annotation (#1308).

It only reports, so it always exits 0. Log text is untrusted: control
characters are dropped, no printed line can start a workflow command, and the
annotation is escaped.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re

MAX_LINES = 6          # per package, in the summary and the job log
MAX_LINE = 240         # characters of one log line
MAX_ENTRY = 300        # escaped characters per package in the annotation
MAX_ANNOTATION = 3500  # escaped characters in the annotation
LAST_REASONS = 4       # lines in a package's own annotation
MAX_REASON = 600       # escaped characters in it
MAX_READ = 16 << 20    # bytes read from the end of a worker's log

LOG_NAME = re.compile(r"(?P<package>.+)\.(?:build|root|spectool|srpm|chain)\.log")
# mock's root.log prefix: "DEBUG util.py:459:  Problem: ..."
MOCK_PREFIX = re.compile(r"^(?:DEBUG|INFO|WARNING|ERROR) \w+\.py:\d+:\s*")
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")

NOISE = re.compile(r"can't create keyring lock|trying next mirror|\bX-?FAIL", re.IGNORECASE)
BAD_EXIT = re.compile(r"Bad exit status from")
DECISIVE = re.compile("|".join((
    # dnf
    r"\bProblem\b[^:]*:", r"nothing provides", r"No match for argument",
    r"Unable to find a match", r"none of the providers can be installed",
    # compilers, linkers and build systems
    r"(?:^|: )(?:fatal )?error(?:\[E\d+\])?: ", r"undefined reference to", r"cannot find -l",
    r"\bERROR: ", r"CMake Error", r"hunks? FAILED",
    # %check: automake, meson, pytest, ctest, TAP
    r"^(?:FAIL|ERROR|FAILED):? +\S", r"^\s*\d+/\d+ .*\b(?:FAIL|ERROR|TIMEOUT)\b",
    r"\*\*\*(?:Failed|Exception|Timeout)", r"^\s*\d+ - .*\((?:Failed|Timeout|SEGFAULT)\)",
    r"^not ok\b(?!.*# (?:TODO|SKIP))",
    # build-chain.sh, in <package>.chain.log
    r"^build-chain: ",
    # sources
    r"requested URL returned error", r"\b404 Client Error", r"checksum mismatch",
    r"Bad (?:source|file):", r"Could not resolve host", r"Max retries exceeded",
    r"\bConnectionError\b", r"Network is unreachable", r"\bdocker://\S+: ",
)))
# dnf prints these for a mirror it then retries with success.
WEAK = re.compile(r"Curl error \(\d+\)|Cannot download|Failed to download")
# What build-chain.sh itself prints around a failure in a worker's log.
OWN_LINES = re.compile(
    r"ERROR: (?:mock failed\. )?Printing (?:build|root)\.log|^={10,}|^--- (?:why|tail of) "
    r"|^(?:exit status|at line|command|tier filter|package) *: ")


def clean(line: str) -> str:
    line = MOCK_PREFIX.sub("", ANSI.sub("", line))
    line = "".join(c if c.isprintable() else " " for c in line).strip()
    # The runner accepts the old `##[command]` form anywhere in a line.
    return line.replace("##[", "## [")


def shorten(line: str, match_end: int = 0, limit: int = MAX_LINE) -> str:
    """At most `limit` characters, with the text that ends at match_end and
    what follows it: that is the error, after a path of any length."""
    if len(line) <= limit:
        return line
    if match_end <= limit // 2:
        return line[:limit - 3] + "..."
    room = limit - 6
    start = max(0, min(match_end - limit // 3, len(line) - room))
    tail = "..." if start + room < len(line) else ""
    return "..." + line[start:start + room] + tail


def decisive(text: str) -> list[str]:
    """The first few lines that say why, or how the log ends."""
    strong: list[str] = []
    weak: list[str] = []
    bad_exit: list[str] = []
    lines = [line for line in map(clean, text.splitlines()) if line]
    for line in lines:
        if NOISE.search(line):
            continue
        for pattern, found in ((BAD_EXIT, bad_exit), (DECISIVE, strong), (WEAK, weak)):
            if match := pattern.search(line):
                quote = shorten(line, match.end())
                if quote not in found:
                    found.append(quote)
                break
    found = strong or weak
    if found or bad_exit:
        # It names the failed section, so keep it after the causes.
        return found[:MAX_LINES - 1] + bad_exit[:1]
    return ["no known error line; the log ends:", *map(shorten, lines[-2:])]


def outcomes(path: pathlib.Path | None) -> dict[str, bool]:
    """Package name -> did its last attempt fail."""
    failed: dict[str, bool] = {}
    if path is None or not path.is_file():
        return failed
    for line in path.read_text(errors="replace").splitlines():
        try:
            record = json.loads(line)
            failed[record["package"].rsplit("/", 1)[-1]] = record["outcome"] != "success"
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    return failed


def collect(logs_dir: pathlib.Path, results: pathlib.Path | None) -> dict[str, list[str]]:
    texts: dict[str, str] = {}
    # build-chain.sh's own reason first: no other log of that package has it.
    for path in sorted(logs_dir.glob("*.log"),
                       key=lambda p: (not p.name.endswith(".chain.log"), p.name)):
        match = LOG_NAME.fullmatch(path.name)
        name = match["package"] if match else path.stem
        texts[name] = texts.get(name, "") + path.read_text(errors="replace") + "\n"
    failed = outcomes(results)
    # A retry that built the package leaves the first attempt's log behind. A
    # log with no outcome is named after a spec that differs from its directory.
    names = {n for n, bad in failed.items() if bad} | {n for n in texts if failed.get(n, True)}
    return {
        shorten(clean(name)): decisive(texts[name]) if name in texts
        else ["no log was kept; search the build step's output for this package"]
        for name in sorted(names)
    }


def escape(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def annotation(report: dict[str, list[str]]) -> str:
    body = escape(f"{len(report)} package(s) failed; the job summary has more lines:")
    for index, (name, lines) in enumerate(report.items()):
        entry = f"{name}: {' | '.join(lines)}"
        # Cut before escaping, so no escape is cut in half.
        while len(escape(entry)) > MAX_ENTRY:
            entry = entry[:-1]
        more = escape(f"\n... and {len(report) - index} more")
        addition = escape("\n" + entry)
        if len(body) + len(addition) + len(more) > MAX_ANNOTATION:
            body += more
            break
        body += addition
    return f"::error::{body}"


def last_reasons(path: pathlib.Path) -> str:
    """The last few error lines of a worker's log, as annotation text."""
    with open(path, "rb") as log:
        log.seek(max(0, log.seek(0, os.SEEK_END) - MAX_READ))
        text = log.read().decode(errors="replace")
    lines = [line for line in map(clean, text.splitlines())
             if line and not OWN_LINES.search(line) and not NOISE.search(line)]
    strong: dict[str, int] = {}
    weak: dict[str, int] = {}
    for line in reversed(lines):
        for pattern, found in ((WEAK, weak), (BAD_EXIT, strong), (DECISIVE, strong)):
            if match := pattern.search(line):
                found.setdefault(line, match.end())
                break
        if len(strong) == LAST_REASONS:
            break
    prefix = ""
    picked = list((strong or weak).items())[:LAST_REASONS]
    if not picked:
        prefix = "no known error line; the log ends: "
        picked = [(line, 0) for line in reversed(lines[-2:])]
    # An equal share each, so a long line cannot push another one out.
    share = (MAX_REASON - len(prefix)) // max(1, len(picked)) - len(" | ")
    reason = " | ".join(shorten(line, end, share) for line, end in reversed(picked))
    # Escaping can still lengthen it. Cut before escaping, from the oldest line.
    while len(escape(prefix + reason)) > MAX_REASON:
        reason = reason[1:]
    return escape(prefix + reason)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--failure-logs", type=pathlib.Path)
    source.add_argument("--last-reasons", type=pathlib.Path, metavar="LOG")
    source.add_argument("--counts", type=pathlib.Path, metavar="RESULTS",
                        help="print 'BUILT FAILED' from the last outcome of each package")
    parser.add_argument("--results", type=pathlib.Path)
    args = parser.parse_args()

    if args.counts:
        last = outcomes(args.counts)
        print(sum(not bad for bad in last.values()), sum(last.values()))
        return

    if args.last_reasons:
        print(last_reasons(args.last_reasons))
        return

    report = collect(args.failure_logs, args.results)
    if not report:
        print("No failed package and no failure log to report.")
        return

    summary = [f"### Failed packages ({len(report)})", ""]
    for name, lines in report.items():
        # Indented and marked: no log line can start with `::`.
        print(f"{name}:")
        for line in lines:
            print(f"  | {line}")
        summary += [f"**{name}**", "", "```text", *(line.replace("```", "'''") for line in lines),
                    "```", ""]
    print(annotation(report))
    if target := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(target, "a", encoding="utf-8") as output:
            output.write("\n".join(summary) + "\n")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # noqa: BLE001 - a report must not fail the job
        print(f"The failure report could not be written: {type(error).__name__}")
