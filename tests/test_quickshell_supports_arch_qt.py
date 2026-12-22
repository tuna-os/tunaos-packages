"""quickshell must be a release that compiles against the Qt that Arch ships.

Arch is rolling: it moved to Qt 6.12, whose QMetaType refuses incomplete types.
quickshell 0.3.0 then stopped compiling in tideforge-quickshell-arch-aarch64
(run 50951502354):

    qmetatype.h:381:23: error: static assertion failed:
        Meta Types must be fully defined

Upstream's 0.3.2 changelog says "Added support for Qt 6.12".
"""
from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
RECIPE = ROOT / "packages" / "quickshell" / "package.yaml"
FIRST_WITH_QT_6_12 = (0, 3, 2)


def test_the_recipe_is_new_enough_for_qt_6_12():
    recipe = yaml.safe_load(RECIPE.read_text(encoding="utf-8"))
    assert tuple(map(int, recipe["version"].split("."))) >= FIRST_WITH_QT_6_12


def test_the_source_is_the_declared_version():
    recipe = yaml.safe_load(RECIPE.read_text(encoding="utf-8"))
    version = recipe["version"]
    assert recipe["source"]["url"].endswith(f"/v{version}.tar.gz")
    assert recipe["source"]["directory"] == f"quickshell-{version}"
