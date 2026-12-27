#!/usr/bin/env python3
"""Drop another family's RPMs from a family prefix that opted in (#1498).

manifests/evicted-sources.yaml names, per prefix, the source packages to drop.
A prefix that is not in it is left alone. publish-rpm-wave.sh runs this before
it takes its NEVER SHRINK baseline, so these are the only files the guard does
not count.

Every check runs before the first deletion:

  * a listed source that the cell's build order builds is a mistake in the list;
  * a staged RPM from outside the build order would mix the prefix again, or
    means that source names are being read wrongly;
  * an RPM whose source cannot be read stops the publish.

An RPM that is neither listed nor in the build order is kept and reported: it
needs a reviewed entry before it goes.
"""
from __future__ import annotations

import argparse
import collections
import pathlib
import subprocess

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "manifests" / "evicted-sources.yaml"
SCHEMA = 1


def listed_sources(prefix: str) -> set[str] | None:
    """The source packages to drop from prefix; None if it has not opted in."""
    data = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA:
        raise SystemExit(f"ERROR: {MANIFEST}: unsupported schema")
    entry = data["prefixes"].get(prefix)
    return None if entry is None else set(entry["sources"])


def built_sources(build_order: pathlib.Path) -> set[str]:
    """Source names of a build order: the last component of each path."""
    tiers = yaml.safe_load(build_order.read_text(encoding="utf-8"))["tiers"]
    return {pathlib.PurePosixPath(package["path"]).name
            for tier in tiers for package in tier.get("packages") or []
            if "path" in package}


def by_source(tree: pathlib.Path) -> dict[str, list[pathlib.Path]]:
    """Binary RPMs under tree, grouped by the name in %{SOURCERPM}."""
    result = collections.defaultdict(list)
    for path in sorted(tree.rglob("*.rpm")):
        if path.name.endswith(".src.rpm"):
            continue
        query = subprocess.run(
            ["rpm", "-qp", "--nosignature", "--nodigest", "--qf", "%{SOURCERPM}", str(path)],
            capture_output=True, text=True, check=False)
        source = query.stdout.strip()
        # gtk4-4.23.1-1.el10.src.rpm -> gtk4
        name = source.rsplit("-", 2)[0]
        if query.returncode or not source.endswith(".src.rpm") or name == source:
            raise SystemExit(f"ERROR: cannot read the source package of {path}; evicting nothing")
        result[name].append(path)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--prefix", required=True)
    parser.add_argument("--build-order", type=pathlib.Path, required=True)
    parser.add_argument("--repo", type=pathlib.Path, required=True)
    parser.add_argument("--staged", type=pathlib.Path, required=True)
    args = parser.parse_args()

    listed = listed_sources(args.prefix)
    if listed is None:
        return
    built = built_sources(args.build_order)
    if listed & built:
        raise SystemExit(f"ERROR: {MANIFEST.name} lists sources for {args.prefix} that the build "
                         f"order builds: {', '.join(sorted(listed & built))}")
    strangers = set(by_source(args.staged)) - built
    if strangers:
        raise SystemExit(f"ERROR: staged RPMs come from sources that are not in the build order "
                         f"{args.build_order}: {', '.join(sorted(strangers))}")

    tree = by_source(args.repo)
    count = 0
    for source in sorted(listed & set(tree)):
        print(f"==> evicting source package {source}: "
              f"{', '.join(path.name for path in tree[source])}")
        for path in tree[source]:
            path.unlink()
            count += 1
    print(f"==> evicted {count} RPM(s) of other families from {args.prefix}")
    unlisted = sorted(set(tree) - built - listed)
    if unlisted:
        print(f"::warning::{args.prefix} keeps source packages that its build order does not "
              f"build and {MANIFEST.name} does not list: {', '.join(unlisted)}")


if __name__ == "__main__":
    main()
