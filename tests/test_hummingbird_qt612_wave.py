"""The Qt 6.12 wave must be buildable in one publish run (#1600).

build-chain.sh runs tiers in sequence and builds one tier in parallel, so a
package needs every BuildRequires of the wave in an earlier tier.  Run
52634750547 lost 51 packages: qtlanguageserver was not in the build order and
kf6-kguiaddons sat five tiers ahead of the Qt modules it builds against.
"""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
ORDER = ROOT / "build-order-hummingbird-desktops.yml"
DOC = ROOT / "docs" / "HUMMINGBIRD-TARGET.md"

KF6_WITHOUT_BINDINGS = [
    "kf6-kcoreaddons", "kf6-kguiaddons", "kf6-kjobwidgets", "kf6-knotifications",
    "kf6-kstatusnotifieritem", "kf6-kunitconversion", "kf6-kwidgetsaddons",
    "kf6-kxmlgui",
]


def tiers() -> dict[str, int]:
    order = yaml.safe_load(ORDER.read_text())
    return {
        entry["path"].rsplit("/", 1)[-1]: index
        for index, tier in enumerate(order["tiers"])
        for entry in tier["packages"]
    }


def documented_lists() -> list[list[str]]:
    section = DOC.read_text().split("#### The Qt 6.12 move", 1)[1]
    return [line.split(",") for line in re.findall(r"^packages=(\S+)$", section, re.M)[:2]]


def test_every_documented_name_is_in_the_build_order():
    built = tiers()
    x86_64, aarch64 = sorted(documented_lists(), key=len, reverse=True)
    for names in (x86_64, aarch64):
        assert "qt6-qtlanguageserver" in names
        assert [n for n in names if n not in built] == []


def test_qt_modules_build_in_dependency_order():
    at = tiers()
    base = max(at["qt6-qtshadertools"], at["qt6-qtlanguageserver"])
    assert base < at["qt6-qtdeclarative"]
    modules = (at["qt6-qt5compat"], at["qt6-qttools"])
    assert at["qt6-qtdeclarative"] < min(modules)
    aarch64 = min(documented_lists(), key=len)
    first = {"qt6-qtshadertools", "qt6-qtlanguageserver", "qt6-qtdeclarative"}
    early = [n for n in aarch64 if n not in first and at[n] <= at["qt6-qtdeclarative"]]
    assert early == []
    assert at["kf6-kguiaddons"] > max(modules)
    assert at["qt6-qtcharts"] < at["kf6-kuserfeedback"]
    assert at["kf6-kio"] < at["kf6-kcmutils"] < at["libplasma"]


def test_the_wave_does_not_need_pyside6():
    order = yaml.safe_load(ORDER.read_text())
    imported = {e.get("distgit") for t in order["tiers"] for e in t["packages"]}
    for name in KF6_WITHOUT_BINDINGS:
        assert name not in imported
        spec = (ROOT / "src" / "hummingbird" / name / f"{name}.spec").read_text()
        recipe = spec.split("%changelog")[0]
        assert not re.search(r"(?i)pyside|shiboken|python3-%\{name\}", recipe)
        assert "-DBUILD_PYTHON_BINDINGS:BOOL=OFF" in recipe
