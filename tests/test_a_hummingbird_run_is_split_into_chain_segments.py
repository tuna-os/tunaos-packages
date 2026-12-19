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


def publisher():
    spec = importlib.util.spec_from_file_location("pbcp", ROOT / "scripts" / "plan-build-chain-publish.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_publish_folds_segments_back_into_the_declared_cell():
    import re

    pub = publisher()
    cells = pub.build_chain_cells()
    for name in ("hummingbird-x86_64", "hummingbird-aarch64"):
        assert name in cells
    assert not [k for k in cells if re.search(r"-s\d+$", k)]
    folded = cells["hummingbird-x86_64"]
    assert not folded.get("tiers")
    assert "chain_id" not in folded
    selected, _ = pub.resolve(["hummingbird-x86_64"], cells)
    assert [c["id"] for c in selected] == ["hummingbird-x86_64"]


def _segments():
    ppf = planner()
    cell = {"id": "hummingbird-x86_64", "canary_tiers": "bootstrap-00"}
    return ppf, ppf.expand_chain_segments(cell, ["a,b", "c"]), cell


def _full(cells):
    return [dict(c, engine="build-chain", target="t", format="rpm", architecture="x86_64") for c in cells]


def test_bound_to_canary_tiers_keeps_only_the_first_segment():
    ppf, segs, _ = _segments()
    assert len(segs) == 2
    out = ppf.bound_to_canary_tiers(_full(segs))
    assert [c["id"] for c in out] == ["hummingbird-x86_64-canary"]


def test_canary_cells_keeps_only_the_first_segment():
    ppf, segs, _ = _segments()
    out = ppf.canary_cells(_full(segs))
    assert [c["id"] for c in out] == ["hummingbird-x86_64-canary"]


def test_cell_identity_folds_segments_and_continuations():
    ppf, segs, _ = _segments()
    assert ppf.cell_identity(segs[1]) == "hummingbird-x86_64"
    assert ppf.cell_identity({"id": "x-c1", "base_id": "x"}) == "x"
    assert ppf.cell_identity({"id": "x-canary"}) == "x"
