"""Regression checks for the Hummingbird aarch64 rebuild wave (#1252)."""
from __future__ import annotations

import json
import pathlib

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
ORDER = ROOT / "build-order-hummingbird-desktops.yml"
CATALOG = ROOT / "manifests" / "hummingbird-desktops.yaml"
GAP_REPORT = ROOT / "docs" / "hummingbird-desktop-gap.json"
BASELINE = ROOT / "docs" / "hummingbird-installability-baseline.json"


def test_malcontent_is_not_duplicated_across_bootstrap_and_layers() -> None:
    """malcontent belongs in the measured cycle tier with flatpak, not bootstrap-05."""
    catalog = yaml.safe_load(CATALOG.read_text(encoding="utf-8"))
    boot_paths = [
        p["path"]
        for t in catalog.get("bootstrap", [])
        for p in t.get("packages", [])
    ]
    assert "src/deps/malcontent" not in boot_paths, boot_paths

    order = yaml.safe_load(ORDER.read_text(encoding="utf-8"))
    mal_tiers = [
        (i, t)
        for i, t in enumerate(order["tiers"])
        if any(p.get("path") == "src/deps/malcontent" for p in t["packages"])
    ]
    assert len(mal_tiers) <= 1, [t["name"] for _, t in mal_tiers]

    gap_report = json.loads(GAP_REPORT.read_text(encoding="utf-8"))
    measured_sources = {
        s
        for layer in gap_report.get("build_order", {}).get("tiers", [])
        for s in layer.get("sources", [])
    }
    if "malcontent" in measured_sources:
        assert len(mal_tiers) == 1
        mal_idx, mal_tier = mal_tiers[0]
        flatpak_idx = next(
            i for i, t in enumerate(order["tiers"])
            if any(p.get("path") == "src/deps/flatpak" for p in t["packages"])
        )
        assert mal_idx <= flatpak_idx
        if mal_idx == flatpak_idx:
            mal_entry = next(
                p for p in mal_tier["packages"] if p.get("path") == "src/deps/malcontent"
            )
            assert mal_entry.get("bootstrap") is True


def test_aarch64_installability_baseline_excludes_x86_64_consumed_indexes() -> None:
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    aarch64 = baseline["arches"]["aarch64"]
    assert aarch64["consumed_indexes"] == []
