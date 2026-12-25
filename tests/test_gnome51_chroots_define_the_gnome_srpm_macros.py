"""Every %gnome_* macro a gnome51 spec uses must exist in its target chroot.

Fedora's gnome-srpm-macros package defines them, and the SRPM is built in the
Fedora mock-runner image, so that step passes. The EL10 and Alma chroots do not
ship the package: libadwaita, gnome-settings-daemon and gnome-session stopped at
"Unknown tag: %gnome_check_version", and mutter then had no matching
gnome-settings-daemon to build against (#1522).
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
USE = re.compile(r"(?<!%)%\{?\??(gnome_(?:check|tarball|major|major_minor)_version)\b")
DEFINITION = re.compile(r"^%(?:global|define)\s+(gnome_\w+)", re.MULTILINE)
CELLS = [
    cell
    for cell in yaml.safe_load((ROOT / "manifests/package-builds.yaml").read_text())["native_builds"]
    if cell["family"] == "gnome51"
]


def chroot_macros(config: str) -> dict[str, str]:
    options: dict = {
        "yum.conf": "", "dnf.conf": "", "macros": {},
        "plugin_conf": {"bind_mount_opts": {"dirs": []}},
    }

    def include(path: str) -> None:
        if path.startswith("/etc/mock/"):  # mock-core-configs' own template
            return
        source = ROOT / "mock" / path
        exec(compile(source.read_text(), str(source), "exec"), environment)

    environment = {"config_opts": options, "include": include}
    include(f"{config}.cfg")
    return options["macros"]


def macros_used(manifest: str) -> dict[str, set[str]]:
    used = {}
    for tier in yaml.safe_load((ROOT / manifest).read_text())["tiers"]:
        for package in tier["packages"]:
            for spec in (ROOT / package["path"]).glob("*.spec"):
                text = spec.read_text(encoding="utf-8", errors="replace")
                if names := set(USE.findall(text)) - set(DEFINITION.findall(text)):
                    used[str(spec.relative_to(ROOT))] = names
    return used


def test_the_six_el10_family_cells_are_covered():
    assert len(CELLS) == 6, [cell["id"] for cell in CELLS]


@pytest.mark.parametrize("cell", CELLS, ids=lambda cell: cell["id"])
def test_the_chroot_defines_every_gnome_macro_its_specs_use(cell):
    used = macros_used(cell["manifest"])
    assert used, "no spec uses the macros; remove mock/gnome-srpm-macros.cfg and this test"
    defined = {name.lstrip("%") for name in chroot_macros(cell["mock_config"])}
    missing = {spec: names - defined for spec, names in used.items() if names - defined}
    assert not missing, missing


@pytest.mark.skipif(not shutil.which("rpm"), reason="needs rpm")
@pytest.mark.parametrize("version,tarball,major,major_minor", [
    ("51.0", "51.0", "51", "51.0"),
    ("1.10.0", "1.10.0", "1", "1.10"),
    ("51~beta.1", "51.beta.1", "51", None),
])
def test_the_values_match_fedoras(version, tarball, major, major_minor):
    macros = chroot_macros(CELLS[0]["mock_config"])
    defines = [arg for name, value in macros.items() if name.startswith("%gnome_")
               for arg in ("--define", f"{name.lstrip('%')} {value}")]

    def value(name: str) -> str:
        return subprocess.run(
            ["rpm", "--define", f"version {version}", *defines, "--eval", f"%{name}"],
            check=True, capture_output=True, text=True).stdout.strip()

    assert value("gnome_tarball_version") == tarball
    assert value("gnome_major_version") == major
    if major_minor:
        assert value("gnome_major_minor_version") == major_minor
    assert value("gnome_check_version") == ""
