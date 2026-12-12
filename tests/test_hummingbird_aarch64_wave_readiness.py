"""Regression checks for the Hummingbird aarch64 rebuild wave (#1252)."""
from __future__ import annotations

import json
import pathlib

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
ORDER = ROOT / "build-order-hummingbird-desktops.yml"
CATALOG = ROOT / "manifests" / "hummingbird-desktops.yaml"
BASELINE = ROOT / "docs" / "hummingbird-installability-baseline.json"


def test_malcontent_is_bootstrapped_before_flatpak() -> None:
    """flatpak in layer-05 links libmalcontent-0.so.0; utah hides it on x86_64."""
    catalog = yaml.safe_load(CATALOG.read_text(encoding="utf-8"))
    boot_tiers = {
        t["name"]: [p["path"] for p in t["packages"]]
        for t in catalog["bootstrap"]
    }
    assert "src/deps/malcontent" in boot_tiers.get("bootstrap-05", []), boot_tiers

    order = yaml.safe_load(ORDER.read_text(encoding="utf-8"))
    tier_names = [t["name"] for t in order["tiers"]]
    mal_idx = next(
        i for i, t in enumerate(order["tiers"])
        if any(p["path"] == "src/deps/malcontent" for p in t["packages"])
    )
    flatpak_idx = next(
        i for i, t in enumerate(order["tiers"])
        if any(p["path"] == "src/deps/flatpak" for p in t["packages"])
    )
    assert tier_names[mal_idx] == "bootstrap-05"
    assert mal_idx < flatpak_idx


def test_aarch64_installability_baseline_excludes_x86_64_consumed_indexes() -> None:
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    aarch64 = baseline["arches"]["aarch64"]
    assert aarch64["consumed_indexes"] == []
