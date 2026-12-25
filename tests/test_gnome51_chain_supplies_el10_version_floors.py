"""The GNOME 51 chain builds what its modules need and EL10 is too old to give.

With the SRPM fix in (#1522), mutter reached ``meson setup`` and stopped on
``need 'wayland-server' ['>= 1.26'] found '1.25.0'``; gnome-control-center
stopped on ``accountsservice >= 26.27.3``. gnome-shell and
gnome-initial-setup failed behind them. Each floor is one a tarball's
``meson.build`` states, so the chain has to build the provider first.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]

# (provider, floor, the first consumer that fails without it)
FLOORS = [
    ("src/deps/wayland", "1.26", "src/gnome-51/mutter"),
    ("src/deps/accountsservice", "26.27.3", "src/gnome-51/gnome-control-center"),
]


def tiers() -> list[list[str]]:
    manifest = yaml.safe_load((ROOT / "build-order-gnome51.yml").read_text())
    return [[p["path"] for p in tier["packages"]] for tier in manifest["tiers"]]


def tier_of(path: str) -> int:
    found = [i for i, paths in enumerate(tiers()) if path in paths]
    assert found, f"{path} is not in build-order-gnome51.yml"
    return found[0]


def version(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split("."))


@pytest.mark.parametrize("provider,floor,consumer", FLOORS)
def test_the_provider_is_new_enough_and_built_first(provider, floor, consumer):
    assert tier_of(provider) < tier_of(consumer)
    spec = (ROOT / provider / f"{Path(provider).name}.spec").read_text()
    found = re.search(r"^Version:\s*(\S+)", spec, re.M)
    assert found and version(found.group(1)) >= version(floor)


def test_mutter_requires_the_wayland_it_was_built_against():
    """The libwayland soname does not change, so only the spec can say it."""
    spec = (ROOT / "src/gnome-51/mutter/mutter.spec").read_text()
    assert "%global wayland_server_version 1.26\n" in spec
    assert re.search(
        r"^Requires:\s*libwayland-server%\{\?_isa\} >= %\{wayland_server_version\}$",
        spec, re.M,
    )
