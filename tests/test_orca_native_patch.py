"""Regression checks for the native Orca patch's 50.3 source layout."""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / "packages/orca/patches/0001-tuna-native-password-deltas.patch"


@pytest.mark.parametrize("ubuntu_unity_patch", [False, True])
def test_native_patch_registers_application_in_both_source_states(
    tmp_path, ubuntu_unity_patch
):
    """The downstream patch applies before or after Ubuntu's Unity patch."""
    app_registry = tmp_path / "src/orca/scripts/apps/__init__.py"
    meson_build = tmp_path / "src/orca/scripts/apps/meson.build"
    app_registry.parent.mkdir(parents=True)
    registry = (
        '"""Orca"s application scripts."""\n'
        "\n"
        "__all__ = [\n"
        '    "Thunderbird",\n'
        '    "evolution",\n'
        '    "gajim",\n'
        '    "gnome-shell",\n'
        '    "kwin",\n'
        '    "notification-daemon",\n'
        '    "pidgin",\n'
        '    "smuxi-frontend-gnome",\n'
        '    "soffice",\n'
        '    "xfwm4",\n'
        "]\n"
    )
    meson = (
        "subdir('evolution')\n"
        "subdir('gajim')\n"
        "subdir('gnome-shell')\n"
        "subdir('kwin')\n"
        "subdir('notification-daemon')\n"
        "subdir('pidgin')\n"
        "subdir('soffice')\n"
        "subdir('smuxi-frontend-gnome')\n"
        "subdir('Thunderbird')\n"
        "subdir('xfwm4')\n"
        "\n"
        "lib_sources = [\n"
        "  '__init__.py',\n"
        "]\n"
        "\n"
        "python3.install_sources(\n"
        "  lib_sources,\n"
        "  subdir: meson.project_name() / 'scripts' / 'apps'\n"
        ")\n"
    )
    if ubuntu_unity_patch:
        registry = registry.replace(
            '    "soffice",\n',
            '    "soffice",\n    "unity",\n',
        )
        meson = meson.replace(
            "subdir('Thunderbird')\n",
            "subdir('Thunderbird')\nsubdir('unity')\n",
        )
    app_registry.write_text(registry)
    meson_build.write_text(meson)

    sections = PATCH.read_text().split("diff --git ")
    relevant = [
        "diff --git " + section
        for section in sections
        if section.startswith(
            "a/src/orca/scripts/apps/__init__.py "
        ) or section.startswith(
            "a/src/orca/scripts/apps/meson.build "
        )
    ]
    assert len(relevant) == 2
    patch_file = tmp_path / "orca-app-registration.patch"
    patch_file.write_text("".join(relevant))

    result = subprocess.run(
        [
            "patch",
            "--fuzz=0",
            "-p1",
            "--forward",
            "--batch",
            "-i",
            str(patch_file),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    registry = app_registry.read_text()
    assert '"tuna-shell-gtk"' in registry
    if ubuntu_unity_patch:
        assert registry.index('"unity"') < registry.index('"tuna-shell-gtk"'), registry
    meson = meson_build.read_text()
    assert "subdir('tuna-shell-gtk')" in meson
    if ubuntu_unity_patch:
        assert meson.index("subdir('unity')") < meson.index(
            "subdir('tuna-shell-gtk')"
        ), meson
