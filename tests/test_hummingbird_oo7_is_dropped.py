"""oo7 is not built for Hummingbird (#1688).

It needs newer Rust crates than Fedora 44 has (`formatx`, `gettext-rs`), and
GNOME no longer lists it as missing (docs/HUMMINGBIRD-TARGET.md). A leg that
names it, or a build order that keeps it, fails the `shared` job on aarch64.
"""
from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_the_hummingbird_build_order_does_not_build_oo7():
    order = yaml.safe_load((ROOT / "build-order-hummingbird-desktops.yml").read_text())
    text = yaml.safe_dump(order)
    assert "hummingbird/oo7" not in text
    assert "distgit: oo7\n" not in text


def test_the_catalog_has_no_oo7_entry():
    catalog = yaml.safe_load((ROOT / "manifests" / "catalog.yaml").read_text())
    assert "oo7" not in {p["name"] for p in catalog["packages"]}


def test_the_documented_gnome_slice_does_not_name_oo7():
    text = (ROOT / "docs" / "HUMMINGBIRD-TARGET.md").read_text()
    lines = [line for line in text.splitlines() if line.startswith("packages=")]
    assert lines, "no documented packages= dispatch line"
    for line in lines:
        assert "oo7" not in line.removeprefix("packages=").split(",")
