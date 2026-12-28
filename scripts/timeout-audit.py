#!/usr/bin/env python3
"""Report workflow jobs missing timeout-minutes or exceeding a max cap."""

import argparse
import math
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


def _parse_numeric_timeout(timeout: object) -> tuple[bool, float | None]:
    """Classify a non-None timeout-minutes value.

    Returns (True, None) for booleans and GitHub Actions expressions (${{ ... }}).
    Returns (False, value) for numeric values (int, float, numeric str).
    Returns (False, None) for invalid/non-numeric non-expression values.
    """
    if isinstance(timeout, bool):
        return True, None
    if isinstance(timeout, str):
        if "${{" in timeout:
            return True, None
        try:
            value = float(timeout.strip())
        except ValueError:
            return False, None
        return (False, None) if math.isnan(value) else (False, value)
    if isinstance(timeout, (int, float)):
        value = float(timeout)
        return (False, None) if math.isnan(value) else (False, value)
    return False, None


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
        exempt, numeric = _parse_numeric_timeout(timeout)
        if exempt:
            continue
        if numeric is None:
            invalid.append((path, name, timeout))
        elif numeric > max_minutes:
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
            "have non-numeric timeout-minutes without an expression:"
        )
        for path, job, timeout in invalid:
            print(f"  {path.relative_to(root)}::{job} ({timeout!r})")
    if not missing and not oversized and not invalid:
        print(
            f"timeout audit: all non-reusable jobs declare timeout-minutes "
            f"(max {args.max}m)"
        )
    return 1 if args.check and (missing or oversized or invalid) else 0


if __name__ == "__main__":
    raise SystemExit(main())
