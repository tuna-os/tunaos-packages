#!/usr/bin/env python3
"""Report workflow jobs missing timeout-minutes or exceeding a max cap."""

import argparse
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


def audit_timeouts(
    root: Path, max_minutes: int = 60
) -> tuple[list[tuple[Path, str]], list[tuple[Path, str, int]]]:
    missing: list[tuple[Path, str]] = []
    oversized: list[tuple[Path, str, int]] = []
    for path, name, job in _iter_non_reusable_jobs(root):
        timeout = job.get("timeout-minutes")
        if timeout is None:
            missing.append((path, name))
        elif isinstance(timeout, int) and not isinstance(timeout, bool) and timeout > max_minutes:
            oversized.append((path, name, timeout))
    return missing, oversized


def find_jobs_without_timeouts(root: Path) -> list[tuple[Path, str]]:
    missing, _ = audit_timeouts(root)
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
        help="maximum allowed integer timeout-minutes (default: 60)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="exit non-zero when jobs are missing timeouts or exceed --max",
    )
    args = parser.parse_args()
    root = args.dir.resolve()

    try:
        missing, oversized = audit_timeouts(root, args.max)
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
    if not missing and not oversized:
        print(
            f"timeout audit: all non-reusable jobs declare timeout-minutes "
            f"(max {args.max}m)"
        )
    return 1 if args.check and (missing or oversized) else 0


if __name__ == "__main__":
    raise SystemExit(main())
