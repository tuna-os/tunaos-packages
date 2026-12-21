"""Tideforge publishers read and write a GHCR-routed prefix on GHCR.

The build-chain publisher learned this in #1238: once
workers/wrangler.toml routes a prefix to a GHCR artifact, that artifact
is the repository repo.tunaos.org serves, so the publisher must pull
the existing tree from it and push the next state back there, signed
and verified, instead of rclone to R2 -- otherwise the next publish
updates an origin nobody reads and the served repo silently freezes.

Every package prefix is routed now, so there is no R2 path left: an
unrouted prefix fails closed at the route lookup, before anything is
pulled, built into a tree or pushed.

The RPM mirror prefix and the Gentoo overlay prefix route
independently of their main prefix, so each gets its own route lookup
(failing closed the same way) and its own push.
"""
from __future__ import annotations

import pathlib

import pytest

yaml = pytest.importorskip("yaml")

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"

# workflow -> (pull step, push step)
PUBLISHERS = {
    "publish-tideforge-rpms.yml": (
        "Pull the existing repo from GHCR", "Push the repo to GHCR"),
    "publish-tideforge-debs.yml": (
        "Pull the existing repo from GHCR", "Push the repo to GHCR"),
    "publish-tideforge-arch.yml": (
        "Pull the existing repository from GHCR", "Push the repository to GHCR"),
    "publish-tideforge-gentoo.yml": (
        "Pull the existing binhost from GHCR", "Push the binhost to GHCR"),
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
    """One writer at a time: a GHCR push replaces the whole artifact, so
    the destination matches the source (#124)."""
    spec = _spec(workflow)
    concurrency = spec.get("concurrency") or spec["jobs"]["publish"]["concurrency"]
    assert concurrency["group"] == "publish-rpms"
    assert concurrency["cancel-in-progress"] is False


@pytest.mark.parametrize("workflow", PUBLISHERS)
def test_the_publish_job_can_push_and_sign(workflow):
    permissions = _spec(workflow)["jobs"]["publish"]["permissions"]
    assert permissions["packages"] == "write"
    assert permissions["id-token"] == "write"


@pytest.mark.parametrize("workflow,names", PUBLISHERS.items())
def test_a_prefix_is_read_and_written_only_on_ghcr(workflow, names):
    pull, push = names
    steps = _steps(workflow)
    where = _step(steps, "Find where this prefix is served")
    assert where["id"] == "where"
    assert "ghcr_repo_mirror.py route" in where["run"]
    # No route is an error, not a fallback.
    assert "is not in GHCR_ROUTES" in where["run"]
    assert "exit 1" in where["run"]
    assert names_of(steps).index("Find where this prefix is served") < names_of(steps).index(pull)
    # The one reader and the one writer always run; there is no other origin.
    assert "if" not in _step(steps, pull)
    assert "if" not in _step(steps, push)
    for step in steps:
        text = str(step)
        assert "rclone" not in text and "r2:" not in text, (workflow, step.get("name"))
    # The pull is fail-closed (no `|| true` seed) and the push is signed
    # and verified file by file, like the build-chain publisher (#1238).
    assert "ghcr_repo_mirror.py pull" in _step(steps, pull)["run"]
    assert "|| true" not in _step(steps, pull)["run"]
    push_run = _step(steps, push)["run"]
    assert "ghcr_repo_mirror.py push" in push_run
    assert "cosign sign" in push_run
    assert "ghcr_repo_mirror.py verify" in push_run


def names_of(steps: list[dict]) -> list[str]:
    return [step.get("name") for step in steps]


def test_the_rpm_mirror_routes_independently():
    steps = _steps("publish-tideforge-rpms.yml")
    where = _step(steps, "Find where this prefix is served")["run"]
    assert "ghcr_mirror" in where
    assert where.count("is not in GHCR_ROUTES") == 2, "the mirror must fail closed too"
    assert "Sync up the mirror" not in names_of(steps)
    assert _step(steps, "Push the mirror to GHCR").get("if") == \
        "steps.where.outputs.ghcr_mirror != ''"


def test_the_gentoo_overlay_routes_independently():
    steps = _steps("publish-tideforge-gentoo.yml")
    where = _step(steps, "Find where this prefix is served")["run"]
    assert "ghcr_overlay" in where and "$OVERLAY_SRC" in where
    assert "is not in GHCR_ROUTES" in where
    assert "Sync up the overlay" not in names_of(steps)
    push = _step(steps, "Push the overlay to GHCR")
    assert "if" not in push
    assert "--tree overlay-out" in push["run"]
