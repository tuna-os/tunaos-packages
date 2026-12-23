"""iio-niri must name each target's own Rust toolchain packages.

Issue #1488: a literal `rust` in Build-Depends is unsatisfiable on Debian and
Ubuntu, which call the compiler rustc, so those cells could never build.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import tideforge  # noqa: E402

RECIPE = yaml.safe_load((ROOT / "packages/iio-niri/package.yaml").read_text(encoding="utf-8"))


@pytest.mark.parametrize("target", ["debian", "ubuntu"])
def test_deb_build_depends_name_rustc_not_rust(target: str) -> None:
    control = tideforge.render_deb(RECIPE, target)["debian/control"]
    field = re.search(r"^Build-Depends:(.*(?:\n[ \t].*)*)", control, re.MULTILINE)
    assert field
    names = {item.split()[0] for item in field.group(1).split(",") if item.strip()}
    assert "rust" not in names
    assert {"rustc", "cargo", "pkg-config", "libdbus-1-dev"} <= names


@pytest.mark.parametrize("target", [t for t in RECIPE["targets"] if t not in ("debian", "ubuntu")])
def test_other_targets_keep_the_rust_package(target: str) -> None:
    assert "rust" in tideforge.target_dependencies(RECIPE, target)
