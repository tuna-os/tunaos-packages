"""Tests for partitioning the Hummingbird build order by consumer closure."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "plan-hummingbird-desktop-fanout.py"
ORDER = ROOT / "build-order-hummingbird-desktops.yml"
CATALOG = ROOT / "manifests" / "hummingbird-desktops.yaml"
REPORT = ROOT / "docs" / "hummingbird-desktop-gap.json"
DESKTOPS = ("gnome", "kde", "cosmic", "niri", "xfce", "tuna")
OWNERS = ("shared", *DESKTOPS, "overlay")


def load_planner():
    spec = importlib.util.spec_from_file_location(
        "plan_hummingbird_desktop_fanout", SCRIPT
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def tiny_inputs():
    desktops = {
        desktop: {"required_packages": [f"{desktop}-root"]}
        for desktop in DESKTOPS
    }
    desktops["bluefin"] = {"install_packages": ["bluefin-root"]}
    catalog = {"desktops": desktops, "retained_packages": ["retained-root"]}
    order = {
        "tiers": [
            {
                "name": "bootstrap-00",
                "packages": [
                    {"path": "src/shared/bootstrap-lib", "distgit": "bootstrap-lib"}
                ],
            },
            {
                "name": "layer-00",
                "packages": [
                    {"path": "src/shared/bootstrap-lib", "distgit": "bootstrap-lib"},
                    {"path": "src/shared/shared-lib", "distgit": "shared-lib"},
                    {"path": "src/gnome/gnome-only", "distgit": "gnome-only"},
                    {"path": "src/kde/kde-only", "distgit": "kde-only"},
                    {"path": "src/overlay/bluefin-only", "distgit": "bluefin-only"},
                    {"path": "src/overlay/retained-only", "distgit": "retained-only"},
                ],
            },
        ]
    }
    consumers = {
        desktop: [f"{desktop}-root"] for desktop in DESKTOPS
    }
    consumers["bluefin"] = ["bluefin-root"]
    source_sets = {
        desktop: ["bootstrap-lib", "shared-lib"] for desktop in DESKTOPS
    }
    source_sets["gnome"].append("gnome-only")
    source_sets["kde"].append("kde-only")
    source_sets["bluefin"] = ["bootstrap-lib", "shared-lib", "bluefin-only"]
    source_sets["retained_packages"] = ["shared-lib", "retained-only"]
    report = {
        "desktops": {
            desktop: {
                "roots": consumers[desktop],
                "source_packages_to_build": source_sets[desktop],
            }
            for desktop in (*DESKTOPS, "bluefin")
        },
        "retained_packages": {
            "roots": ["retained-root"],
            "source_packages_to_build": source_sets["retained_packages"],
        },
    }
    return order, catalog, report


def test_every_occurrence_is_assigned_once_including_bootstrap_repeats():
    planner = load_planner()
    plan = planner.build_plan(*tiny_inputs())
    occurrences = [
        (owner, entry["tier_index"], entry["package_index"], entry["package"])
        for owner in OWNERS
        for entry in plan["owners"][owner]["entries"]
    ]
    expected_count = sum(
        len(tier["packages"]) for tier in tiny_inputs()[0]["tiers"]
    )
    assert len(occurrences) == expected_count
    expected_occurrences = {
        (tier_index, package_index)
        for tier_index, tier in enumerate(tiny_inputs()[0]["tiers"])
        for package_index, _ in enumerate(tier["packages"])
    }
    assert {
        (tier_index, package_index)
        for _, tier_index, package_index, _ in occurrences
    } == expected_occurrences
    repeated = [
        (owner, tier, package_index)
        for owner, tier, package_index, package in occurrences
        if package["distgit"] == "bootstrap-lib"
    ]
    assert repeated == [("shared", 0, 0), ("shared", 1, 0)]


def test_desktop_closures_never_depend_on_another_desktops_job():
    planner = load_planner()
    order, catalog, report = tiny_inputs()
    plan = planner.build_plan(order, catalog, report)
    owners_by_package = {}
    for owner in OWNERS:
        for entry in plan["owners"][owner]["entries"]:
            name = entry["package"].get("distgit") or entry["package"]["path"].rsplit("/", 1)[-1]
            owners_by_package.setdefault(name, set()).add(owner)
    closures = {
        desktop: set(report["desktops"][desktop]["source_packages_to_build"])
        for desktop in DESKTOPS
    }
    closures["overlay"] = (
        set(report["desktops"]["bluefin"]["source_packages_to_build"])
        | set(report["retained_packages"]["source_packages_to_build"])
    )
    for consumer, packages in closures.items():
        for package in packages:
            assert owners_by_package[package] <= {"shared", consumer}
    assert owners_by_package["gnome-only"] == {"gnome"}
    assert owners_by_package["kde-only"] == {"kde"}
    assert owners_by_package["bluefin-only"] == {"overlay"}
    assert owners_by_package["retained-only"] == {"overlay"}


def test_roots_must_match_the_measured_closure_input():
    planner = load_planner()
    order, catalog, report = tiny_inputs()
    report["desktops"]["gnome"]["roots"] = ["stale-root"]
    with pytest.raises(ValueError, match="gnome.*roots"):
        planner.build_plan(order, catalog, report)


def test_real_manifest_has_complete_owner_partition_and_stable_digests():
    planner = load_planner()
    order = yaml.safe_load(ORDER.read_text(encoding="utf-8"))
    catalog = yaml.safe_load(CATALOG.read_text(encoding="utf-8"))
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    first = planner.build_plan(order, catalog, report)
    second = planner.build_plan(order, catalog, report)

    assert first == second
    assert set(first["owners"]) == set(OWNERS)
    assigned = [
        entry
        for owner in OWNERS
        for entry in first["owners"][owner]["entries"]
    ]
    assert len(assigned) == sum(
        len(tier["packages"]) for tier in order["tiers"]
    )
    for owner in OWNERS:
        assert first["owners"][owner]["digest"] == second["owners"][owner]["digest"]
        assert first["owners"][owner]["entries"] == sorted(
            first["owners"][owner]["entries"],
            key=lambda entry: (entry["tier_index"], entry["package_index"]),
        )
        canonical = json.dumps(
            first["owners"][owner]["entries"],
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")
        expected_digest = "sha256:" + hashlib.sha256(canonical).hexdigest()
        assert first["owners"][owner]["digest"] == expected_digest

    source_owners = {}
    for owner in (*DESKTOPS, "overlay"):
        consumer = "bluefin" if owner == "overlay" else owner
        source_owners[owner] = set(
            report["desktops"][consumer]["source_packages_to_build"]
        )
    source_owners["overlay"].update(
        report["retained_packages"]["source_packages_to_build"]
    )
    owners_by_name = {}
    for owner in OWNERS:
        for entry in first["owners"][owner]["entries"]:
            name = entry["package"].get("distgit") or entry["package"]["path"].rsplit("/", 1)[-1]
            owners_by_name.setdefault(name, set()).add(owner)
    for consumer, packages in source_owners.items():
        assert all(
            owners_by_name[name] <= {"shared", consumer} for name in packages
        )


def test_cli_emits_deterministic_json():
    command = [
        sys.executable,
        str(SCRIPT),
        "--order",
        str(ORDER),
        "--catalog",
        str(CATALOG),
        "--gap-report",
        str(REPORT),
    ]
    first = subprocess.run(
        command, cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout
    second = subprocess.run(
        command, cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout
    assert first == second
    assert json.loads(first)["owners"]["shared"]["digest"].startswith("sha256:")


def test_shared_build_dependencies_and_build_edges_promote_to_shared():
    planner = load_planner()
    order, catalog, report = tiny_inputs()
    order["tiers"][1]["packages"].extend([
        {"path": "src/overlay/overlay-build-dep", "distgit": "overlay-build-dep"},
        {"path": "src/kde/kde-transitive-dep", "distgit": "kde-transitive-dep"},
        {"path": "src/kde/kde-edge-dep", "distgit": "kde-edge-dep"},
    ])
    report["desktops"]["bluefin"]["source_packages_to_build"].extend(
        ["overlay-build-dep"]
    )
    report["desktops"]["kde"]["source_packages_to_build"].extend(
        ["kde-transitive-dep", "kde-edge-dep"]
    )
    catalog["shared_build_dependencies"] = ["overlay-build-dep", "absent-pkg"]
    catalog["build_with"] = {"shared-lib": ["kde-edge-dep"]}
    report["build_order"] = {
        "edges": {"overlay-build-dep": ["kde-transitive-dep"]}
    }

    plan = planner.build_plan(order, catalog, report)
    owners_by_name = {}
    for owner in OWNERS:
        for entry in plan["owners"][owner]["entries"]:
            name = entry["package"].get("distgit") or entry["package"]["path"].rsplit("/", 1)[-1]
            owners_by_name.setdefault(name, set()).add(owner)

    assert owners_by_name["overlay-build-dep"] == {"shared"}
    assert owners_by_name["kde-transitive-dep"] == {"shared"}
    assert owners_by_name["kde-edge-dep"] == {"shared"}


def test_real_manifest_promotes_shared_and_cross_owner_build_deps():
    planner = load_planner()
    order = yaml.safe_load(ORDER.read_text(encoding="utf-8"))
    catalog = yaml.safe_load(CATALOG.read_text(encoding="utf-8"))
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    plan = planner.build_plan(order, catalog, report)

    owners_by_name = {}
    for owner in OWNERS:
        for entry in plan["owners"][owner]["entries"]:
            name = entry["package"].get("distgit") or entry["package"]["path"].rsplit("/", 1)[-1]
            owners_by_name.setdefault(name, set()).add(owner)

    for required_shared in (
        "ghc-pandoc",
        "pandoc-cli",
        "qt6-qttools",
        "qt6-qtdeclarative",
        "qt6-qtshadertools",
        "qt6-qtlanguageserver",
        "docbook-dtds",
        "docbook-style-xsl",
        "python-lxml",
        "rust-just",
        "xmlrpc-c",
    ):
        assert owners_by_name.get(required_shared) == {"shared"}, (
            f"{required_shared} must be owned by shared, got {owners_by_name.get(required_shared)}"
        )

    declared_shared = catalog.get("shared_build_dependencies") or []
    assert declared_shared
    missing = sorted(set(declared_shared) - set(owners_by_name))
    assert not missing, f"shared_build_dependencies entries absent from build order: {missing}"
