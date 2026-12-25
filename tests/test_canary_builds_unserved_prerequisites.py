"""A build-order entry can name packages its pull-request canary must also build.

ffmpeg BuildRequires pkgconfig(smbclient) and pkgconfig(libcdio_paranoia). The
buildroot cannot install either from a served repository, and the canary builds
only the changed packages, so it has to build samba and libcdio-paranoia first
(#1541).
"""
import importlib.util
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ORDER = ROOT / "build-order-hummingbird-desktops.yml"
NEEDED = ["libcdio-paranoia", "samba"]


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


planner = load("prereq_planner", "plan-package-factory.py")


def entry(name, **extra):
    return {"path": f"src/hummingbird/{name}", "distgit": name, **extra}


def canary(tmp_path, changed, build_with):
    (tmp_path / "order.yml").write_text(yaml.safe_dump({"target": "t", "tiers": [
        {"name": "base", "packages": [entry("tool")]},
        {"name": "libs", "packages": [entry("samba"), entry("other")]},
        {"name": "top", "packages": [entry("ffmpeg", build_with=build_with)]},
    ]}))
    cell = {"id": "c", "family": "hummingbird-desktops", "canary_tiers": "base",
            "manifest": "order.yml", "target": "t", "source_paths": []}
    cells = planner.package_bounded_cells(
        tmp_path, None, [cell], {f"src/hummingbird/{changed}/x.spec"}, {})
    return cells["c"]["packages"].split(",")


def test_the_canary_builds_the_prerequisites_first(tmp_path):
    assert canary(tmp_path, "ffmpeg", ["samba"]) == ["tool", "samba", "ffmpeg"]


def test_prerequisites_are_only_built_for_the_package_that_names_them(tmp_path):
    assert canary(tmp_path, "other", ["samba"]) == ["tool", "other"]


def test_an_unknown_prerequisite_is_refused(tmp_path):
    with pytest.raises(ValueError, match="nosuch"):
        canary(tmp_path, "ffmpeg", ["nosuch"])


def test_ffmpeg_names_prerequisites_that_an_earlier_tier_builds():
    tiers = yaml.safe_load(ORDER.read_text())["tiers"]
    where = {p["distgit"]: (index, p) for index, tier in enumerate(tiers)
             for p in tier["packages"] if "distgit" in p}
    index, ffmpeg = where["ffmpeg"]
    assert ffmpeg["build_with"] == NEEDED
    assert all(where[name][0] < index for name in NEEDED)


def test_a_regenerated_order_keeps_the_prerequisites(tmp_path):
    gap = load("prereq_gap", "gap_engine.py")
    catalog = yaml.safe_load((ROOT / "manifests" / "hummingbird-desktops.yaml").read_text())
    report = {"measured_at": "x", "target_index": {"primary_sha256": "a" * 64},
              "reference_index": {"primary_sha256": "b" * 64}, "desktops": {}}
    out = tmp_path / "order.yml"
    gap.emit_build_order(out, catalog, [NEEDED, ["ffmpeg"]], [], report, ROOT)
    entries = {p["distgit"]: p for t in yaml.safe_load(out.read_text())["tiers"]
               for p in t["packages"] if "distgit" in p}
    assert entries["ffmpeg"]["build_with"] == NEEDED
    assert "build_with" not in entries["samba"]


def test_the_order_still_matches_its_schema():
    load("prereq_parser", "parse-build-order.py").validate_manifest(ORDER)
