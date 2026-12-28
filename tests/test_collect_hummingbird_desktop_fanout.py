"""Tests for staging and collecting the Hummingbird per-desktop fan-out (#1409)."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "collect-hummingbird-desktop-fanout.py"
PLAN_TEST = ROOT / "tests" / "test_plan_hummingbird_desktop_fanout.py"
KEY = "sha256:parent"


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


collector = load("collect_hummingbird_desktop_fanout", SCRIPT)
plan_tests = load("plan_tests_for_collector", PLAN_TEST)


@pytest.fixture()
def plan():
    return plan_tests.load_planner().build_plan(*plan_tests.tiny_inputs())


def stage(plan, tmp_path, owner, rpms, key=KEY, deferred=False, digest=None, arch="x86_64"):
    artifacts = tmp_path / f"in-{owner}"
    artifacts.mkdir()
    for name, content in rpms.items():
        (artifacts / name).write_bytes(content)
    out = tmp_path / f"staged-{owner}"
    collector.stage_intermediate(plan, owner, key, artifacts, out, deferred, "cell", arch)
    if digest:
        record = json.loads((out / "intermediate.json").read_text())
        record["owner_digest"] = digest
        (out / "intermediate.json").write_text(json.dumps(record))
    return out


def stage_all(plan, tmp_path, **overrides):
    dirs = []
    for owner in plan["owners"]:
        kwargs = overrides.get(owner, {})
        rpms = kwargs.pop("rpms", {f"{owner}-1.0-1.rpm": owner.encode()})
        dirs.append(stage(plan, tmp_path, owner, rpms, **kwargs))
    return dirs


def test_owner_packages_lists_ordered_paths_once_with_the_digest(plan, tmp_path):
    shared = collector.owner_paths(plan, "shared")
    assert shared == ["src/shared/bootstrap-lib", "src/shared/shared-lib"]
    assert collector.owner_paths(plan, "gnome") == ["src/gnome/gnome-only"]

    output = tmp_path / "gnome.txt"
    argv = ["owner-packages", "--owner", "gnome", "--output", str(output)]
    # The real manifests must plan end to end through the CLI.
    result = subprocess.run(
        [sys.executable, str(SCRIPT), *argv], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    assert "owner_digest=sha256:" in result.stdout
    assert output.read_text().splitlines()


def test_collect_merges_all_owners_and_writes_the_action_key(plan, tmp_path):
    dirs = stage_all(plan, tmp_path)
    out = tmp_path / "merged"
    result = collector.collect(plan, dirs, out, KEY)
    assert result["rpms"] == len(plan["owners"])
    assert result["deferred"] is False
    assert (out / "action-key.txt").read_text() == KEY + "\n"
    assert sorted(p.name for p in (out / "artifacts").glob("*.rpm")) == sorted(
        f"{owner}-1.0-1.rpm" for owner in plan["owners"]
    )


def test_collect_reports_a_deferred_owner(plan, tmp_path):
    dirs = stage_all(plan, tmp_path, kde={"deferred": True})
    result = collector.collect(plan, dirs, tmp_path / "merged")
    assert result["deferred"] is True
    assert result["deferred_owners"] == ["kde"]


def test_collect_fails_closed_when_an_owner_is_missing(plan, tmp_path):
    dirs = stage_all(plan, tmp_path)[:-1]
    out = tmp_path / "merged"
    with pytest.raises(collector.CollectError, match="missing"):
        collector.collect(plan, dirs, out)
    assert not (out / "action-key.txt").exists()


def test_collect_fails_closed_on_a_different_parent_action_key(plan, tmp_path):
    dirs = stage_all(plan, tmp_path, niri={"key": "sha256:other"})
    with pytest.raises(collector.CollectError, match="parent action keys differ"):
        collector.collect(plan, dirs, tmp_path / "merged")


def test_collect_fails_closed_on_a_stale_cell_key(plan, tmp_path):
    dirs = stage_all(plan, tmp_path)
    with pytest.raises(collector.CollectError, match="not the cell's"):
        collector.collect(plan, dirs, tmp_path / "merged", "sha256:new")


def test_collect_fails_closed_on_a_different_owner_digest(plan, tmp_path):
    dirs = stage_all(plan, tmp_path, xfce={"digest": "sha256:stale"})
    with pytest.raises(collector.CollectError, match="owner digest"):
        collector.collect(plan, dirs, tmp_path / "merged")


def test_collect_fails_closed_on_an_rpm_filename_collision(plan, tmp_path):
    dirs = stage_all(
        plan,
        tmp_path,
        gnome={"rpms": {"same-1.0-1.rpm": b"a"}},
        kde={"rpms": {"same-1.0-1.rpm": b"b"}},
    )
    out = tmp_path / "merged"
    with pytest.raises(collector.CollectError, match="collision"):
        collector.collect(plan, dirs, out)
    assert not (out / "artifacts").exists()


def test_collect_rejects_an_rpm_changed_after_staging(plan, tmp_path):
    dirs = stage_all(plan, tmp_path)
    next(dirs[0].glob("artifacts/*.rpm")).write_bytes(b"tampered")
    with pytest.raises(collector.CollectError, match="SHA-256"):
        collector.collect(plan, dirs, tmp_path / "merged")


def test_collect_fails_closed_on_mixed_architectures(plan, tmp_path):
    dirs = stage_all(plan, tmp_path, kde={"arch": "aarch64"})
    out = tmp_path / "merged"
    with pytest.raises(collector.CollectError, match="architectures"):
        collector.collect(plan, dirs, out)
    assert not (out / "artifacts").exists()


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r: [],
        lambda r: None,
        lambda r: {**r, "deferred": "false"},
        lambda r: {**r, "owner": ["gnome"]},
        lambda r: {**r, "parent_action_key": 7},
        lambda r: {**r, "rpms": "x.rpm"},
        lambda r: {**r, "rpms": ["x.rpm"]},
        lambda r: {**r, "rpms": [{"name": "x.rpm"}]},
        lambda r: {**r, "rpms": [{"name": "x.rpm", "sha256": 1}]},
        lambda r: {**r, "architecture": 1},
    ],
)
def test_collect_fails_closed_on_a_malformed_intermediate(plan, tmp_path, mutate):
    dirs = stage_all(plan, tmp_path)
    manifest = dirs[0] / "intermediate.json"
    manifest.write_text(json.dumps(mutate(json.loads(manifest.read_text()))))
    with pytest.raises(collector.CollectError, match="malformed"):
        collector.collect(plan, dirs, tmp_path / "merged")


def test_stage_leaves_out_rpms_seeded_from_another_intermediate(plan, tmp_path):
    shared = stage(plan, tmp_path, "shared", {"lib-1.0-1.rpm": b"lib"})
    seeded = tmp_path / "in-gnome"
    seeded.mkdir()
    (seeded / "lib-1.0-1.rpm").write_bytes(b"lib")
    (seeded / "gnome-1.0-1.rpm").write_bytes(b"gnome")
    out = tmp_path / "staged-gnome"
    record = collector.stage_intermediate(
        plan, "gnome", KEY, seeded, out, False, "cell", "x86_64",
        [shared / "intermediate.json"],
    )
    assert [rpm["name"] for rpm in record["rpms"]] == ["gnome-1.0-1.rpm"]
    assert not (out / "artifacts" / "lib-1.0-1.rpm").exists()


def test_stage_keeps_a_same_name_rpm_that_differs_so_collect_rejects_it(plan, tmp_path):
    shared = stage(plan, tmp_path, "shared", {"lib-1.0-1.rpm": b"lib"})
    rebuilt = tmp_path / "in-gnome"
    rebuilt.mkdir()
    (rebuilt / "lib-1.0-1.rpm").write_bytes(b"rebuilt")
    out = tmp_path / "staged-gnome"
    record = collector.stage_intermediate(
        plan, "gnome", KEY, rebuilt, out, False, "cell", "x86_64", [shared / "intermediate.json"]
    )
    assert [rpm["name"] for rpm in record["rpms"]] == ["lib-1.0-1.rpm"]


def test_stage_cli_takes_a_repeatable_exclude_intermediate(plan, tmp_path):
    shared = stage(plan, tmp_path, "shared", {"lib-1.0-1.rpm": b"lib"})
    seeded = tmp_path / "in-kde"
    seeded.mkdir()
    (seeded / "lib-1.0-1.rpm").write_bytes(b"lib")
    (seeded / "kde-1.0-1.rpm").write_bytes(b"kde")
    out = tmp_path / "staged-kde"
    argv = [
        "stage-intermediate", "--owner", "kde", "--parent-action-key", KEY,
        "--artifacts", str(seeded), "--out-dir", str(out),
        "--exclude-intermediate", str(shared / "intermediate.json"),
        "--exclude-intermediate", str(shared / "intermediate.json"),
    ]
    result = subprocess.run([sys.executable, str(SCRIPT), *argv], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "1 RPMs" in result.stdout


def test_an_owner_staged_without_the_seeded_rpms_collects_cleanly(plan, tmp_path):
    shared = stage(plan, tmp_path, "shared", {"lib-1.0-1.rpm": b"lib"})
    dirs = [shared]
    for owner in plan["owners"]:
        if owner == "shared":
            continue
        seeded = tmp_path / f"seed-{owner}"
        seeded.mkdir()
        (seeded / "lib-1.0-1.rpm").write_bytes(b"lib")
        (seeded / f"{owner}-1.0-1.rpm").write_bytes(owner.encode())
        out = tmp_path / f"staged-{owner}"
        collector.stage_intermediate(
            plan, owner, KEY, seeded, out, False, "cell", "x86_64", [shared / "intermediate.json"]
        )
        dirs.append(out)
    result = collector.collect(plan, dirs, tmp_path / "merged", KEY)
    assert result["rpms"] == len(plan["owners"])


def test_collect_allow_partial_merges_present_owners_and_writes_fanout_owners(plan, tmp_path):
    dirs = [d for d in stage_all(plan, tmp_path) if json.loads((d / "intermediate.json").read_text())["owner"] != "kde"]
    out = tmp_path / "merged"
    result = collector.collect(
        plan, dirs, out, KEY, allow_partial=True, expect_cell_id="cell", expect_architecture="x86_64"
    )
    assert result["rpms"] == len(plan["owners"]) - 1
    assert result["missing_owners"] == ["kde"]
    assert (out / "action-key.txt").read_text() == KEY + "\n"
    owners_doc = json.loads((out / "fanout-owners.json").read_text())
    assert owners_doc["parent_action_key"] == KEY
    assert owners_doc["owners"]["shared"] == ["shared-1.0-1.rpm"]
    assert "kde" not in owners_doc["owners"]


@pytest.mark.parametrize(
    "scenario",
    ["collision", "owner_digest", "parent_key", "cell_id", "architecture", "tampered_rpm"],
)
def test_collect_allow_partial_still_fails_closed_on_integrity_errors(plan, tmp_path, scenario):
    overrides = {}
    if scenario == "collision":
        overrides = {
            "gnome": {"rpms": {"same-1.0-1.rpm": b"a"}},
            "cosmic": {"rpms": {"same-1.0-1.rpm": b"b"}},
        }
    elif scenario == "owner_digest":
        overrides = {"xfce": {"digest": "sha256:stale"}}
    elif scenario == "parent_key":
        overrides = {"niri": {"key": "sha256:other"}}
    elif scenario == "architecture":
        overrides = {"gnome": {"arch": "aarch64"}}

    dirs = [
        d for d in stage_all(plan, tmp_path, **overrides)
        if json.loads((d / "intermediate.json").read_text())["owner"] != "kde"
    ]
    if scenario == "tampered_rpm":
        next(dirs[0].glob("artifacts/*.rpm")).write_bytes(b"tampered")

    out = tmp_path / "merged"
    expect_cell = "other-cell" if scenario == "cell_id" else "cell"
    with pytest.raises(collector.CollectError):
        collector.collect(
            plan, dirs, out, KEY,
            allow_partial=True, expect_cell_id=expect_cell, expect_architecture="x86_64",
        )
    assert not (out / "artifacts").exists()
    assert not (out / "action-key.txt").exists()


def test_restore_partial_isolates_shared_and_stages_other_owners(plan, tmp_path):
    dirs = stage_all(plan, tmp_path)
    partial_dir = tmp_path / "partial"
    collector.collect(plan, dirs, partial_dir, KEY)

    shared_cell = tmp_path / "shared-cell"
    other_resume = tmp_path / "other-resume"
    shared_res = collector.restore_partial(
        plan, partial_dir, "shared", KEY, shared_cell, other_owners_out=other_resume
    )
    assert shared_res["restored"] == 1
    assert shared_res["owner_resume"] is True
    assert [p.name for p in (shared_cell / "artifacts").glob("*.rpm")] == ["shared-1.0-1.rpm"]
    assert sorted(p.name for p in (other_resume / "artifacts").glob("*.rpm")) == sorted(
        f"{owner}-1.0-1.rpm" for owner in plan["owners"] if owner != "shared"
    )

    gnome_cell = tmp_path / "gnome-cell"
    gnome_res = collector.restore_partial(plan, other_resume, "gnome", KEY, gnome_cell)
    assert gnome_res["restored"] == 1
    assert [p.name for p in (gnome_cell / "artifacts").glob("*.rpm")] == ["gnome-1.0-1.rpm"]


def test_restore_partial_ignores_missing_or_mismatched_fanout_owners(plan, tmp_path):
    partial_dir = tmp_path / "legacy-partial"
    (partial_dir / "artifacts").mkdir(parents=True)
    (partial_dir / "artifacts" / "gnome-1.0-1.rpm").write_bytes(b"gnome")
    out = tmp_path / "shared-cell"
    other = tmp_path / "other-resume"
    res = collector.restore_partial(plan, partial_dir, "shared", KEY, out, other_owners_out=other)
    assert res["restored"] == 0
    assert res["owner_resume"] is False
    assert not (out / "artifacts").exists()

    dirs = stage_all(plan, tmp_path)
    collector.collect(plan, dirs, partial_dir, KEY)
    res2 = collector.restore_partial(plan, partial_dir, "shared", "sha256:different", out)
    assert res2["restored"] == 0
    assert not (out / "artifacts").exists()


def test_collect_records_owner_digests_and_preserves_them_in_other_owners_out(plan, tmp_path):
    dirs = stage_all(plan, tmp_path)
    partial_dir = tmp_path / "partial"
    collector.collect(plan, dirs, partial_dir, KEY)

    owners_doc = json.loads((partial_dir / "fanout-owners.json").read_text())
    assert owners_doc["owner_digests"] == {
        owner: plan["owners"][owner]["digest"] for owner in plan["owners"]
    }

    shared_cell = tmp_path / "shared-cell"
    other_resume = tmp_path / "other-resume"
    res = collector.restore_partial(
        plan, partial_dir, "shared", KEY, shared_cell, other_owners_out=other_resume
    )
    assert res["restored"] == 1
    assert res["owner_resume"] is True
    other_doc = json.loads((other_resume / "fanout-owners.json").read_text())
    assert other_doc["owner_digests"] == {
        owner: plan["owners"][owner]["digest"]
        for owner in plan["owners"]
        if owner != "shared"
    }


def test_restore_partial_rejects_mismatched_owner_digest_with_same_parent_key(plan, tmp_path):
    dirs = stage_all(plan, tmp_path)
    partial_dir = tmp_path / "partial"
    collector.collect(plan, dirs, partial_dir, KEY)

    # Re-partitioning moves a package into/out of gnome without moving parent_action_key.
    repartitioned = json.loads(json.dumps(plan))
    repartitioned["owners"]["gnome"]["digest"] = "sha256:repartitioned-gnome"

    gnome_cell = tmp_path / "gnome-cell"
    gnome_res = collector.restore_partial(repartitioned, partial_dir, "gnome", KEY, gnome_cell)
    assert gnome_res["restored"] == 0
    assert not (gnome_cell / "artifacts").exists()

    shared_cell = tmp_path / "shared-cell"
    other_resume = tmp_path / "other-resume"
    shared_res = collector.restore_partial(
        repartitioned, partial_dir, "shared", KEY, shared_cell, other_owners_out=other_resume
    )
    assert shared_res["restored"] == 1
    assert shared_res["owner_resume"] is True
    assert not (other_resume / "artifacts" / "gnome-1.0-1.rpm").exists()
    other_doc = json.loads((other_resume / "fanout-owners.json").read_text())
    assert "gnome" not in other_doc["owners"]
    assert "gnome" not in other_doc["owner_digests"]
    assert (other_resume / "artifacts" / "kde-1.0-1.rpm").is_file()

    # Legacy fanout-owners.json without owner_digests must also be rejected.
    legacy_doc = json.loads((partial_dir / "fanout-owners.json").read_text())
    legacy_doc.pop("owner_digests", None)
    (partial_dir / "fanout-owners.json").write_text(json.dumps(legacy_doc))
    legacy_out = tmp_path / "legacy-out"
    legacy_other = tmp_path / "legacy-other"
    legacy_res = collector.restore_partial(
        plan, partial_dir, "shared", KEY, legacy_out, other_owners_out=legacy_other
    )
    assert legacy_res == {"restored": 0, "owner_resume": False, "other_owners_rpms": 0}
    assert not (legacy_out / "artifacts").exists()
    assert not (legacy_other / "artifacts").exists()
