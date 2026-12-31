"""`ci.peers`: a cell builds the unpublished siblings its recipe needs.

A cell resolves other recipes from the published index only. A set that must
move together (gala 9 and the users of its D-Bus names, tunaos-packages#1450)
could then never pass before it was published, and could not be published
before it passed. A recipe that names a peer gets it built in its own cell.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
RUNNER = "scripts/run-package-factory-cell.sh"


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tideforge = _load("tideforge_for_peers", "tideforge.py")
cache = _load("action_cache_for_peers", "tideforge-action-cache.py")
reproducibility = _load("reproducibility_for_peers", "verify-reproducibility.py")


def _recipe(root: Path, name: str, **fields) -> Path:
    path = root / name / "package.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump({"name": name, "targets": ["ubuntu"], **fields}), encoding="utf-8")
    return path


def test_peer_recipes_resolve_in_the_declared_order(tmp_path):
    first, second = _recipe(tmp_path, "one"), _recipe(tmp_path, "two")
    head = _recipe(tmp_path, "head", ci={"peers": ["two", "one"]})
    assert tideforge.cell_peer_recipes(head, "ubuntu") == [second, first]
    assert tideforge.cell_peer_recipes(first, "ubuntu") == []


@pytest.mark.parametrize("peers", ["gala", [1], ["../gala"], ["one", "one"], ["head"]])
def test_malformed_peers_are_rejected(tmp_path, peers):
    _recipe(tmp_path, "one")
    head = _recipe(tmp_path, "head", ci={"peers": peers})
    with pytest.raises(SystemExit):
        tideforge.cell_peer_recipes(head, "ubuntu")


def test_a_peer_must_exist_enable_the_target_and_have_its_peers_listed(tmp_path):
    _recipe(tmp_path, "elsewhere", targets=["debian"])
    _recipe(tmp_path, "leaf")
    _recipe(tmp_path, "nested", ci={"peers": ["leaf"]})
    for name in ("missing", "elsewhere", "nested"):
        with pytest.raises(SystemExit):
            tideforge.cell_peer_recipes(_recipe(tmp_path, "head", ci={"peers": [name]}), "ubuntu")


def test_validate_rejects_peers_on_a_target_whose_cell_ignores_them():
    recipe = yaml.safe_load((ROOT / "packages/io.elementary.wingpanel/package.yaml").read_text())
    recipe["ci"] = {"peers": ["gala"]}
    tideforge.validate(recipe)
    recipe = yaml.safe_load((ROOT / "packages/wayland-protocols/package.yaml").read_text())
    recipe["ci"] = {**recipe.get("ci", {}), "peers": ["gala"]}
    with pytest.raises(SystemExit):
        tideforge.validate(recipe)


def _key(recipe: Path) -> str:
    return cache.action_key(
        cache.action_inputs(
            argparse.Namespace(
                root=str(ROOT), recipe=str(recipe), factory=str(ROOT / "manifests/package-factory.yaml"),
                target="ubuntu", arch="amd64", image="registry.example/build@sha256:" + "a" * 64,
                source_date_epoch=1, dependency_key=[],
            )
        )
    )


def test_a_changed_peer_changes_the_action_key(tmp_path, monkeypatch):
    # The cached artifacts hold the peer's packages, so its recipe is an input.
    monkeypatch.setattr(cache, "relative_recipe_path", lambda recipe, root: recipe.parent.name)
    head = _recipe(tmp_path, "head", ci={"peers": ["one"]})
    peer = _recipe(tmp_path, "one")
    alone = _recipe(tmp_path, "alone")
    before, before_alone = _key(head), _key(alone)
    peer.write_text(peer.read_text() + "release: tuna2\n", encoding="utf-8")
    assert _key(head) != before
    assert _key(alone) == before_alone


@pytest.fixture
def factory(tmp_path):
    """The real cell scripts, with recording stubs for docker and python3."""
    shutil.copytree(ROOT / "scripts", tmp_path / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    (tmp_path / "bin").mkdir()
    stubs = {
        "python3": """
case "$1 ${2:-}" in
  "scripts/tideforge.py peers")
    [ -z "${PEERS_FAIL:-}" ] || exit 1
    case "$3" in *head/*) echo packages/gala/package.yaml ;; esac ;;
  "scripts/tideforge.py render")
    while [ $# -gt 0 ]; do [ "$1" = --output ] && mkdir -p "$2"; shift; done ;;
  "scripts/assemble-deb-source-tree.py "*) mkdir -p "$3" ;;
esac
""",
        "docker": """
root= peers=
for arg in "$@"; do
  case "$arg" in
    *:/work) root=${arg%:/work} ;;
    *:/peers:ro) peers=${arg%:/peers:ro} ;;
  esac
done
name=head
case "$root" in */peers/gala/*) name=gala ;; esac
[ "${DOCKER_FAIL:-}" != "$name" ] || exit 1
echo "$name sees $( [ -z "$peers" ] || (cd "$peers" && find . -type f) )" >> "$DOCKER_LOG"
mkdir -p "$root/artifacts" "$root/rpmbuild/RPMS"
echo "$name" | tee "$root/artifacts/$name.deb" > "$root/rpmbuild/RPMS/$name.rpm"
""",
    }
    for name, body in stubs.items():
        stub = tmp_path / "bin" / name
        stub.write_text("#!/usr/bin/env bash\nset -eu\n" + body, encoding="utf-8")
        stub.chmod(0o755)

    def run(**env):
        log = tmp_path / "docker.log"
        log.unlink(missing_ok=True)
        completed = subprocess.run(
            ["bash", RUNNER], cwd=tmp_path, capture_output=True, text=True, check=False,
            env={
                **os.environ, "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}",
                "CELL_ID": "cell", "ENGINE": "tideforge", "TARGET": "ubuntu", "FORMAT": "deb",
                "ARCHITECTURE": "amd64", "IMAGE": "ubuntu", "SOURCE_DATE_EPOCH": "1",
                "RECIPE": "packages/head/package.yaml", "DOCKER_LOG": str(log), **env,
            },
        )
        return completed, log.read_text().splitlines() if log.exists() else []

    run.artifacts = tmp_path / ".factory/cell/artifacts"
    return run


@pytest.mark.parametrize(
    ("env", "suffix"),
    [({}, "deb"), ({"FORMAT": "rpm", "TARGET": "opensuse-tumbleweed"}, "rpm")],
)
def test_the_cell_builds_the_peer_first_and_keeps_it_out_of_its_own_packages(factory, env, suffix):
    completed, builds = factory(**env)
    assert completed.returncode == 0, completed.stderr
    assert builds == ["gala sees ", f"head sees ./gala/gala.{suffix}"]
    # Publishers ship artifacts/*.deb and artifacts/*.rpm, so a peer must stay
    # in a directory below, where only this cell's verify reads it.
    assert [path.name for path in factory.artifacts.glob(f"*.{suffix}")] == [f"head.{suffix}"]
    # The one bounded re-run after an upstream fetch fault keeps a built peer.
    _, builds = factory(**env)
    assert builds == [f"head sees ./gala/gala.{suffix}"]


def _steps(path: str) -> list[dict]:
    document = yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))
    return document["runs"]["steps"] if "runs" in document else document["jobs"]["build"]["steps"]


def _step(path: str, name: str) -> dict:
    return next(step for step in _steps(path) if step.get("name") == name)


GATE = ".github/workflows/package-factory-cell.yml"
PUBLISHER = ".github/actions/tideforge-cached-cell/action.yml"


@pytest.mark.parametrize("recorder", [GATE, PUBLISHER])
@pytest.mark.parametrize(
    ("env", "suffix"),
    [({}, "deb"), ({"FORMAT": "rpm", "TARGET": "opensuse-tumbleweed"}, "rpm")],
)
def test_a_recorded_and_restored_cell_keeps_the_peer_out_of_its_own_packages(
    factory, tmp_path, recorder, env, suffix
):
    completed, _ = factory(**env)
    assert completed.returncode == 0, completed.stderr
    key = "sha256:" + "a" * 64
    # The recorder's own shell, on what the build left behind.
    subprocess.run(
        ["bash", "-c", _step(recorder, "Record a new ActionResult")["run"]], cwd=tmp_path, check=True,
        env={
            **os.environ, "PATH": f"{Path(sys.executable).parent}:{os.environ['PATH']}",
            "MATRIX_ID": "cell", "CELL_ID": "cell", "STEPS_IDENTITY_OUTPUTS_KEY": key, "KEY": key,
        },
    )
    result = json.loads((tmp_path / ".factory/cell/action-result.json").read_text(encoding="utf-8"))
    cache.promote_to_cas(result, factory.artifacts, tmp_path / "cas")
    cache.restore_from_cas(key, tmp_path / "cas", tmp_path / "restored")

    def tree(root: Path) -> dict[str, bytes]:
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}

    restored = tmp_path / "restored/artifacts"
    assert [path.name for path in restored.glob(f"*.{suffix}")] == [f"head.{suffix}"]
    # Verify still needs the peer on a hit, from the directory it reads.
    assert (restored / f"peers/gala/gala.{suffix}").is_file()
    assert tree(restored) == tree(factory.artifacts)


def test_the_attested_sbom_leaves_the_peers_out():
    # Syft reads packages in subdirectories, and the SBOM is attested for the
    # packages this cell ships.
    step = _step(GATE, "Generate SPDX SBOM")
    assert step["env"]["SYFT_EXCLUDE"] == "./peers/**"


def test_a_divergent_peer_does_not_count_against_the_cell_that_uses_it(tmp_path):
    for build in ("a", "b"):
        (tmp_path / build / "peers/gala").mkdir(parents=True)
        (tmp_path / build / "head.deb").write_text("same", encoding="utf-8")
        (tmp_path / build / "peers/gala/gala.deb").write_text(build, encoding="utf-8")
    verdict = reproducibility.compare_two_dirs(tmp_path / "a", tmp_path / "b")
    assert verdict["reproducible"], verdict


def test_a_recipe_without_peers_builds_alone(factory):
    completed, builds = factory(RECIPE="packages/alone/package.yaml")
    assert completed.returncode == 0, completed.stderr
    assert builds == ["head sees "]
    assert not (factory.artifacts / "peers").exists()


@pytest.mark.parametrize("env", [{"PEERS_FAIL": "1"}, {"DOCKER_FAIL": "gala"}])
def test_a_peer_that_cannot_build_fails_the_cell(factory, env):
    completed, builds = factory(**env)
    assert completed.returncode != 0
    assert not any(line.startswith("head") for line in builds)


def test_verify_installs_the_peers_from_the_local_repository():
    verify = (ROOT / "scripts/verify-package-factory-cell.sh").read_text(encoding="utf-8")
    tideforge_part = verify[verify.index("case ${FORMAT:?} in"):]
    assert tideforge_part.count("cp -t /factory-repo /artifacts/peers/*/*.rpm") == 1
    assert tideforge_part.count('find /artifacts/peers -type f -name "*.deb" -exec cp -t /repo {} +') == 1


def _rpm_peer_copy(script: str) -> str:
    """The commands that copy the rpm peers, as the container runs them."""
    text = (ROOT / "scripts" / script).read_text(encoding="utf-8")
    if script == "add-cell-peer-repo.sh":
        return text
    start = text.index("if [ -d /artifacts/peers ]; then", text.index("case ${FORMAT:?} in"))
    return "set -euo pipefail\n" + text[start:text.index("\n        fi\n", start)] + "\nfi\n"


@pytest.mark.parametrize("script", ["add-cell-peer-repo.sh", "verify-package-factory-cell.sh"])
@pytest.mark.parametrize("built", [True, False])
def test_the_rpm_peer_copy_does_not_call_find(tmp_path, script, built):
    # The openSUSE Tumbleweed image does not have `find`.
    peers, repo, stubs = tmp_path / "peers", tmp_path / "repo", tmp_path / "bin"
    for directory in (peers / "gala", repo, stubs):
        directory.mkdir(parents=True)
    if built:
        (peers / "gala/gala.rpm").touch()
    for name, status in {"find": 127, "zypper": 0, "createrepo_c": 0}.items():
        (stubs / name).write_text(f"#!/bin/sh\nexit {status}\n", encoding="utf-8")
        (stubs / name).chmod(0o755)
    body = _rpm_peer_copy(script)
    for path, local in {
        "/artifacts/peers": peers, "/factory-repo": repo, "peers=/peers": f"peers={peers}",
        "repo=/peer-repo": f"repo={repo}",
    }.items():
        body = body.replace(path, str(local))
    copy = tmp_path / "copy.sh"
    copy.write_text(body, encoding="utf-8")
    shutil.copy(ROOT / "scripts/zypper-refresh-with-retry.sh", tmp_path)
    completed = subprocess.run(
        ["bash", str(copy), "rpm"], capture_output=True, text=True, check=False,
        env={**os.environ, "PATH": f"{stubs}:{os.environ['PATH']}"},
    )
    # A declared peer without an .rpm must fail the cell.
    assert (completed.returncode == 0) is built, completed.stderr
    assert [path.name for path in repo.iterdir()] == (["gala.rpm"] if built else [])
