"""Tideforge publishers read and write a GHCR-routed prefix on GHCR.

The build-chain publisher learned this in #1238: once
workers/wrangler.toml routes a prefix to a GHCR artifact, that artifact
is the repository repo.tunaos.org serves, so the publisher must pull
the existing tree from it and push the next state back there, signed
and verified, instead of rclone to R2 -- otherwise the next publish
updates an origin nobody reads and the served repo silently freezes.
Unrouted prefixes keep the R2 path unchanged.

The RPM mirror prefix and the Gentoo overlay prefix route
independently of their main prefix, so each gets its own route lookup
and its own gated sync-up/push pair.
"""
from __future__ import annotations

import pathlib

import pytest

yaml = pytest.importorskip("yaml")

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"

# workflow -> (sync-down step, pull step, sync-up step, push step)
PUBLISHERS = {
    "publish-tideforge-rpms.yml": (
        "Sync down the existing repo", "Pull the existing repo from GHCR",
        "Sync up", "Push the repo to GHCR"),
    "publish-tideforge-debs.yml": (
        "Sync down the existing repo", "Pull the existing repo from GHCR",
        "Sync up", "Push the repo to GHCR"),
    "publish-tideforge-arch.yml": (
        "Sync down the existing repository",
        "Pull the existing repository from GHCR",
        "Sync up", "Push the repository to GHCR"),
    "publish-tideforge-gentoo.yml": (
        "Sync down the existing binhost", "Pull the existing binhost from GHCR",
        "Sync up", "Push the binhost to GHCR"),
}


def _spec(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def _steps(name: str) -> list[dict]:
    return _spec(name)["jobs"]["publish"]["steps"]


def _step(steps: list[dict], name: str) -> dict:
    for step in steps:
        if step.get("name") == name:
            return step
    raise AssertionError(f"step {name!r} not found; have {[s.get('name') for s in steps]}")


@pytest.mark.parametrize("workflow", PUBLISHERS)
def test_every_publisher_shares_the_publish_lock(workflow):
    """One writer at a time, whichever origin: rclone sync makes the
    destination match the source (#124), and a GHCR push replaces the
    whole artifact the same way."""
    concurrency = _spec(workflow)["concurrency"]
    assert concurrency["group"] == "publish-rpms"
    assert concurrency["cancel-in-progress"] is False


@pytest.mark.parametrize("workflow", PUBLISHERS)
def test_the_publish_job_can_push_and_sign(workflow):
    permissions = _spec(workflow)["jobs"]["publish"]["permissions"]
    assert permissions["packages"] == "write"
    assert permissions["id-token"] == "write"


@pytest.mark.parametrize("workflow,names", PUBLISHERS.items())
def test_a_routed_prefix_never_touches_r2(workflow, names):
    down, pull, up, push = names
    steps = _steps(workflow)
    where = _step(steps, "Find where this prefix is served")
    assert where["id"] == "where"
    assert "ghcr_repo_mirror.py route" in where["run"]
    # Exactly one reader and one writer runs, chosen by the route.
    assert _step(steps, down).get("if") == "steps.where.outputs.ghcr == ''"
    assert _step(steps, pull).get("if") == "steps.where.outputs.ghcr != ''"
    assert _step(steps, up).get("if") == "steps.where.outputs.ghcr == ''"
    assert _step(steps, push).get("if") == "steps.where.outputs.ghcr != ''"
    # The pull is fail-closed (no `|| true` seed) and the push is signed
    # and verified file by file, like the build-chain publisher (#1238).
    assert "ghcr_repo_mirror.py pull" in _step(steps, pull)["run"]
    assert "|| true" not in _step(steps, pull)["run"]
    push_run = _step(steps, push)["run"]
    assert "ghcr_repo_mirror.py push" in push_run
    assert "cosign sign" in push_run
    assert "ghcr_repo_mirror.py verify" in push_run


def test_the_rpm_mirror_routes_independently():
    steps = _steps("publish-tideforge-rpms.yml")
    assert "ghcr_mirror" in _step(steps, "Find where this prefix is served")["run"]
    assert _step(steps, "Sync up the mirror").get("if") == \
        "matrix.mirror != '' && steps.where.outputs.ghcr_mirror == ''"
    assert _step(steps, "Push the mirror to GHCR").get("if") == \
        "steps.where.outputs.ghcr_mirror != ''"


def test_the_gentoo_overlay_routes_independently():
    steps = _steps("publish-tideforge-gentoo.yml")
    assert "ghcr_overlay" in _step(steps, "Find where this prefix is served")["run"]
    assert _step(steps, "Sync up the overlay").get("if") == \
        "steps.where.outputs.ghcr_overlay == ''"
    push = _step(steps, "Push the overlay to GHCR")
    assert push.get("if") == "steps.where.outputs.ghcr_overlay != ''"
    assert "--tree overlay-out" in push["run"]
