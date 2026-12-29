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


# Jobs justified above --max (default 60), as "workflow::job": ceiling.
JUSTIFIED_CEILINGS = {
    # Grandfathered pre-existing >60m cap (4.5h CHAIN_BUDGET_SECONDS); pending p95 tuning (#1360).
    ".github/workflows/alma-recipe-chain-ci.yml::native": 360,
    # Workflow cites 360m factory ceiling (run 32652552159); pending p95 tuning (#1360).
    ".github/workflows/backport-deb-chain.yml::chain": 360,
    # Grandfathered pre-existing >60m cap (GHCR prefix publish); pending p95 tuning (#1360).
    ".github/workflows/build-chain-fanout.yml::publish": 120,
    # Grandfathered pre-existing >60m cap (concurrent band-shard RPMs); pending p95 tuning (#1360).
    ".github/workflows/chain-band.yml::shard": 300,
    # Workflow pins 360m on hosted & AWS paths (#480 partial resume); pending p95 tuning (#1360).
    ".github/workflows/package-factory-cell.yml::build": 360,
    # Workflow cites #821 6h limit for Hummingbird fan-out (#1409); pending p95 tuning (#1360).
    ".github/workflows/package-factory-hummingbird-fanout.yml::shared": 360,
    # Workflow cites #821 6h limit for Hummingbird fan-out (#1409); pending p95 tuning (#1360).
    ".github/workflows/package-factory-hummingbird-fanout.yml::owners": 360,
    # Grandfathered pre-existing >60m cap (fan-out collector, #1409); pending p95 tuning (#1360).
    ".github/workflows/package-factory-hummingbird-fanout.yml::collect": 360,
    # Self-hosted AWS pool has no 6h limit; workflow documents 360/660 split (run 46895998535).
    ".github/workflows/publish-build-chain-rpms.yml::build": 660,
    # Workflow cites run 51010366112 (~50m for 23 GB OCI upload); pending p95 tuning (#1360).
    ".github/workflows/publish-build-chain-rpms.yml::publish": 120,
    # Grandfathered pre-existing >60m cap (immutable ORAS publish); pending p95 tuning (#1360).
    ".github/workflows/publish-build-chain-rpms.yml::publish-oras": 180,
    # Grandfathered pre-existing >60m cap (ORAS seed bootstrap); pending p95 tuning (#1360).
    ".github/workflows/publish-build-chain-rpms.yml::bootstrap-oras": 180,
    # Grandfathered pre-existing >60m cap (OCI candidate rehearsal); pending p95 tuning (#1360).
    ".github/workflows/publish-oci-candidate.yml::candidate": 120,
    # Grandfathered pre-existing >60m cap (Arch package publish build); pending p95 tuning (#1360).
    ".github/workflows/publish-tideforge-arch.yml::build": 180,
    # Grandfathered pre-existing >60m cap (Gentoo gpkg publish build); pending p95 tuning (#1360).
    ".github/workflows/publish-tideforge-gentoo.yml::build": 240,
    # Grandfathered pre-existing >60m cap (Tideforge RPM publish build); pending p95 tuning (#1360).
    ".github/workflows/publish-tideforge-rpms.yml::build": 180,
    # Grandfathered pre-existing >60m cap (reproducibility rebuilds); pending p95 tuning (#1360).
    ".github/workflows/reproducibility-verifier.yml::rebuild": 180,
    # Grandfathered pre-existing >60m cap (upstream drift remeasure); pending p95 tuning (#1360).
    ".github/workflows/upstream-drift.yml::remeasure": 90,
    # Grandfathered pre-existing >60m cap (Wolfi OCI publish; run 47040056100); p95 TBD (#1360).
    ".github/workflows/wolfi-publish.yml::publish": 360,
    # Workflow cites 300m limit for KF6/Qt melange builds (#1123); pending p95 tuning (#1360).
    ".github/workflows/wolfi-recipes.yml::build": 300,
}

_STRING_LITERAL = re.compile(r"'(?:[^']|'')*'")
_NUMBER_LITERAL = re.compile(r"(?<![\w.-])\d+(?:\.\d+)?(?![\w.-])")
_NEGATIVE_LITERAL = re.compile(r"(?<![\w.])-\s*\d+(?:\.\d+)?")
_HEX_LITERAL = re.compile(r"(?<![\w.])0[xX][0-9a-fA-F]+")
_SCI_LITERAL = re.compile(r"(?<![\w.])\d+(?:\.\d+)?[eE][+-]?\d+")


def _timeout_values(timeout: object) -> list[float] | None:
    """Return the minutes a non-None timeout-minutes value can take.

    A number or numeric string gives one value. A GitHub Actions expression
    (${{ ... }}) gives every numeric literal in it, so each branch of
    `cond && 360 || 660` is checked. Returns None when the value is not a
    usable cap: booleans, non-numeric strings, NaN/inf, zero, negatives,
    or expressions with negative, hex, scientific or zero numeric literals.
    """
    if isinstance(timeout, bool):
        return None
    if isinstance(timeout, str) and "${{" in timeout:
        expression = _STRING_LITERAL.sub("", timeout)
        if (
            _NEGATIVE_LITERAL.search(expression)
            or _HEX_LITERAL.search(expression)
            or _SCI_LITERAL.search(expression)
        ):
            return None
        literals = _NUMBER_LITERAL.findall(expression)
        if not literals:
            return None
        values = [float(n) for n in literals]
        if any(not math.isfinite(v) or v <= 0 for v in values):
            return None
        return values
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
