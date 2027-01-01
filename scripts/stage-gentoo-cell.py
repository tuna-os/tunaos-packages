#!/usr/bin/env python3
"""Stage one Gentoo cell's gpkgs under the binhost layout.

Usage: stage-gentoo-cell.py <recipe> <artifacts dir> <stage dir>

A cell's artifacts are flat, but a wave builds several packages, and Portage's
binpkg-multi-instance layout wants each under its own <category>/<name>/: its
bintree leaves a gpkg in another package's directory out of `Packages`.
"""
from __future__ import annotations

import argparse
import pathlib
import shutil
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import tideforge  # noqa: E402  (needs the path above)


def fail(message: str) -> None:
    sys.exit(f"stage-gentoo-cell: {message}")


def stage_cell(recipe_path: pathlib.Path, artifacts: pathlib.Path, stage: pathlib.Path) -> None:
    unstaged = set(artifacts.glob("*.gpkg.tar"))
    for path in tideforge.gentoo_wave_recipes(recipe_path):
        atom = tideforge.gentoo_atom(tideforge.load_yaml(path))
        name = atom.split("/", 1)[1]
        # The digit keeps `foo` from also claiming `foo-data`'s gpkg.
        matches = sorted(artifacts.glob(f"{name}-[0-9]*.gpkg.tar"))
        if not matches:
            fail(f"no gpkg for {atom} in {artifacts}")
        (stage / atom).mkdir(parents=True, exist_ok=True)
        for gpkg in matches:
            shutil.copyfile(gpkg, stage / atom / gpkg.name)
            unstaged.discard(gpkg)
    if unstaged:
        fail(f"unstaged gpkg(s): {', '.join(sorted(path.name for path in unstaged))}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recipe", type=pathlib.Path)
    parser.add_argument("artifacts", type=pathlib.Path)
    parser.add_argument("stage", type=pathlib.Path)
    args = parser.parse_args()
    stage_cell(args.recipe, args.artifacts, args.stage)


if __name__ == "__main__":
    main()
