"""openjph and opus failed in the hummingbird-aarch64 cell (#1530).

Rawhide switched both specs to `mingw_build_ucrt64` in December 2026. The
Hummingbird buildroot is Fedora 44, which cannot build that:

  * openjph BuildRequires ucrt64-libtiff, which Fedora 44 does not have;
  * Fedora 44's %ucrt64_pkg_name only rewrites a `mingw-` prefix, so
    %mingw_debug_package defines a second <name>-debuginfo (as in #1510).

Both are vendored with the MinGW subpackages off. No image needs them.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
ORDER = ROOT / "build-order-hummingbird-desktops.yml"
PACKAGES = ["openjph", "opus"]


def spec_of(package: str) -> str:
    return (ROOT / "src" / "hummingbird" / package / f"{package}.spec").read_text(encoding="utf-8")


def without_mingw(spec: str) -> list[str]:
    """The spec's code lines that remain when %{with mingw} is false."""
    kept, branches = [], []
    for line in spec.split("%changelog")[0].splitlines():
        if re.match(r"%if", line):
            branches.append(line.split() == ["%if", "%{with", "mingw}"])
        elif re.match(r"%endif", line):
            branches.pop()
        elif not any(branches) and not line.startswith("#"):
            kept.append(line)
    assert not branches
    return kept


@pytest.mark.parametrize("package", PACKAGES)
def test_the_mingw_subpackages_are_off(package):
    spec = spec_of(package)
    switches = re.findall(r"^%bcond\w*\s+mingw\b.*$", spec, re.M)
    assert switches == ["%bcond mingw 0"]
    # The switch only helps while every MinGW line stays behind it.
    kept = [line for line in without_mingw(spec) if line != "%bcond mingw 0"]
    assert not [line for line in kept if re.search("mingw|ucrt64", line)]


@pytest.mark.parametrize("package", PACKAGES)
def test_the_release_does_not_depend_on_dist_git_history(package):
    """%autorelease counts commits that a vendored copy does not have, and
    falls back to 1, which sorts below what Fedora ships."""
    spec = spec_of(package)
    assert "%autorelease" not in spec and "%autochangelog" not in spec
    assert re.search(r"^Release:\s+\d+\.1%\{\?dist\}$", spec, re.M)


@pytest.mark.parametrize("package", PACKAGES)
def test_every_input_is_vendored_or_pinned(package):
    spec = spec_of(package)
    directory = ROOT / "src" / "hummingbird" / package
    pinned = re.findall(r"^SHA512 \((.+)\) = [0-9a-f]{128}$",
                        (directory / "sources").read_text(encoding="utf-8"), re.M)
    macros = dict(re.findall(r"^%global (\w+) (\S+)$", spec, re.M))
    for tag in ("Name", "Version"):
        macros[tag.lower()] = re.search(rf"^{tag}:\s*(\S+)", spec, re.M)[1]
    values = re.findall(r"^(?:Source|Patch)\d*:\s*(\S+)", spec, re.M)
    assert values
    for value in values:
        value = re.sub(r"%\{\?.*?\}\}", "", value)
        name = re.sub(r"%\{(\w+)\}", lambda m: macros[m[1]], value).rsplit("/", 1)[-1]
        assert (directory / name).is_file() or name in pinned, name


@pytest.mark.parametrize("package", PACKAGES)
def test_the_vendored_spec_is_not_reimported(package):
    """A `distgit:` key would import Rawhide's spec over the vendored one."""
    tiers = yaml.safe_load(ORDER.read_text(encoding="utf-8"))["tiers"]
    found = [p for t in tiers for p in t["packages"] if p["path"].rsplit("/", 1)[-1] == package]
    assert found == [{"path": f"src/hummingbird/{package}"}]
