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
