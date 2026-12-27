#!/usr/bin/env python3
"""Resolve a comma-separated list of source package names against a build order.

run-package-factory-cell.sh uses it for a named-package leg (PACKAGES, #1252).
A name matches an entry's `distgit:` value or, if it has none, the last
component of its `path`.  The matching paths go to --paths-file, one per line,
for build-chain.sh --packages-file.  The names to import from dist-git go to
stdout, one per line.  Any malformed or unknown name fails the whole list
before anything is written, so a typo cannot publish a shorter slice.
"""
from __future__ import annotations

import argparse
import pathlib
import re

import yaml

NAME = re.compile(r"[A-Za-z0-9._+-]+")
# Where import-fedora-distgit.py --package puts a package.
IMPORT_DEST = "src/hummingbird"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-order", type=pathlib.Path, required=True)
    parser.add_argument("--packages", required=True, help="Comma-separated source package names")
    parser.add_argument("--target", default="",
                        help="Factory target; entries whose exclude_targets names it do not match")
    parser.add_argument("--paths-file", type=pathlib.Path, required=True)
    args = parser.parse_args()

    wanted = args.packages.split(",")
    malformed = [name for name in wanted if not NAME.fullmatch(name)]
    if malformed:
        raise SystemExit(f"malformed package name(s): {malformed}")

    paths: list[str] = []
    imports: list[str] = []
    found: set[str] = set()
    for tier in yaml.safe_load(args.build_order.read_text())["tiers"]:
        for entry in tier.get("packages") or []:
            path = entry.get("path")
            if not path or args.target in (entry.get("exclude_targets") or []):
                continue
            distgit = entry.get("distgit")
            name = distgit or path.rsplit("/", 1)[-1]
            if name not in wanted:
                continue
            found.add(name)
            if path in paths:  # a two-pass bootstrap lists one path twice
                continue
            if distgit:
                if path != f"{IMPORT_DEST}/{distgit}":
                    raise SystemExit(f"{distgit}: the importer writes {IMPORT_DEST}/{distgit}, "
                                     f"but {args.build_order} builds {path}")
                imports.append(distgit)
            paths.append(path)

    unknown = sorted(set(wanted) - found)
    if unknown:
        raise SystemExit(f"not in {args.build_order} for this target: {', '.join(unknown)}")

    args.paths_file.write_text("".join(f"{path}\n" for path in paths))
    for name in imports:
        print(name)


if __name__ == "__main__":
    main()
