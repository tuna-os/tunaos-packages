"""Tests for Niri stack Wave 1 on Fedora ELN (EL11).

Issue tuna-os/tunaos-packages#560:
Bring up the Niri/DMS stack on Fedora ELN in dependency waves so each PR's
isolated Tideforge build-and-verify gate can resolve every dependency from ELN
or already-published rpm/eln indexes.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import tideforge  # noqa: E402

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
ELN_ROOTS = (
    "niri",
    "quickshell",
    "greetd",
    "dms",
    "dms-cli",
    "dms-greeter",
    "dgop",
    "danksearch",
    "iio-niri",
    "swaylock",
    "swayidle",
)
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


def test_quickshell_is_new_enough_for_eln_toolchain() -> None:
    """0.3.0 fails on ELN (GCC 17 / Qt 6.12) with `Meta Types must be fully
    defined` in the hyprland, i3 and pipewire moc objects. 0.3.2 fixes that
    error only; the separate GCC 17 compile crash and link failures are
    covered by the tests below."""
    recipe = load_recipe("quickshell")
    version = tuple(int(x) for x in str(recipe["version"]).split("."))
    assert version >= (0, 3, 2)
    assert recipe["version"] in recipe["source"]["url"]
    assert recipe["source"]["directory"] == f"quickshell-{recipe['version']}"


GCC17_GUARD = (
    'if(CMAKE_CXX_COMPILER_ID STREQUAL "GNU" '
    "AND CMAKE_CXX_COMPILER_VERSION VERSION_GREATER_EQUAL 17)"
)


GCC17_BLOCK = [
    GCC17_GUARD,
    "add_compile_options(-fno-ipa-cp -fno-ipa-icf)",
    "add_link_options(-fno-ipa-cp -fno-lto)",
    "endif()",
]


def test_quickshell_eln_spec_works_around_gcc17() -> None:
    """GCC 17 segfaults in its IPA inline pass on quickshell-core without
    -fno-ipa-cp. Undefined `._assume.0` clones then break the final link from
    two places: the LTO link (-fno-lto at link time) and the native code of the
    pipewire objects (-fno-ipa-icf at compile time). -fno-lto must stay out of
    the compile options, where it crashes GCC on peak.cpp. The rendered spec
    must patch the flags in before configuring, for GCC >= 17 only, and must
    append to the distro hardening flags rather than replace them."""
    rendered = tideforge.render_rpm(load_recipe("quickshell"), "eln")
    spec = next(text for name, text in rendered.items() if name.endswith(".spec"))
    before_cmake, found, _ = spec.partition("\n%cmake ")
    assert found
    # The spec carries the sed command, so its line breaks are literal \n.
    assert "\\n".join(GCC17_BLOCK) in before_cmake
    assert "-DCMAKE_CXX_FLAGS" not in spec
    assert "CXXFLAGS=" not in spec


def run_quickshell_prepare(source: Path) -> subprocess.CompletedProcess:
    script = tideforge.prepare_commands(load_recipe("quickshell"))
    return subprocess.run(["bash", "-euc", script], cwd=source, check=False)


def test_quickshell_prepare_inserts_the_guarded_block_after_project(tmp_path: Path) -> None:
    cmakelists = tmp_path / "CMakeLists.txt"
    cmakelists.write_text(
        "cmake_minimum_required(VERSION 3.20)\n"
        'project(quickshell VERSION "0.3.2" LANGUAGES CXX C)\n'
        "add_subdirectory(src)\n",
        encoding="utf-8",
    )
    assert run_quickshell_prepare(tmp_path).returncode == 0
    assert cmakelists.read_text(encoding="utf-8").splitlines() == [
        "cmake_minimum_required(VERSION 3.20)",
        'project(quickshell VERSION "0.3.2" LANGUAGES CXX C)',
        *GCC17_BLOCK,
        "add_subdirectory(src)",
    ]


def test_quickshell_prepare_fails_when_the_project_line_changes(tmp_path: Path) -> None:
    (tmp_path / "CMakeLists.txt").write_text("project(renamed)\n", encoding="utf-8")
    assert run_quickshell_prepare(tmp_path).returncode != 0


def eln_spec(package: str) -> str:
    rendered = tideforge.render_rpm(load_recipe(package), "eln")
    return next(text for name, text in rendered.items() if name.endswith(".spec"))


def spec_section(spec: str, name: str) -> list[str]:
    """Lines of one spec section, up to the next section header."""
    lines = spec.splitlines()
    body = lines[lines.index(name) + 1:]
    end = next(
        (i for i, line in enumerate(body) if line in ("%build", "%install", "%check", "%files", "%changelog")),
        len(body),
    )
    return body[:end]


def test_swaylock_eln_spec_enables_pam_and_ships_its_pam_service() -> None:
    """Without libpam, swaylock's `auto` feature silently builds the shadow
    variant, which cannot unlock unless it is setuid. Without the PAM service
    file, the locked session cannot be unlocked either."""
    spec = eln_spec("swaylock")
    build = "\n".join(spec_section(spec, "%build"))
    assert "-Dpam=enabled" in build
    # %meson passes --sysconfdir=/etc; an override would move the service file.
    assert "sysconfdir" not in build
    assert "BuildRequires: pam-devel" in spec.splitlines()

    files = [line.split()[-1] for line in spec_section(spec, "%files") if line.strip()]
    assert "/etc/pam.d/swaylock" in files
    assert not [path for path in files if path.startswith("/usr/etc")]


def test_swayidle_eln_spec_requires_logind() -> None:
    """`logind` is an `auto` feature upstream. Without it, before-sleep, lock
    and unlock hooks are compiled out, so the screen is not locked on suspend."""
    spec = eln_spec("swayidle")
    build = "\n".join(spec_section(spec, "%build"))
    assert "-Dlogind=enabled" in build
    assert "-Dlogind-provider=systemd" in build
    assert "BuildRequires: systemd-devel" in spec.splitlines()
