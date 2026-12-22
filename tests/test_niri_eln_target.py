"""Tests for Niri stack Wave 1 on Fedora ELN (EL11).

Issue tuna-os/tunaos-packages#560:
Bring up the Niri/DMS stack on Fedora ELN in dependency waves so each PR's
isolated Tideforge build-and-verify gate can resolve every dependency from ELN
or already-published rpm/eln indexes.
"""
from __future__ import annotations

from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
TARGET_QUEUES = ROOT / "manifests" / "target-queues" / "niri.yaml"
DEP_TREES = ROOT / "manifests" / "dependency-trees" / "niri.yaml"

WAVE1_PREREQS = (
    "cli11-devel",
    "libunwind-devel",
    "ninja-build",
    "libseat",
    "wayland-protocols",
    "cpptrace-devel",
)
ELN_ROOTS = ("niri", "quickshell", "greetd", "dgop", "danksearch")
ALMA_MIRRORED_NIRI_RECIPES = ("dms", "dms-cli", "dms-greeter", "iio-niri")


def load_recipe(name: str) -> dict:
    return yaml.safe_load((ROOT / "packages" / name / "package.yaml").read_text(encoding="utf-8"))


def test_niri_dependency_tree_and_target_queue_declare_eln() -> None:
    queue_data = yaml.safe_load(TARGET_QUEUES.read_text(encoding="utf-8"))
    tree_data = yaml.safe_load(DEP_TREES.read_text(encoding="utf-8"))

    assert "eln" in tree_data["targets"]
    assert "eln" in queue_data["queues"]

    eln_queue = queue_data["queues"]["eln"]
    assert eln_queue["format"] == "rpm"
    assert eln_queue["implementation"] == "tideforge-rpm"
    assert eln_queue["gates"]
    assert eln_queue["roots"] == list(ELN_ROOTS)

    nodes = set(tree_data["nodes"])
    for root in eln_queue["roots"]:
        assert root in nodes
        recipe = load_recipe(root)
        assert "eln" in recipe["targets"], root


@pytest.mark.parametrize("package", WAVE1_PREREQS + ELN_ROOTS)
def test_niri_eln_recipes_declare_eln_and_preserve_el10_deps(package: str) -> None:
    recipe = load_recipe(package)
    assert "eln" in recipe["targets"], package

    deps = recipe.get("dependencies") or {}
    for phase in ("build", "runtime"):
        targets_map = (deps.get(phase) or {}).get("targets") or {}
        if "el10" in targets_map:
            assert "eln" in targets_map, (package, phase)
            expected = list(targets_map["el10"])
            if package == "quickshell" and phase == "build":
                # Fedora-family naming: wayland-protocols ships as
                # wayland-protocols-devel, and vulkan-headers is not pulled
                # in transitively (CMake find_package(VulkanHeaders)).
                expected = [
                    "wayland-protocols-devel" if d == "wayland-protocols" else d
                    for d in expected
                ] + ["vulkan-headers"]
            assert targets_map["eln"] == expected, (package, phase)


@pytest.mark.parametrize("package", ALMA_MIRRORED_NIRI_RECIPES)
def test_niri_alma_mirror_targets_are_preserved(package: str) -> None:
    recipe = load_recipe(package)
    assert "alma10" in recipe["targets"], package
    assert "alma10-kitten" in recipe["targets"], package


def test_quickshell_prepare_fixes_gcc16_member_pointer_constexpr() -> None:
    """ELN's GCC 17 rejects `signal == nullptr` in `if constexpr`; the recipe
    must rewrite those tests (as Wolfi's gcc16 patch does) before building."""
    recipe = load_recipe("quickshell")
    prepare = "\n".join(recipe["build"]["prepare"])
    assert "is_null_pointer_v<decltype(signal)>" in prepare
    assert "is_null_pointer_v<decltype(updatedPtr)>" in prepare
    assert "src/core/util.hpp" in prepare
    assert "src/dbus/properties.hpp" in prepare
