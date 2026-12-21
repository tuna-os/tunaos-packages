#!/usr/bin/env python3
"""Report workflow jobs that do not declare a job-level timeout."""

import argparse
import sys
from pathlib import Path

import yaml


def find_jobs_without_timeouts(root: Path) -> list[tuple[Path, str]]:
    workflows_dir = root / ".github" / "workflows"
    workflows = sorted((*workflows_dir.glob("*.yml"), *workflows_dir.glob("*.yaml")))
    if not workflows:
        raise FileNotFoundError(f"no workflow YAML files found in {workflows_dir}")

    missing = []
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
            if "uses" not in job and job.get("timeout-minutes") is None:
                missing.append((path, name))
    return missing


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, default=Path("."),
                        help="repository checkout to audit (default: current directory)")
    parser.add_argument("--check", action="store_true",
                        help="exit non-zero when jobs are missing timeouts")
    args = parser.parse_args()
    root = args.dir.resolve()

    try:
        missing = find_jobs_without_timeouts(root)
    except (OSError, yaml.YAMLError, ValueError) as error:
        print(f"timeout audit: {error}", file=sys.stderr)
        return 2

    if missing:
        print(f"timeout audit: {len(missing)} non-reusable job(s) lack timeout-minutes:")
        for path, job in missing:
            print(f"  {path.relative_to(root)}::{job}")
    else:
        print("timeout audit: all non-reusable jobs declare timeout-minutes")
    return 1 if args.check and missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
