#!/usr/bin/env python3
"""Partition Hummingbird build-order occurrences by their consumer closures.

The measured gap report carries each catalog root group's transitive source
closure. It is checked against the roots manifest before those closures are
used to assign build-order entries. Bootstrap passes not represented in a
measured closure are kept in the shared owner.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import sys
from collections import defaultdict
from urllib.parse import urlparse

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
DESKTOPS = ("gnome", "kde", "cosmic", "niri", "xfce", "tuna")
OWNERS = ("shared", *DESKTOPS, "overlay")


def roots_of(definition: dict) -> list[str]:
    return list(
        dict.fromkeys(
            (definition.get("required_packages") or [])
            + (definition.get("install_packages") or [])
        )
    )


def package_name(package: dict) -> str:
    return package.get("distgit") or pathlib.PurePosixPath(package["path"]).name


def source_names(definition: dict) -> set[str]:
    names = set()
    for source in definition.get("sources") or []:
        if "fedora_distgit" in source:
            names.add(source["fedora_distgit"])
        elif "local" in source:
            names.add(pathlib.PurePosixPath(source["local"]).name)
        elif "upstream_rpm" in source:
            names.add(pathlib.PurePosixPath(urlparse(source["upstream_rpm"]).path).name)
    return names


def _validate_roots(
    catalog: dict, report: dict
) -> dict[str, set[str]]:
    definitions = catalog.get("desktops")
    measured_desktops = report.get("desktops")
    if not isinstance(definitions, dict) or not isinstance(measured_desktops, dict):
        raise ValueError("catalog and gap report must declare desktops")

    expected_desktops = {*DESKTOPS, "bluefin"}
    if set(definitions) != expected_desktops:
        raise ValueError(
            f"catalog desktops must be {sorted(expected_desktops)}, "
            f"got {sorted(definitions)}"
        )
    missing = expected_desktops - set(measured_desktops)
    if missing:
        raise ValueError(f"gap report is missing desktop closures: {sorted(missing)}")

    closures = {}
    for desktop in sorted(expected_desktops):
        roots = roots_of(definitions[desktop])
        measured = measured_desktops[desktop]
        if measured.get("roots") != roots:
            raise ValueError(f"{desktop} roots do not match the measured closure")
        closures[desktop] = set(measured.get("source_packages_to_build") or [])

    retained = catalog.get("retained_packages") or []
    measured_retained = report.get("retained_packages")
    if not isinstance(measured_retained, dict) or measured_retained.get("roots") != retained:
        raise ValueError("retained roots do not match the measured closure")
    closures["retained"] = set(
        measured_retained.get("source_packages_to_build") or []
    )
    return closures


def _digest(entries: list[dict]) -> str:
    encoded = json.dumps(
        entries, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def build_plan(build_order: dict, catalog: dict, report: dict) -> dict:
    """Return one deterministic owner and digest for every build-order occurrence."""
    tiers = build_order.get("tiers")
    if not isinstance(tiers, list):
        raise ValueError("build order must contain a tiers list")

    closures = _validate_roots(catalog, report)
    consumers: dict[str, set[str]] = defaultdict(set)
    for group, packages in closures.items():
        owner = "overlay" if group in ("bluefin", "retained") else group
        for name in packages:
            consumers[name].add(owner)

    order_names = {
        package_name(package)
        for tier in tiers
        for package in tier.get("packages", [])
    }
    for desktop, definition in catalog["desktops"].items():
        owner = "overlay" if desktop == "bluefin" else desktop
        for name in source_names(definition) & order_names:
            consumers[name].add(owner)

    # `after_layers:` entries are in no measured closure. The desktops that
    # name one as a root own it.
    for directory in catalog.get("after_layers") or []:
        name = pathlib.PurePosixPath(directory).name
        for desktop, definition in catalog["desktops"].items():
            if name in order_names and name in roots_of(definition):
                consumers[name].add("overlay" if desktop == "bluefin" else desktop)

    missing_entries = sorted(set(consumers) - order_names)
    if missing_entries:
        raise ValueError(
            "measured source closures contain entries absent from the build order: "
            + ", ".join(missing_entries[:20])
        )

    # Propagate consumer ownership across declared build-dependency edges
    # (`build_with`, optional `build_order.edges`) and promote build-only shared
    # dependencies declared in the catalog into `shared`.
    edges: dict[str, set[str]] = defaultdict(set)
    for source_map in (
        catalog.get("build_with") or {},
        (report.get("build_order") or {}).get("edges") or {},
    ):
        for needer, deps in source_map.items():
            if needer not in order_names:
                continue
            for dep in deps or ():
                if dep in order_names and dep != needer:
                    edges[needer].add(dep)

    queue = [name for name, owners in consumers.items() if owners]
    while queue:
        needer = queue.pop()
        for dep in edges.get(needer, ()):
            if not (consumers[needer] <= consumers[dep]):
                consumers[dep] |= consumers[needer]
                queue.append(dep)

    shared_build_deps = set(catalog.get("shared_build_dependencies") or []) & order_names
    shared_queue = list(shared_build_deps)
    while shared_queue:
        needer = shared_queue.pop()
        for dep in edges.get(needer, ()):
            if dep not in shared_build_deps:
                shared_build_deps.add(dep)
                shared_queue.append(dep)

    owner_entries = {owner: [] for owner in OWNERS}
    name_owners: dict[str, set[str]] = defaultdict(set)
    for tier_index, tier in enumerate(tiers):
        tier_name = tier.get("name")
        for package_index, package in enumerate(tier.get("packages", [])):
            name = package_name(package)
            memberships = consumers.get(name, set())
            if (
                str(tier_name).startswith("bootstrap-")
                or name in shared_build_deps
                or len(memberships) > 1
            ):
                owner = "shared"
            elif len(memberships) == 1:
                owner = next(iter(memberships))
            else:
                raise ValueError(
                    f"{tier_name}: no consumer closure owns build entry {name}"
                )

            entry = {
                "tier": tier_name,
                "tier_index": tier_index,
                "package_index": package_index,
                "package": package,
            }
            owner_entries[owner].append(entry)
            name_owners[name].add(owner)

    for group, packages in closures.items():
        consumer = "overlay" if group in ("bluefin", "retained") else group
        for name in packages:
            actual = name_owners.get(name, set())
            if not actual or not actual <= {"shared", consumer}:
                raise ValueError(
                    f"{group} closure depends on another owner's entry {name}: "
                    f"{sorted(actual)}"
                )

    owners = {
        owner: {
            "digest": _digest(owner_entries[owner]),
            "entries": owner_entries[owner],
        }
        for owner in OWNERS
    }
    return {"schema": 1, "owners": owners}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--order",
        type=pathlib.Path,
        default=ROOT / "build-order-hummingbird-desktops.yml",
    )
    parser.add_argument(
        "--catalog",
        type=pathlib.Path,
        default=ROOT / "manifests" / "hummingbird-desktops.yaml",
    )
    parser.add_argument(
        "--gap-report",
        type=pathlib.Path,
        default=ROOT / "docs" / "hummingbird-desktop-gap.json",
    )
    args = parser.parse_args(argv)

    try:
        order = yaml.safe_load(args.order.read_text(encoding="utf-8"))
        catalog = yaml.safe_load(args.catalog.read_text(encoding="utf-8"))
        report = json.loads(args.gap_report.read_text(encoding="utf-8"))
        plan = build_plan(order, catalog, report)
    except (OSError, ValueError, yaml.YAMLError, json.JSONDecodeError) as error:
        print(f"cannot plan Hummingbird desktop fan-out: {error}", file=sys.stderr)
        return 2

    print(json.dumps(plan, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
