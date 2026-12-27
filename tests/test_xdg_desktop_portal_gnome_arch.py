"""Marlin's Arch build of xdg-desktop-portal-gnome with Tuna replies (#1548).

The patch's behaviour, including the unchanged GNOME session, is tested in
test_xdg_desktop_portal_gnome_tuna_replies.py. Arch must carry the same bytes.
"""

from __future__ import annotations

import hashlib
import importlib.util
import pathlib
import re

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
RECIPE = ROOT / "packages/xdg-desktop-portal-gnome"
PATCH = "tuna-notification-reply-with-text.patch"


def _tideforge():
    spec = importlib.util.spec_from_file_location("portal_tideforge", ROOT / "scripts/tideforge.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _recipe():
    return yaml.safe_load((RECIPE / "package.yaml").read_text(encoding="utf-8"))


def test_the_recipe_renders_the_pkgbuild_and_the_patch():
    tideforge = _tideforge()
    recipe = _recipe()
    tideforge.validate(recipe, "arch")
    assert set(tideforge.render(recipe, "arch")) == {"PKGBUILD", PATCH}


def test_arch_carries_the_same_patch_as_the_rpm():
    rpm = ROOT / "src/gnome-51/xdg-desktop-portal-gnome" / PATCH
    assert (RECIPE / "patches" / PATCH).read_bytes() == rpm.read_bytes()


def test_the_pkgbuild_applies_the_patch_to_the_pinned_release():
    recipe = _recipe()
    pkgbuild = (RECIPE / "PKGBUILD").read_text(encoding="utf-8")
    assert f'patch -Np1 < ../{PATCH}' in pkgbuild
    assert f"pkgver={recipe['version']}\n" in pkgbuild
    assert f"pkgrel={recipe['release']}\n" in pkgbuild
    patch_digest = hashlib.sha256((RECIPE / "patches" / PATCH).read_bytes()).hexdigest()
    sums = re.search(r"^sha256sums=\(([^)]*)\)", pkgbuild, re.MULTILINE).group(1)
    assert re.findall(r"[0-9a-f]{64}", sums) == [recipe["source"]["sha256"], patch_digest]


def test_the_release_outranks_the_stock_arch_package():
    # Arch ships 51.0-2; pacman must prefer the patched build of the same version.
    recipe = _recipe()
    assert (recipe["version"], recipe["release"]) == ("51.0", "2.1")
