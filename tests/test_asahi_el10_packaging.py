"""Asahi EL10 aarch64 packaging invariants for tunaos-packages#1117."""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]

_spec = importlib.util.spec_from_file_location(
    "ghcr_repo_mirror", ROOT / "scripts" / "ghcr_repo_mirror.py"
)
_mirror = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mirror)


def test_asahi_publish_prefix_is_routed_to_ghcr() -> None:
    """Publish fails closed unless asahi/10-stream-aarch64/ is in GHCR_ROUTES."""
    assert (
        _mirror.route("asahi/10-stream-aarch64")
        == "tuna-os/tunaos-repo/asahi-10-stream-aarch64:current"
    )


def test_update_m1n1_hook_installs_at_verified_kernel_install_path() -> None:
    """tunaOS verify-asahi-image.sh and Fedora asahi-scripts expect 15-update-m1n1.install."""
    hook_dir = ROOT / "src" / "asahi" / "update-m1n1-hook"
    spec_text = (hook_dir / "update-m1n1-hook.spec").read_text(encoding="utf-8")
    assert (hook_dir / "15-update-m1n1.install").is_file()
    assert not (hook_dir / "60-update-m1n1.install").exists()
    assert "Source0:        15-update-m1n1.install" in spec_text
    assert "/lib/kernel/install.d/15-update-m1n1.install" in spec_text


def test_tiny_dfr_librsvg_floor_is_satisfied_by_el10() -> None:
    """EL10 AppStream ships librsvg2 2.57.1; tiny-dfr 0.3.7 only needs >= 2.50."""
    spec_text = (ROOT / "src" / "asahi" / "tiny-dfr" / "tiny-dfr.spec").read_text(
        encoding="utf-8"
    )
    match = re.search(r"pkgconfig\(librsvg-2\.0\)\s*>=\s*([0-9]+\.[0-9]+)", spec_text)
    assert match, "expected pkgconfig(librsvg-2.0) >= <ver> BuildRequires"
    major, minor = (int(part) for part in match.group(1).split("."))
    assert (major, minor) <= (2, 57), f"floor {match.group(1)} exceeds EL10 2.57.1"


def test_asahi_runtime_tier_builds_tiny_dfr_from_the_recipe_pins() -> None:
    """The chain fetches sources unchecked, so %prep must verify the recipe's digests."""
    order = yaml.safe_load(
        (ROOT / "build-order-asahi-aarch64.yml").read_text(encoding="utf-8")
    )
    tier = next(tier for tier in order["tiers"] if tier["name"] == "asahi-runtime")
    assert {"src/asahi/update-m1n1-hook", "src/asahi/tiny-dfr"} <= {
        package["path"] for package in tier["packages"]
    }

    recipe = yaml.safe_load(
        (ROOT / "packaging" / "tiny-dfr" / "package.yaml").read_text(encoding="utf-8")
    )
    spec_text = (ROOT / "src" / "asahi" / "tiny-dfr" / "tiny-dfr.spec").read_text(
        encoding="utf-8"
    )
    pins = dict(re.findall(r"^%global (\w+) (\S+)$", spec_text, re.M))
    assert recipe["source"]["directory"] == f"tiny-dfr-{pins['commit']}"
    assert pins["source_sha256"] == recipe["source"]["sha256"]
    assert pins["vendor_sha256"] == recipe["sources"][0]["sha256"]

    prep = spec_text.split("\n%prep\n")[1].split("\n%build\n")[0]
    source_check = 'echo "%{source_sha256}  %{SOURCE0}" | sha256sum -c -'
    vendor_check = 'echo "%{vendor_sha256}  %{SOURCE1}" | sha256sum -c -'
    assert prep.index(source_check) < prep.index("%autosetup")
    assert prep.index(vendor_check) < prep.index("tar -xzf %{SOURCE1}")


def test_tiny_dfr_requires_cairo_gobject() -> None:
    """cairo-sys-rs probes cairo-gobject.pc, which no other EL10 devel package pulls in."""
    spec_text = (ROOT / "src" / "asahi" / "tiny-dfr" / "tiny-dfr.spec").read_text(
        encoding="utf-8"
    )
    build_requires = re.findall(r"^BuildRequires:\s*(\S+)", spec_text, re.M)
    assert "pkgconfig(cairo-gobject)" in build_requires


def test_tiny_dfr_disables_the_empty_debugsource_package() -> None:
    """The cargo release build records no source paths, so rpmbuild rejects debugsource."""
    spec_text = (ROOT / "src" / "asahi" / "tiny-dfr" / "tiny-dfr.spec").read_text(
        encoding="utf-8"
    )
    assert re.search(r"^%undefine _debugsource_packages$", spec_text, re.M)
