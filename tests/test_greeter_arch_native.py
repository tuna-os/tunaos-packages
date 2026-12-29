"""Arch's lightdm-pantheon-greeter carries the user-card guard (tunaos-packages#1611).

marlin:pantheon installed Arch extra's unpatched greeter, which shows one card
per user_added signal (tuna-os/tunaos#5977). The recipe keeps Arch's native
PKGBUILD and applies the guard of packages/io.elementary.greeter in prepare().
The package-factory cell builds it; this test does not compile Vala.
"""

import importlib.util
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "packages" / "lightdm-pantheon-greeter"
PATCH = "0001-skip-users-that-already-have-a-card.patch"
COMMIT = "22e1b9a55af314d75bad54154c1a7a66763e2f2f"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tideforge = _load("greeter_arch_tideforge", ROOT / "scripts/tideforge.py")
guard = _load("greeter_card_guard", ROOT / "tests/test_greeter_user_card_guard.py")


def _recipe():
    return yaml.safe_load((PACKAGE / "package.yaml").read_text(encoding="utf-8"))


def test_the_recipe_renders_the_same_guard_as_the_elementary_greeter():
    recipe = _recipe()
    tideforge.validate(recipe, "arch")
    rendered = tideforge.render(recipe, "arch")
    assert set(rendered) == {"PKGBUILD", PATCH}
    assert rendered[PATCH] == guard.SOURCE_PATCH.read_text(encoding="utf-8")


@pytest.mark.skipif(shutil.which("patch") is None, reason="patch is not installed")
def test_prepare_applies_the_guard(tmp_path):
    rendered = tideforge.render(_recipe(), "arch")
    source = tmp_path / f"greeter-{COMMIT}" / "src"
    source.mkdir(parents=True)
    (source / "MainWindow.vala").write_text(guard.MAIN_WINDOW_VALA, encoding="utf-8")
    (tmp_path / PATCH).write_text(rendered[PATCH], encoding="utf-8")
    (tmp_path / "PKGBUILD").write_text(rendered["PKGBUILD"], encoding="utf-8")

    ran = subprocess.run(
        ["bash", "-ec", 'source ./PKGBUILD; srcdir="$PWD"; cd "$srcdir"; prepare'],
        cwd=tmp_path, capture_output=True, text=True, check=False,
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr
    patched = (source / "MainWindow.vala").read_text(encoding="utf-8")
    assert "if (has_card (user)) {" in patched


def test_the_release_outranks_arch_extra_and_matches_the_pkgbuild():
    recipe = _recipe()
    pkgbuild = tideforge.render(recipe, "arch")["PKGBUILD"]
    # Arch extra ships 8.1.2-3.
    assert (recipe["version"], str(recipe["release"])) == ("8.1.2", "3.1")
    assert "\npkgver=8.1.2\npkgrel=3.1\n" in pkgbuild
    assert recipe["source"]["url"].endswith(f"/{COMMIT}.tar.gz")
    assert recipe["source"]["sha256"] in pkgbuild
