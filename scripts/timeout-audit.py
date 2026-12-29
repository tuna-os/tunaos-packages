#!/usr/bin/env python3
"""Report workflow jobs with a missing, invalid or oversized timeout-minutes."""

import argparse
import math
import re
import sys
from collections.abc import Iterator
from pathlib import Path

import yaml


def _iter_non_reusable_jobs(root: Path) -> Iterator[tuple[Path, str, dict]]:
    workflows_dir = root / ".github" / "workflows"
    workflows = sorted((*workflows_dir.glob("*.yml"), *workflows_dir.glob("*.yaml")))
    if not workflows:
        raise FileNotFoundError(f"no workflow YAML files found in {workflows_dir}")

    for path in workflows:
        workflow = yaml.safe_load(path.read_text())
        if not isinstance(workflow, dict):
            raise ValueError(f"{path}: workflow must be a mapping")
        jobs = workflow.get("jobs")
        if not isinstance(jobs, dict):
            raise ValueError(f"{path}: jobs must be a mapping")
        for name, job in jobs.items():
            if not isinstance(job, dict):
                raise ValueError(f"{path}: job {name!r} must be a mapping")
            if "uses" not in job:
                yield path, name, job


# Jobs that are justified above the global --max, as "workflow::job": ceiling.
# Keep this list short; each entry needs its reason next to it.
JUSTIFIED_CEILINGS = {
    # Self-hosted AWS pool has no 6h hosted-runner limit; the job sets
    # 360 on hosted runners and 660 on the pool (see the comment there).
    ".github/workflows/publish-build-chain-rpms.yml::build": 660,
}

_STRING_LITERAL = re.compile(r"'(?:[^']|'')*'")
_NUMBER_LITERAL = re.compile(r"(?<![\w.-])\d+(?:\.\d+)?(?![\w.-])")


def _timeout_values(timeout: object) -> list[float] | None:
    """Return the minutes a non-None timeout-minutes value can take.

    A number or numeric string gives one value. A GitHub Actions expression
    (${{ ... }}) gives every numeric literal in it, so each branch of
    `cond && 360 || 660` is checked. Returns None when the value is not a
    usable cap: booleans, non-numeric strings, NaN/inf, zero and negatives.
    """
    if isinstance(timeout, bool):
        return None
    if isinstance(timeout, str) and "${{" in timeout:
        expression = _STRING_LITERAL.sub("", timeout)
        return [float(n) for n in _NUMBER_LITERAL.findall(expression)]
    if isinstance(timeout, str):
        try:
            value = float(timeout.strip())
        except ValueError:
            return None
    elif isinstance(timeout, (int, float)):
        value = float(timeout)
    else:
        return None
    if not math.isfinite(value) or value <= 0:
        return None
    return [value]


def audit_timeouts(
    root: Path, max_minutes: int = 60
) -> tuple[
    list[tuple[Path, str]],
    list[tuple[Path, str, object]],
    list[tuple[Path, str, object]],
]:
    missing: list[tuple[Path, str]] = []
    oversized: list[tuple[Path, str, object]] = []
    invalid: list[tuple[Path, str, object]] = []
    for path, name, job in _iter_non_reusable_jobs(root):
        timeout = job.get("timeout-minutes")
        if timeout is None:
            missing.append((path, name))
            continue
        values = _timeout_values(timeout)
        if values is None or any(v <= 0 for v in values):
            invalid.append((path, name, timeout))
            continue
        limit = max(max_minutes, JUSTIFIED_CEILINGS.get(f"{path.relative_to(root)}::{name}", 0))
        if any(v > limit for v in values):
            oversized.append((path, name, timeout))
    return missing, oversized, invalid


def find_jobs_without_timeouts(root: Path) -> list[tuple[Path, str]]:
    missing, _, _ = audit_timeouts(root)
    return missing


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dir",
        type=Path,
        default=Path("."),
        help="repository checkout to audit (default: current directory)",
    )
    parser.add_argument(
        "--max",
        type=int,
        default=60,
        help="maximum allowed numeric timeout-minutes (default: 60)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="exit non-zero when jobs are missing timeouts, invalid, or exceed --max",
    )
    args = parser.parse_args()
    root = args.dir.resolve()

    try:
        missing, oversized, invalid = audit_timeouts(root, args.max)
    except (OSError, yaml.YAMLError, ValueError) as error:
        print(f"timeout audit: {error}", file=sys.stderr)
        return 2

    if missing:
        print(f"timeout audit: {len(missing)} non-reusable job(s) lack timeout-minutes:")
        for path, job in missing:
            print(f"  {path.relative_to(root)}::{job}")
    if oversized:
        print(
            f"timeout audit: {len(oversized)} non-reusable job(s) "
            f"exceed --max {args.max} timeout-minutes:"
        )
        for path, job, timeout in oversized:
            print(f"  {path.relative_to(root)}::{job} ({timeout})")
    if invalid:
        print(
            f"timeout audit: {len(invalid)} non-reusable job(s) "
            "have an unusable timeout-minutes (boolean, non-numeric, zero or negative):"
        )
        for path, job, timeout in invalid:
            print(f"  {path.relative_to(root)}::{job} ({timeout!r})")
    if not missing and not oversized and not invalid:
        print(f"timeout audit: all non-reusable jobs declare timeout-minutes (max {args.max}m)")
    return 1 if args.check and (missing or oversized or invalid) else 0


if __name__ == "__main__":
    raise SystemExit(main())
