"""The first hummingbird legs on the Fedora 44 root (run 33597624514, PR
#630) failed three packages, two ways, neither of which the root caused
and both of which it must answer for:

  * langtable, on every leg since the first (also main's Rawhide-root leg,
    run 33580878734): its %check validates five data files with xmllint,
    and Fedora's spec names no libxml2 because Koji's buildroot happens
    to carry it.  Hummingbird's does not.

  * python-dbus-next and python-aiohappyeyeballs, aarch64 only because
    x86_64 deferred them: Fedora 44's python3-pytest-asyncio 1.1.0
    requires pytest < 9 and Hummingbird ships pytest 9.1.1; mock's best=1
    refuses to settle for the 8.4.2 beside it, and builddep dies before
    rpmbuild starts.

The fixes are a vendored langtable spec that differs from Fedora's by one
BuildRequires, and a bootstrap tier that builds Rawhide's pytest-asyncio
(pytest < 10) so local-build masks Fedora 44's by name.  These tests pin
both to the files the chain reads, so a regeneration or a tidy-up cannot
quietly put either failure back.
"""
from __future__ import annotations

import pathlib
import re

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
ORDER = ROOT / "build-order-hummingbird-desktops.yml"
CATALOG = ROOT / "manifests" / "hummingbird-desktops.yaml"
LANGTABLE = ROOT / "src" / "hummingbird" / "langtable"
LIBFYAML = ROOT / "src" / "hummingbird" / "libfyaml"
GIFLIB = ROOT / "src" / "hummingbird" / "giflib"


def tiers() -> list[dict]:
    return yaml.safe_load(ORDER.read_text(encoding="utf-8"))["tiers"]


def entries() -> dict[str, tuple[str, dict]]:
    """package name -> (tier name, entry)."""
    out = {}
    for tier in tiers():
        for pkg in tier["packages"]:
            out[pkg.get("distgit") or pkg["path"].rsplit("/", 1)[-1]] = (tier["name"], pkg)
    return out


def test_langtable_names_the_xmllint_its_check_runs():
    spec = (LANGTABLE / "langtable.spec").read_text(encoding="utf-8")
    assert re.search(r"^BuildRequires:\s+libxml2\s*$", spec, re.M), (
        "langtable's %check calls xmllint five times; without libxml2 in "
        "BuildRequires the Hummingbird buildroot has no /usr/bin/xmllint"
    )
    assert spec.count("xmllint --noout --relaxng") == 5, "the %check this BuildRequires serves"
    # Otherwise Fedora's packaging: same Source0, same %check, a real sources
    # pin so build-chain.sh verifies the tarball it downloads.
    assert "Source0:        https://github.com/mike-fabian/langtable/releases/download/" in spec
    sources = (LANGTABLE / "sources").read_text(encoding="utf-8")
    assert re.fullmatch(r"SHA512 \(langtable-[\d.]+\.tar\.gz\) = [0-9a-f]{128}\n", sources)


def test_langtable_is_built_from_the_vendored_spec_not_reimported():
    """A `distgit:` key would make run-package-factory-cell.sh import
    Fedora's spec over the vendored one and lose the BuildRequires."""
    order = entries()
    if "langtable" not in order:
        # Only the bluefin parity desktop reaches langtable; with GNOME
        # consumed from utah-packages it can drop out of the order entirely,
        # and then there is nothing to re-import.  The vendored spec stays
        # for the day a root pulls it back in.
        pytest.skip("langtable is not in the current build order")
    tier, entry = order["langtable"]
    assert entry["path"] == "src/hummingbird/langtable"
    assert "distgit" not in entry, entry
    assert tier.startswith("layer-")


def test_libfyaml_names_the_pkg_resources_its_man_pages_import():
    """Issue #1288: linuxdoc imports pkg_resources, which setuptools 82+
    dropped.  `python3-setuptools` would resolve to Hummingbird's newer one."""
    spec = (LIBFYAML / "libfyaml.spec").read_text(encoding="utf-8")
    assert re.search(r"^BuildRequires:\s+python3-pkg_resources\s*$", spec, re.M)
    assert not re.search(r"^BuildRequires:\s+python3-setuptools\s*$", spec, re.M)


def test_libfyaml_is_built_from_the_vendored_spec_not_reimported():
    order = entries()
    if "libfyaml" not in order:
        pytest.skip("libfyaml is not in the current build order")
    _, entry = order["libfyaml"]
    assert entry["path"] == "src/hummingbird/libfyaml"
    assert "distgit" not in entry, entry


def test_giflib_builds_without_its_mingw_subpackages():
    """Issue #1510: Fedora 44's %ucrt64_pkg_name leaves "giflib" unchanged,
    so %mingw_debug_package defines a second giflib-debuginfo."""
    spec = (GIFLIB / "giflib.spec").read_text(encoding="utf-8")
    assert re.findall(r"^%bcond\w*\s+mingw\b.*$", spec, re.M) == ["%bcond mingw 0"]
    # The switch only helps while every MinGW line stays behind it.
    outside = re.sub(r"^%if %\{with mingw\}$.*?^%endif$", "", spec, flags=re.M | re.S)
    outside = outside.split("%changelog")[0].replace("%bcond mingw 0", "")
    code = [line for line in outside.splitlines() if not line.startswith("#")]
    assert not [line for line in code if re.search("mingw|ucrt64", line)]


def test_giflib_is_built_from_the_vendored_spec_not_reimported():
    order = entries()
    if "giflib" not in order:
        pytest.skip("giflib is not in the current build order")
    _, entry = order["giflib"]
    assert entry["path"] == "src/hummingbird/giflib"
    assert "distgit" not in entry, entry


def test_pytest_asyncio_is_built_before_the_first_layer():
    catalog = yaml.safe_load(CATALOG.read_text(encoding="utf-8"))
    declared = {
        p.get("distgit") or p["path"].rsplit("/", 1)[-1]: t["name"]
        for t in catalog["bootstrap"] for p in t["packages"]
    }
    assert declared.get("python-pytest-asyncio", "").startswith("bootstrap-"), (
        "python-pytest-asyncio must be declared in the catalog's bootstrap "
        "tiers, or the next regeneration drops it"
    )
    order = entries()
    tier, entry = order["python-pytest-asyncio"]
    assert tier == declared["python-pytest-asyncio"]
    assert entry.get("distgit") == "python-pytest-asyncio", "Rawhide's 1.4.0 (pytest < 10), not a vendored copy"
    names = [t["name"] for t in tiers()]
    assert names.index(tier) < names.index("layer-00")
    for needer in ("python-dbus-next", "python-aiohappyeyeballs"):
        assert needer in order and names.index(order[needer][0]) > names.index(tier), needer


def test_a_bootstrap_package_is_not_emitted_twice():
    seen = [n for t in tiers() for n in
            (p.get("distgit") or p["path"].rsplit("/", 1)[-1] for p in t["packages"])]
    assert seen.count("python-pytest-asyncio") == 1


def test_the_reason_travels_with_the_declaration():
    text = CATALOG.read_text(encoding="utf-8")
    block = text[text.index("bootstrap-03"):text.index("bootstrap-04")]
    assert "pytest < 9" in block and "33597624514" in block, (
        "the bootstrap-04 comment must say why a test tool sits among the "
        "PEP-517 backends, with the run that showed it"
    )


def test_qt6_qttools_and_its_prereqs_are_built_in_bootstrap_before_kf6_and_appstream():
    catalog = yaml.safe_load(CATALOG.read_text(encoding="utf-8"))
    declared = {
        p.get("distgit") or p["path"].rsplit("/", 1)[-1]: t["name"]
        for t in catalog["bootstrap"] for p in t["packages"]
    }
    for pkg in (
        "qt6-qtlanguageserver",
        "qt6-qtshadertools",
        "qt6-qtdeclarative",
        "qt6-qttools",
    ):
        assert declared.get(pkg, "").startswith("bootstrap-"), (
            f"{pkg} must be declared in catalog bootstrap tiers"
        )

    all_tiers = tiers()
    names = [t["name"] for t in all_tiers]
    seen = [
        p.get("distgit") or p["path"].rsplit("/", 1)[-1]
        for t in all_tiers for p in t["packages"]
    ]
    order = entries()
    for pkg in (
        "qt6-qtlanguageserver",
        "qt6-qtshadertools",
        "qt6-qtdeclarative",
        "qt6-qttools",
    ):
        assert seen.count(pkg) == 1, f"{pkg} emitted {seen.count(pkg)} times"
        tier, entry = order[pkg]
        assert tier == declared[pkg]
        assert entry.get("distgit") == pkg

    assert names.index(order["qt6-qtlanguageserver"][0]) < names.index(order["qt6-qtdeclarative"][0])
    assert names.index(order["qt6-qtshadertools"][0]) < names.index(order["qt6-qtdeclarative"][0])
    assert names.index(order["qt6-qtdeclarative"][0]) < names.index(order["qt6-qttools"][0])

    qttools_idx = names.index(order["qt6-qttools"][0])
    assert qttools_idx < names.index("layer-00")
    for consumer in ("kf6", "kf6-breeze-icons", "kf6-karchive", "kf6-kguiaddons", "appstream"):
        assert consumer in order
        assert qttools_idx < names.index(order[consumer][0]), consumer


@pytest.mark.parametrize(("headers", "consumer"), [
    ("spirv-headers", "spirv-tools"),
    ("vulkan-headers", "vulkan-loader"),
])
def test_headers_are_built_before_the_package_that_needs_their_new_version(headers, consumer):
    """Run 52552994255: the base headers are older than what Rawhide's
    spirv-tools 2026.5 and vulkan-loader 1.4.370 compile against."""
    catalog = yaml.safe_load(CATALOG.read_text(encoding="utf-8"))
    declared = [
        p.get("distgit")
        for t in catalog["bootstrap"] for p in t["packages"]
    ]
    assert headers in declared, f"{headers} must be declared in catalog bootstrap tiers"
    names = [t["name"] for t in tiers()]
    order = entries()
    assert names.index(order[headers][0]) < names.index(order[consumer][0])


def test_enchant2_builds_without_nuspell():
    enchant_dir = ROOT / "src" / "hummingbird" / "enchant2"
    spec = (enchant_dir / "enchant2.spec").read_text(encoding="utf-8")
    assert re.findall(r"^%bcond\w*\s+nuspell\b.*$", spec, re.M) == ["%bcond nuspell 0"]
    assert "%autorelease" not in spec and "%autochangelog" not in spec
    assert re.search(r"^Release:\s+1\.1%\{\?dist\}$", spec, re.M)
    assert "--without-nuspell" in spec
    # No unconditional nuspell dependency or subpackage outside %{with nuspell}.
    outside = re.sub(r"^%if %\{with nuspell\}$.*?^%endif$", "", spec, flags=re.M | re.S)
    outside = (
        outside.split("%changelog")[0]
        .replace("%bcond nuspell 0", "")
        .replace("%{!?with_nuspell:--without-nuspell}", "")
        .replace("--without-nuspell", "")
    )
    code = [line for line in outside.splitlines() if not line.startswith("#")]
    assert not [line for line in code if "nuspell" in line], (
        "nuspell references must stay behind %{with nuspell}"
    )
    assert (enchant_dir / "0001-Use-pkg-config-to-configure-Aspell.patch").is_file()
    sources = (enchant_dir / "sources").read_text(encoding="utf-8")
    assert re.fullmatch(r"SHA512 \(enchant-[\d.]+\.tar\.gz\) = [0-9a-f]{128}\n", sources)


def test_enchant2_is_built_from_the_vendored_spec_not_reimported():
    order = entries()
    tier, entry = order["enchant2"]
    assert entry == {"path": "src/hummingbird/enchant2"}
    assert tier == "layer-01"
