"""Hummingbird full runs must fit the 6-hour job limit (#821).

One full-chain cell for the whole family never finished. The declared cells now
carry `chain_segments`; the planner expands each into independent cells with
their own tiers, so every job stays bounded and a re-run only spends time on
what the published index does not yet serve.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]


def planner():
    spec = importlib.util.spec_from_file_location("ppf", ROOT / "scripts" / "plan-package-factory.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def manifest_tiers() -> list[str]:
    doc = yaml.safe_load((ROOT / "build-order-hummingbird-desktops.yml").read_text())
    return [t["name"] for t in doc["tiers"]]


@pytest.mark.parametrize("arch", ["x86_64", "aarch64"])
def test_segments_cover_every_tier_exactly_once(arch):
    cells = [c for c in planner().all_cells(ROOT) if c.get("chain_id") == f"hummingbird-{arch}"]
    assert len(cells) > 1, "the family must be split into several jobs"
    got = [t for c in cells for t in c["tiers"].split(",")]
    assert sorted(got) == sorted(manifest_tiers()), "a tier is missing or built twice"
    assert len({c["id"] for c in cells}) == len(cells)


def test_a_tier_in_two_segments_is_refused():
    with pytest.raises(ValueError):
        planner().expand_chain_segments({"id": "x"}, ["a,b", "b"])


def test_segments_and_tiers_are_exclusive():
    with pytest.raises(ValueError):
        planner().expand_chain_segments({"id": "x", "tiers": "a"}, ["a"])
