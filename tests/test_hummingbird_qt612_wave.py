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


KDE_DEPENDENCIES = {
    # dependency: a wave consumer whose CMake needs it at the new version
    "kf6-kconfig": "kf6-knotifications",
    "kf6-ki18n": "kf6-kunitconversion",
    "kf6-kcodecs": "kf6-kcompletion",
    "kf6-kservice": "kf6-kio",
    "kdecoration": "kwin",
    "plasma-activities": "libplasma",
}


def test_the_wave_carries_its_kf6_and_plasma_dependencies():
    at = tiers()
    for names in documented_lists():
        for dependency, consumer in KDE_DEPENDENCIES.items():
            assert dependency in names
            assert at[dependency] < at[consumer], (dependency, consumer)


def test_x86_64_rebuilds_the_kde_build_tools_it_serves_too_old():
    at = tiers()
    x86_64 = max(documented_lists(), key=len)
    for tool in ("extra-cmake-modules", "plasma-wayland-protocols"):
        assert tool in x86_64
        assert at[tool] < at["kf6-kwindowsystem"]


def test_x86_64_rebuilds_scons_before_gpsd():
    """The served SCons 4.11.0 hides Fedora 44's 4.11.1 and fails gpsd's %install."""
    at = tiers()
    names = max(documented_lists(), key=len)
    assert "scons" in names
    assert at["scons"] < at["gpsd"]


def test_x86_64_rebuilds_openxr_before_its_consumers():
    """The served x86_64 openxr-libs needs libjsoncpp.so.26; the base has .so.27."""
    at = tiers()
    names = max(documented_lists(), key=len)
    assert "openxr" in names
    for consumer in ("qt6-qtquick3d",):
        assert at["openxr"] < at[consumer]


def test_no_wave_spec_enables_the_qt5_kde_build():
    order = yaml.safe_load(ORDER.read_text())
    entries = {e["path"].rsplit("/", 1)[-1]: e for t in order["tiers"] for e in t["packages"]}
    for name in ("plasma-breeze", "plasma-integration"):
        assert "distgit" not in entries[name]
        spec = (ROOT / "src" / "hummingbird" / name / f"{name}.spec").read_text()
        recipe = spec.split("%changelog")[0]
        assert re.findall(r"(?m)^%bcond\S*\s+kf5\b.*$", recipe) == ["%bcond_with kf5"]
        assert "Obsoletes:      %{name}-qt5 <" in recipe


def test_no_local_plasma_copy_is_behind_the_wave():
    """A local 6.7 spec builds 6.7, which the wave's 6.8 consumers cannot use."""
    order = yaml.safe_load(ORDER.read_text())
    wave = set(max(documented_lists(), key=len))
    stale = []
    for entry in (e for t in order["tiers"] for e in t["packages"]):
        name = entry["path"].rsplit("/", 1)[-1]
        spec = ROOT / entry["path"] / f"{name}.spec"
        if name in wave and "distgit" not in entry and spec.exists():
            if re.search(r"(?m)^Version:\s*6\.7\.", spec.read_text()):
                stale.append(name)
    assert stale == []


# wave consumer: the prerequisites whose served x86_64 builds are too old for it
TOO_OLD_ON_X86_64 = {
    "samba": ["libtevent"],
    "gstreamer1-plugins-good": ["gstreamer1", "gstreamer1-plugins-base"],
}


def test_x86_64_rebuilds_what_it_serves_too_old_for_samba_and_gstreamer():
    """Their minimums exceed the served builds, and the image has no Fedora."""
    at = tiers()
    names = max(documented_lists(), key=len)
    for consumer, prerequisites in TOO_OLD_ON_X86_64.items():
        for prerequisite in prerequisites:
            assert prerequisite in names
            assert at[prerequisite] < at[consumer], (prerequisite, consumer)


def test_x86_64_holds_gstreamer_bad_free_back():
    """It builds only against Fedora 44's OpenCV and FFmpeg, which no image has."""
    assert "gstreamer1-plugins-bad-free" not in max(documented_lists(), key=len)


def test_local_kf6_specs_with_qml_files_build_require_qt_declarative():
    """PySide6 used to pull qtdeclarative in; without it CMake skips the QML module."""
    checked = []
    for spec in sorted((ROOT / "src" / "hummingbird").glob("kf6-*/*.spec")):
        recipe = spec.read_text().split("\n%changelog")[0]
        files = recipe[recipe.index("\n%files"):]
        if not re.search(r"_qmldir\}|/qt6/qml/", files):
            continue
        checked.append(spec.stem)
        assert re.search(r"(?m)^BuildRequires:\s+cmake\(Qt6(Qml|Quick)\)", recipe), spec.stem
    assert "kf6-kguiaddons" in checked


def test_no_wave_package_build_requires_qt_webengine():
    """Qt WebEngine is held back, and the only one in the buildroot is Qt 6.11 (run 53174861567)."""
    order = yaml.safe_load(ORDER.read_text())
    entries = {e["path"].rsplit("/", 1)[-1]: e for t in order["tiers"] for e in t["packages"]}
    libksysguard = entries["libksysguard"]
    assert "distgit" not in libksysguard
    spec = (ROOT / libksysguard["path"] / "libksysguard.spec").read_text()
    recipe = spec.split("\n%changelog")[0]
    assert not re.search(r"(?m)^BuildRequires:.*Qt6WebEngineWidgets", recipe)
    assert "-DCMAKE_DISABLE_FIND_PACKAGE_Qt6WebEngineWidgets=ON" in recipe
    for name in min(documented_lists(), key=len):
        local = ROOT / "src" / "hummingbird" / name / f"{name}.spec"
        if local.exists():
            text = local.read_text().split("\n%changelog")[0]
            assert not re.search(r"(?m)^BuildRequires:.*Qt6WebEngineWidgets", text), name
