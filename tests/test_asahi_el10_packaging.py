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


KMOD_SPEC = ROOT / "src" / "asahi" / "apple-isp-kmod" / "apple-isp-kmod.spec"
KERNEL_NEVR = "6.16.4-0.hs100.hs+asahi.el10"


def _kmod_spec() -> tuple[str, dict[str, str]]:
    """The spec text with its own %global values expanded, and those values."""
    text = KMOD_SPEC.read_text(encoding="utf-8")
    pins = dict(re.findall(r"^%global (\w+) (\S+)$", text, re.M))
    for _ in range(3):
        text = re.sub(r"%\{(\w+)\}", lambda m: pins.get(m[1], m[0]), text)
    return text, pins


def test_asahi_runtime_tier_builds_the_apple_isp_module() -> None:
    """asahi-runtime is the canary tier, so the PR gate builds the module."""
    order = yaml.safe_load(
        (ROOT / "build-order-asahi-aarch64.yml").read_text(encoding="utf-8")
    )
    tier = next(tier for tier in order["tiers"] if tier["name"] == "asahi-runtime")
    assert "src/asahi/apple-isp-kmod" in {p["path"] for p in tier["packages"]}


def test_apple_isp_module_sources_are_pinned_and_checked_before_use() -> None:
    spec, pins = _kmod_spec()
    sources = dict(re.findall(r"^(Source\d+):\s+(\S+)$", spec, re.M))
    assert f"/-/raw/{pins['distgit_commit']}/patch-6.16-redhat.patch" in sources["Source0"]
    assert f"/linux/{pins['stable_commit']}/" in sources["Source1"]
    for commit in ("distgit_commit", "stable_commit"):
        assert re.fullmatch(r"[0-9a-f]{40}", pins[commit])

    prep = spec.split("\n%prep\n")[1].split("\n%build\n")[0]
    for digest, source, use in (
        ("patch_sha256", "SOURCE0", "git apply"),
        ("dma_sg_sha256", "SOURCE1", "cp -p"),
    ):
        assert re.fullmatch(r"[0-9a-f]{64}", pins[digest])
        check = f'echo "{pins[digest]}  %{{{source}}}" | sha256sum -c -'
        assert prep.index(check) < prep.index(use)


def test_apple_isp_module_is_tied_to_one_kernel_build() -> None:
    spec, pins = _kmod_spec()
    assert f"BuildRequires:  kernel-16k-devel = {KERNEL_NEVR}\n" in spec
    assert (
        f"Requires:       (kernel-16k-modules-core = {KERNEL_NEVR} if kernel-16k-core)\n"
        in spec
    )
    check = spec.split("\n%check\n")[1].split("\n%posttrans\n")[0]
    assert "for name in videobuf2-dma-sg apple-isp; do" in check
    assert "modinfo -F vermagic" in check
    assert f'= "{KERNEL_NEVR}.aarch64+16k"' in check
    # rpm turns %% into %, which silently changes a ${var%% *} expansion.
    assert "%%" not in check


def test_mock_config_offers_only_the_kernel_devel_package_from_hyperscale() -> None:
    """packages-asahi also carries its own m1n1, u-boot and kernel builds."""
    text = (ROOT / "mock" / "centos-stream-10-ci-asahi-aarch64.cfg").read_text(
        encoding="utf-8"
    )
    stanza = text.split("\n[hyperscale-asahi]\n")[1].split("\n[")[0]
    options = dict(re.findall(r"^(\w+)=(.*)$", stanza, re.M))
    assert options["baseurl"].endswith("/hyperscale/aarch64/packages-asahi/")
    assert options["includepkgs"] == "kernel-16k-devel"
    assert options["gpgcheck"] == "1"
    assert options["gpgkey"].endswith("/RPM-GPG-KEY-CentOS-SIG-HyperScale")
