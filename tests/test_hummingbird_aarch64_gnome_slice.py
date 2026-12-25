"""The packaging faults that kept the aarch64 GNOME slice from completing (#1252).

Publish run 51370057976 failed on libvorbis, fprintd and libsoup3, and published
a ppp that Hummingbird's NetworkManager-ppp cannot use. The libsoup3 exemption is
pinned in test_hummingbird_check_exemption.py; the rest is pinned here.
"""
from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
ORDER = ROOT / "build-order-hummingbird-desktops.yml"
CATALOG = ROOT / "manifests" / "hummingbird-desktops.yaml"
DOC = ROOT / "docs" / "HUMMINGBIRD-TARGET.md"
VENDORED = ROOT / "src" / "hummingbird"


def order_entries(name: str) -> list[dict]:
    tiers = yaml.safe_load(ORDER.read_text(encoding="utf-8"))["tiers"]
    return [p for t in tiers for p in t["packages"] if p["path"].rsplit("/", 1)[-1] == name]


def tag(spec: str, name: str) -> str:
    found = re.search(rf"^{name}:\s*(.+?)\s*$", spec, re.M)
    assert found, f"no {name} tag"
    return found[1]


def assert_inputs_are_present(package: str, spec: str) -> None:
    """Every patch and source is beside the spec or pinned in `sources`."""
    directory = VENDORED / package
    pinned = re.findall(r"^SHA512 \((.+)\) = [0-9a-f]{128}$",
                        (directory / "sources").read_text(encoding="utf-8"), re.M)
    values = re.findall(r"^(?:Source|Patch)\d*:\s*(\S+)", spec, re.M)
    assert values
    for value in values:
        name = value.replace("%{name}", package)
        for macro in ("%{version}", "%{gnome_tarball_version}"):
            name = name.replace(macro, tag(spec, "Version"))
        name = name.rsplit("/", 1)[-1]
        assert (directory / name).is_file() or name in pinned, name


def test_libvorbis_has_a_changelog_header():
    """Rawhide's spec has %autochangelog but no %changelog line, so the text
    lands in the last %files section: 'File must begin with "/"'."""
    spec = (VENDORED / "libvorbis" / "libvorbis.spec").read_text(encoding="utf-8")
    assert len(re.findall(r"^%changelog$", spec, re.M)) == 1
    assert "%autochangelog" not in spec and "%autorelease" not in spec
    assert tag(spec, "Epoch") == "1"
    assert tag(spec, "Release") == "20%{?dist}"
    assert_inputs_are_present("libvorbis", spec)


@pytest.mark.parametrize("package", ["libvorbis", "ppp"])
def test_the_vendored_spec_is_not_reimported(package):
    """A `distgit:` key would import Rawhide's spec over the vendored one."""
    assert order_entries(package) == [{"path": f"src/hummingbird/{package}"}]


def test_libfprint_comes_from_distgit_not_the_el10_pin():
    """fprintd 1.94.5 needs libfprint-2 >= 1.94.9; src/deps pins 1.94.8 for EL10."""
    assert order_entries("libfprint") == [
        {"path": "src/hummingbird/libfprint", "distgit": "libfprint"}]
    assert "libfprint" in yaml.safe_load(CATALOG.read_text(encoding="utf-8"))["prefer_distgit"]
    assert order_entries("fprintd") == [{"path": "src/deps/fprintd"}]


def test_ppp_is_held_at_the_version_networkmanager_requires():
    """Hummingbird's NetworkManager-ppp requires exactly ppp = 2.5.1."""
    spec = (VENDORED / "ppp" / "ppp.spec").read_text(encoding="utf-8")
    assert tag(spec, "Version") == "2.5.1"
    assert_inputs_are_present("ppp", spec)


def test_ppp_license_uses_the_canonical_spdx_spelling():
    """Fedora's tag is lower case; rpmlint matches ids case-sensitively and
    lint-generated-rpm.sh treats its `invalid-license` as fatal."""
    spec = (VENDORED / "ppp" / "ppp.spec").read_text(encoding="utf-8")
    assert tag(spec, "License") == (
        "BSD-3-Clause AND Zlib AND LicenseRef-Fedora-Public-Domain"
        " AND BSD-Attribution-HPND-disclaimer AND BSD-4.3TAHOE AND BSD-4-Clause-UC"
        " AND Apache-2.0 AND LGPL-2.0-or-later"
        " AND (GPL-2.0-or-later OR BSD-2-Clause OR BSD-3-Clause OR BSD-4-Clause)"
        " AND GPL-2.0-or-later AND xlock AND GPL-1.0-or-later"
        " AND Mackerras-3-Clause-acknowledgment AND Mackerras-3-Clause"
        " AND HPND-Fenneberg-Livingston AND Sun-PPP AND HPND-INRIA-IMAG"
        " AND Sun-PPP-2000")


@pytest.mark.parametrize("name", ["ppp", "ppp-devel", "ppp-debuginfo", "ppp-debugsource"])
def test_the_newer_ppp_is_withdrawn(name):
    """Without this, dnf prefers the published 2.5.5 over 2.5.1."""
    module = importlib.util.spec_from_file_location(
        "withdrawn_packages", ROOT / "scripts" / "withdrawn_packages.py")
    wp = importlib.util.module_from_spec(module)
    module.loader.exec_module(wp)
    assert wp.is_withdrawn(wp.load(), "hummingbird", name, "2.5.5-1.1.bfin1")


def test_ppp_uses_its_bundled_atm_code():
    """Only Fedora 44's linux-atm-libs provides libatm.so.1, and no image enables
    that repository, so the ratchet refused publish run 51490869850 over it."""
    spec = (VENDORED / "ppp" / "ppp.spec").read_text(encoding="utf-8")
    assert not re.search(r"^BuildRequires:.*linux-atm", spec, re.M)
    preamble = spec.split("\n%description", 1)[0]
    assert re.search(r"^Provides: bundled\(linux-atm\) = 2\.4\.1$", preamble, re.M)
    assert not re.search(r"^%(if|else)", preamble, re.M), "the Provides must be unconditional"
    configure = re.search(r"^%configure .*$", spec, re.M)
    assert configure and "--without-atm" in configure[0].split()
    # A libatm-linked 2.5.1-7 was already built and staged.
    assert tag(spec, "Release") == "8%{?dist}"


def documented_lists(heading: str) -> list[str]:
    """The `packages=` lists of one level-four subsection, up to the next heading."""
    section = DOC.read_text(encoding="utf-8").split(f"\n#### {heading}", 1)[1]
    section = re.split(r"\n#{1,4} ", section, maxsplit=1)[0]
    return re.findall(r"^packages=(\S+)$", section, re.M)


def resolve(packages: str, tmp_path: Path) -> list[str]:
    """The dist-git imports the list needs; the rest are local specs."""
    done = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "resolve-named-packages.py"),
         "--build-order", str(ORDER), "--packages", packages,
         "--paths-file", str(tmp_path / "paths"), "--target", "hummingbird"],
        capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return sorted(done.stdout.split())


def test_the_documented_next_slice_resolves_against_the_real_order(tmp_path):
    lists = documented_lists("After run 51370057976")
    assert lists == ["ppp,libvorbis,samba,libfprint,fprintd,libsoup3,libreport"]
    # Everything else in the list is a vendored or shared local spec.
    assert resolve(lists[0], tmp_path) == ["libfprint", "libreport", "libsoup3", "samba"]


def test_the_lists_after_the_libatm_refusal_resolve_against_the_real_order(tmp_path):
    lists = documented_lists("After run 51490869850")
    assert lists == ["ppp,libvorbis,libfprint,fprintd,libsoup3", "samba,libreport"]
    assert resolve(lists[0], tmp_path) == ["libfprint", "libsoup3"]
    assert resolve(lists[1], tmp_path) == ["libreport", "samba"]


def test_gnome_user_share_is_a_local_spec_not_the_el10_one():
    """No aarch64 repository we enable carries this GNOME root, and utah ships it on
    x86_64, so the measured gap never lists it. The src/deps spec is EL10's: it
    has a vendor tarball and no mod_dnssd. A `distgit:` key would import Rawhide's
    spec over the fixed one."""
    entry = {"path": "src/hummingbird/gnome-user-share"}
    catalog = yaml.safe_load(CATALOG.read_text(encoding="utf-8"))
    assert {"name": "bootstrap-09", "packages": [entry]} in catalog["bootstrap"]
    assert "gnome-user-share" in catalog["prefer_distgit"]
    assert order_entries("gnome-user-share") == [entry]


def test_gnome_user_share_names_its_user_unit_directory():
    """The buildroot has no systemd.pc, so Meson fell back to %{_libdir}/systemd/user
    and canary run 51564296760 stopped at 'File not found: .../usr/lib/systemd/user/
    gnome-user-share-webdav.service' on both architectures."""
    spec = (VENDORED / "gnome-user-share" / "gnome-user-share.spec").read_text(encoding="utf-8")
    meson = re.findall(r"^%meson\b(?!_).*$", spec, re.M)
    assert meson == ["%meson -Dsystemduserunitdir=%{_userunitdir}"]
    assert "%{_userunitdir}/gnome-user-share-webdav.service" in spec.splitlines()
    for need in ("httpd", "mod_dnssd"):
        assert re.search(rf"^Requires:\s+{need}$", spec, re.M), need
    assert "%autochangelog" not in spec and "%autorelease" not in spec
    assert tag(spec, "Release") == "5%{?dist}"
    assert_inputs_are_present("gnome-user-share", spec)


def test_the_list_after_the_published_slice_resolves_against_the_real_order(tmp_path):
    lists = documented_lists("After run 51538762386")
    assert lists == ["gnome-user-share"]
    # A local spec, so nothing is imported from dist-git.
    assert resolve(lists[0], tmp_path) == []


# Served aarch64 source builds that need GLIBC_2.44 or newer, or libcrypto.so.4.
GLIBC_LEAKED = set("""
cosmic-app-library cosmic-applets cosmic-files cosmic-greeter cosmic-idle
cosmic-initial-setup cosmic-launcher cosmic-notifications cosmic-osd cosmic-osk
cosmic-panel cosmic-screenshot cosmic-session cosmic-settings
cosmic-settings-daemon cosmic-term cosmic-workspaces cxx-rust-cssparser ffmpeg
glycin imath pandoc-cli pop-launcher rpm-ostree tuna-desktop
xdg-desktop-portal-cosmic xfwl4 xwayland-satellite zvbi
""".split())
OPENSSL_LEAKED = {"pipewire", "qt6-qtbase", "rpm-ostree", "xorg-x11-server",
                  "xorg-x11-server-Xwayland"}
# Hummingbird's aarch64 index ships every binary we serve from this source.
SHIPPED_BY_HUMMINGBIRD = {"qt6-qtbase"}


def test_the_rebuild_list_resolves_and_covers_both_leaks(tmp_path):
    lists = documented_lists("One rebuild for both leaks")
    # One dispatch. Rawhide's ffmpeg 9.0 changes every soname, so it waits.
    # ffmpeg goes with the two packages its BuildRequires need (#1541).
    assert len(lists) == 2 and lists[1] == "libcdio-paranoia,samba,ffmpeg"
    assert lists[0].startswith("imath,zvbi,glycin,pipewire,"), "GNOME first"
    named = [name for packages in lists for name in packages.split(",")]
    assert len(named) == len(set(named))
    leaked = (GLIBC_LEAKED | OPENSSL_LEAKED) - SHIPPED_BY_HUMMINGBIRD
    assert set(named) == leaked | {"libcdio-paranoia", "samba"}
    for packages in lists:
        resolve(packages, tmp_path)
