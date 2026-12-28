#!/usr/bin/env python3
"""Stage and collect the Hummingbird per-desktop fan-out (#1409).

Three subcommands over plan-hummingbird-desktop-fanout.py:

  owner-packages    one owner's ordered package paths (for CHAIN_PACKAGES_FILE)
                    and its owner digest
  stage-intermediate record an owner's output: parent action key, owner, owner
                    digest, deferred flag and the SHA-256 of every RPM; RPMs
                    named by --exclude-intermediate (seeded, not built) are left out
  collect           the single collector: verify all owners are present and
                    agree, merge their RPMs, write the cell's action key

An intermediate is partial progress only. The collector fails closed: a
parent action key or owner digest that differs, a missing owner, a corrupt RPM
or an RPM filename shared by two owners stops it before anything is merged.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import pathlib
import shutil
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
MANIFEST = "intermediate.json"
FANOUT_OWNERS_FILE = "fanout-owners.json"
SCHEMA = 1


class CollectError(Exception):
    pass


def load_planner():
    path = ROOT / "scripts" / "plan-hummingbird-desktop-fanout.py"
    spec = importlib.util.spec_from_file_location("plan_hummingbird_desktop_fanout", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sha256_file(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_plan(args: argparse.Namespace) -> dict:
    planner = load_planner()
    order = yaml.safe_load(args.order.read_text(encoding="utf-8"))
    catalog = yaml.safe_load(args.catalog.read_text(encoding="utf-8"))
    report = json.loads(args.gap_report.read_text(encoding="utf-8"))
    return planner.build_plan(order, catalog, report)


def owner_paths(plan: dict, owner: str) -> list[str]:
    """Ordered package paths of one owner; a repeated build entry lists once."""
    if owner not in plan["owners"]:
        raise CollectError(f"unknown owner {owner!r}; expected one of {sorted(plan['owners'])}")
    paths = (entry["package"]["path"] for entry in plan["owners"][owner]["entries"])
    return list(dict.fromkeys(paths))


def seeded_rpms(intermediates: list[pathlib.Path]) -> dict[str, str]:
    """RPM name -> SHA-256 recorded by other owners' intermediate.json files.

    An owner job copies the shared RPMs into its local repo so the build can
    resolve them; those are not its output, and staging them would collide
    with the shared owner's copy in collect. A same-name RPM with a different
    digest is not excluded, so collect still rejects it.
    """
    seeded: dict[str, str] = {}
    for path in intermediates:
        record = read_intermediate(path.parent if path.name == MANIFEST else path)
        for rpm in record["rpms"]:
            seeded[rpm["name"]] = rpm["sha256"]
    return seeded


def stage_intermediate(
    plan: dict,
    owner: str,
    parent_action_key: str,
    artifacts: pathlib.Path,
    out_dir: pathlib.Path,
    deferred: bool,
    cell_id: str = "",
    architecture: str = "",
    exclude_intermediates: list[pathlib.Path] | None = None,
) -> dict:
    if not parent_action_key:
        raise CollectError("parent action key is empty")
    owner_digest = plan["owners"][owner]["digest"] if owner in plan["owners"] else None
    if owner_digest is None:
        raise CollectError(f"unknown owner {owner!r}")
    seeded = seeded_rpms(exclude_intermediates or [])
    rpms = sorted(artifacts.glob("*.rpm")) if artifacts.is_dir() else []
    target = out_dir / "artifacts"
    target.mkdir(parents=True, exist_ok=True)
    entries = []
    for rpm in rpms:
        digest = sha256_file(rpm)
        if seeded.get(rpm.name) == digest:
            continue
        shutil.copy2(rpm, target / rpm.name)
        entries.append({"name": rpm.name, "sha256": digest})
    record = {
        "schema": SCHEMA,
        "cell_id": cell_id,
        "architecture": architecture,
        "parent_action_key": parent_action_key,
        "owner": owner,
        "owner_digest": owner_digest,
        "deferred": deferred,
        "rpms": entries,
    }
    (out_dir / MANIFEST).write_text(
        json.dumps(record, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
    return record


def read_intermediate(directory: pathlib.Path) -> dict:
    path = directory / MANIFEST
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise CollectError(f"{directory}: unreadable {MANIFEST}: {error}") from error
    if not isinstance(record, dict):
        raise CollectError(f"{directory}: malformed {MANIFEST} (not an object)")
    required = ("parent_action_key", "owner", "owner_digest", "deferred", "rpms")
    missing = [key for key in required if key not in record]
    if record.get("schema") != SCHEMA or missing:
        raise CollectError(f"{directory}: malformed {MANIFEST} (missing {missing})")
    strings = ("parent_action_key", "owner", "owner_digest")
    valid = (
        all(isinstance(record[key], str) for key in strings)
        and isinstance(record["deferred"], bool)
        and isinstance(record["rpms"], list)
        and all(
            isinstance(rpm, dict)
            and isinstance(rpm.get("name"), str)
            and isinstance(rpm.get("sha256"), str)
            for rpm in record["rpms"]
        )
        and all(isinstance(record.get(key, ""), str) for key in ("cell_id", "architecture"))
    )
    if not valid:
        raise CollectError(f"{directory}: malformed {MANIFEST} (wrong field types)")
    record["_dir"] = directory
    return record


def _valid_rpm_name(name: object) -> bool:
    return isinstance(name, str) and name == os.path.basename(name) and name.endswith(".rpm")


def collect(
    plan: dict,
    intermediates: list[pathlib.Path],
    out_dir: pathlib.Path,
    expected_parent_key: str = "",
    *,
    allow_partial: bool = False,
    expect_cell_id: str = "",
    expect_architecture: str = "",
) -> dict:
    if not intermediates:
        raise CollectError("no intermediates provided")
    records = [read_intermediate(directory) for directory in intermediates]
    by_owner: dict[str, dict] = {}
    for record in records:
        owner = record["owner"]
        if owner in by_owner:
            raise CollectError(f"owner {owner} was staged twice")
        by_owner[owner] = record

    expected_owners = set(plan["owners"])
    unknown = sorted(set(by_owner) - expected_owners)
    if unknown:
        raise CollectError(f"unknown owners staged: {unknown}")
    absent = sorted(expected_owners - set(by_owner))
    if absent and not allow_partial:
        raise CollectError(f"owners missing from the collection: {absent}")

    parent_keys = {record["parent_action_key"] for record in records}
    if len(parent_keys) != 1 or "" in parent_keys:
        raise CollectError(f"parent action keys differ or are empty: {sorted(parent_keys)}")
    parent_key = parent_keys.pop()
    if expected_parent_key and parent_key != expected_parent_key:
        raise CollectError(
            f"parent action key {parent_key} is not the cell's {expected_parent_key}"
        )
    cells = {record.get("cell_id", "") for record in records}
    if len(cells) != 1:
        raise CollectError(f"intermediates come from different cells: {sorted(cells)}")
    cell_id = cells.pop()
    if expect_cell_id and cell_id != expect_cell_id:
        raise CollectError(f"intermediates belong to cell {cell_id!r}, expected {expect_cell_id!r}")
    arches = {record.get("architecture", "") for record in records}
    if len(arches) != 1:
        raise CollectError(f"intermediates come from different architectures: {sorted(arches)}")
    architecture = arches.pop()
    if expect_architecture and architecture != expect_architecture:
        raise CollectError(
            f"intermediates belong to architecture {architecture!r}, "
            f"expected {expect_architecture!r}"
        )

    for owner, record in by_owner.items():
        planned = plan["owners"][owner]["digest"]
        if record["owner_digest"] != planned:
            raise CollectError(
                f"{owner} owner digest {record['owner_digest']} does not match "
                f"the plan's {planned}"
            )

    sources: dict[str, tuple[str, pathlib.Path]] = {}
    for owner in sorted(by_owner):
        record = by_owner[owner]
        for rpm in record["rpms"]:
            name = rpm["name"]
            if not _valid_rpm_name(name):
                raise CollectError(f"{owner}: invalid RPM filename {name!r}")
            if name in sources:
                raise CollectError(
                    f"RPM filename collision: {name} is in both {sources[name][0]} and {owner}"
                )
            path = record["_dir"] / "artifacts" / name
            if not path.is_file() or sha256_file(path) != rpm["sha256"]:
                raise CollectError(f"{owner}: {name} is missing or does not match its SHA-256")
            sources[name] = (owner, path)

    artifacts = out_dir / "artifacts"
    artifacts.mkdir(parents=True, exist_ok=True)
    owners_rpms: dict[str, list[str]] = {}
    for name, (owner, path) in sorted(sources.items()):
        shutil.copy2(path, artifacts / name)
        owners_rpms.setdefault(owner, []).append(name)
    (out_dir / "action-key.txt").write_text(parent_key + "\n", encoding="utf-8")
    owner_digests = {
        owner: record["owner_digest"]
        for owner, record in sorted(by_owner.items())
    }
    owners_doc = {
        "schema": SCHEMA,
        "cell_id": cell_id,
        "architecture": architecture,
        "parent_action_key": parent_key,
        "owner_digests": owner_digests,
        "owners": owners_rpms,
    }
    (out_dir / FANOUT_OWNERS_FILE).write_text(
        json.dumps(owners_doc, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )

    deferred = sorted(owner for owner, record in by_owner.items() if record["deferred"])
    return {
        "parent_action_key": parent_key,
        "rpms": len(sources),
        "deferred": bool(deferred),
        "deferred_owners": deferred,
        "missing_owners": absent,
    }


def _copy_owner_rpms(
    src_artifacts: pathlib.Path, dst_artifacts: pathlib.Path, names: list[object]
) -> list[str]:
    copied: list[str] = []
    for name in names:
        if not _valid_rpm_name(name):
            continue
        src = src_artifacts / name
        if src.is_file():
            dst_artifacts.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst_artifacts / name)
            copied.append(name)
    return copied


def restore_partial(
    plan: dict,
    partial_dir: pathlib.Path,
    owner: str,
    parent_action_key: str,
    out_dir: pathlib.Path,
    other_owners_out: pathlib.Path | None = None,
) -> dict:
    """Restore only `owner`'s own RPMs from a fan-out partial resume directory."""
    if owner not in plan["owners"]:
        raise CollectError(f"unknown owner {owner!r}")
    if not parent_action_key:
        raise CollectError("parent action key is empty")

    manifest_path = partial_dir / FANOUT_OWNERS_FILE
    src_artifacts = partial_dir / "artifacts"
    if not manifest_path.is_file() or not src_artifacts.is_dir():
        return {"restored": 0, "owner_resume": False, "other_owners_rpms": 0}
    try:
        doc = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"restored": 0, "owner_resume": False, "other_owners_rpms": 0}
    if (
        not isinstance(doc, dict)
        or doc.get("schema") != SCHEMA
        or doc.get("parent_action_key") != parent_action_key
        or not isinstance(doc.get("owner_digests"), dict)
        or not isinstance(doc.get("owners"), dict)
    ):
        return {"restored": 0, "owner_resume": False, "other_owners_rpms": 0}

    owners_map = doc["owners"]
    digests_map = doc["owner_digests"]
    expected_digest = plan["owners"][owner]["digest"]
    owner_names = owners_map.get(owner)
    if digests_map.get(owner) == expected_digest and isinstance(owner_names, list):
        restored = len(
            _copy_owner_rpms(src_artifacts, out_dir / "artifacts", owner_names)
        )
    else:
        restored = 0

    other_owners: dict[str, list[str]] = {}
    other_digests: dict[str, str] = {}
    other_count = 0
    if other_owners_out is not None:
        for other, names in sorted(owners_map.items()):
            if other == owner or other not in plan["owners"] or not isinstance(names, list):
                continue
            other_expected = plan["owners"][other]["digest"]
            if digests_map.get(other) != other_expected:
                continue
            copied = _copy_owner_rpms(src_artifacts, other_owners_out / "artifacts", names)
            if copied:
                other_owners[other] = copied
                other_digests[other] = other_expected
                other_count += len(copied)
        if other_count > 0:
            other_owners_out.mkdir(parents=True, exist_ok=True)
            other_doc = {
                "schema": SCHEMA,
                "cell_id": doc.get("cell_id", ""),
                "architecture": doc.get("architecture", ""),
                "parent_action_key": parent_action_key,
                "owner_digests": other_digests,
                "owners": other_owners,
            }
            (other_owners_out / FANOUT_OWNERS_FILE).write_text(
                json.dumps(other_doc, sort_keys=True, indent=2) + "\n", encoding="utf-8"
            )

    return {
        "restored": restored,
        "owner_resume": other_count > 0,
        "other_owners_rpms": other_count,
    }


def add_plan_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--order", type=pathlib.Path, default=ROOT / "build-order-hummingbird-desktops.yml"
    )
    parser.add_argument(
        "--catalog", type=pathlib.Path, default=ROOT / "manifests" / "hummingbird-desktops.yaml"
    )
    parser.add_argument(
        "--gap-report", type=pathlib.Path, default=ROOT / "docs" / "hummingbird-desktop-gap.json"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    owner = commands.add_parser("owner-packages", help="write one owner's package paths")
    add_plan_arguments(owner)
    owner.add_argument("--owner", required=True)
    owner.add_argument("--output", type=pathlib.Path, required=True,
                       help="file for CHAIN_PACKAGES_FILE, one path per line")

    stage = commands.add_parser("stage-intermediate", help="record one owner's output")
    add_plan_arguments(stage)
    stage.add_argument("--owner", required=True)
    stage.add_argument("--parent-action-key", required=True)
    stage.add_argument("--artifacts", type=pathlib.Path, required=True)
    stage.add_argument("--out-dir", type=pathlib.Path, required=True)
    stage.add_argument("--deferred", action="store_true")
    stage.add_argument("--cell-id", default="")
    stage.add_argument("--architecture", default="")
    stage.add_argument("--exclude-intermediate", type=pathlib.Path, action="append", default=[],
                       help="an intermediate.json whose RPMs were seeded into --artifacts and "
                            "are not this owner's output; repeatable")

    merge = commands.add_parser("collect", help="verify and merge every owner's output")
    add_plan_arguments(merge)
    merge.add_argument("--intermediate", type=pathlib.Path, action="append", required=True,
                       help="a staged owner directory; repeat once per owner")
    merge.add_argument("--out-dir", type=pathlib.Path, required=True)
    merge.add_argument("--expect-parent-action-key", default="")
    merge.add_argument("--expect-cell-id", default="")
    merge.add_argument("--expect-architecture", default="")
    merge.add_argument("--allow-partial", action="store_true",
                       help="bank verified present intermediates even when some owners are missing")

    restore = commands.add_parser("restore-partial", help="filter restored partial RPMs by owner")
    add_plan_arguments(restore)
    restore.add_argument("--partial-dir", type=pathlib.Path, required=True)
    restore.add_argument("--owner", required=True)
    restore.add_argument("--parent-action-key", required=True)
    restore.add_argument("--out-dir", type=pathlib.Path, required=True)
    restore.add_argument("--other-owners-out", type=pathlib.Path, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        plan = load_plan(args)
        if args.command == "owner-packages":
            paths = owner_paths(plan, args.owner)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text("".join(f"{path}\n" for path in paths), encoding="utf-8")
            print(f"owner_digest={plan['owners'][args.owner]['digest']}")
            print(f"packages={len(paths)}")
        elif args.command == "stage-intermediate":
            record = stage_intermediate(
                plan, args.owner, args.parent_action_key, args.artifacts,
                args.out_dir, args.deferred, args.cell_id, args.architecture,
                args.exclude_intermediate,
            )
            print(f"staged {args.owner}: {len(record['rpms'])} RPMs, deferred={record['deferred']}")
        elif args.command == "restore-partial":
            result = restore_partial(
                plan, args.partial_dir, args.owner, args.parent_action_key,
                args.out_dir, args.other_owners_out,
            )
            print(f"restored={result['restored']}")
            print(f"owner_resume={str(result['owner_resume']).lower()}")
            print(f"other_owners_rpms={result['other_owners_rpms']}")
        else:
            result = collect(
                plan,
                args.intermediate,
                args.out_dir,
                args.expect_parent_action_key,
                allow_partial=args.allow_partial,
                expect_cell_id=args.expect_cell_id,
                expect_architecture=args.expect_architecture,
            )
            print(f"collected {result['rpms']} RPMs under {result['parent_action_key']}")
            print(f"rpms={result['rpms']}")
            print(f"deferred={str(result['deferred']).lower()}")
            if result["deferred_owners"]:
                print("deferred_owners=" + ",".join(result["deferred_owners"]))
            if result["missing_owners"]:
                print("missing_owners=" + ",".join(result["missing_owners"]))
    except (CollectError, OSError, ValueError, KeyError, yaml.YAMLError) as error:
        print(f"cannot run the Hummingbird desktop fan-out: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
