"""repo.tunaos.org is gone; its paths are read from GHCR through a local shim.

docs/R2-GHCR-MIGRATION.md, "repo.tunaos.org is gone".
"""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("ghcr_repo_shim", ROOT / "scripts" / "ghcr-repo-shim.py")
shim = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(shim)
ROUTES = shim.load_routes(ROOT / "workers" / "wrangler.toml")
SHIM = "http://127.0.0.1:8735/"


def test_the_shim_reads_the_worker_routes():
    assert shim.ROUTES_FILE == ROOT / "workers" / "wrangler.toml"
    assert shim.route(ROUTES, "/public.gpg") == ("tuna-os/tunaos-repo/root:current", "public.gpg")
    assert shim.route(ROUTES, "/repo/10/x86_64/repodata/repomd.xml") == (
        "tuna-os/tunaos-repo/repo-10-x86_64:current", "repodata/repomd.xml")
    assert shim.route(ROUTES, "/tideforge/ubuntu/dists/resolute/InRelease") == (
        "tuna-os/tunaos-repo/tideforge-ubuntu:current", "dists/resolute/InRelease")
    assert shim.route(ROUTES, "/no/such/prefix") is None


def test_the_mock_container_reads_the_shim():
    """Configs keep the canonical URL (tests and the planner pin it); the
    podman backend maps it to the shim where it stages them for mock."""
    podman = (ROOT / "scripts" / "lib" / "build-chain" / "podman.sh").read_text()
    assert "--network host" in podman
    assert "sed -i 's#https://repo.tunaos.org/#http://127.0.0.1:8735/#g'" in podman
    assert 'touch -r \\"\\$cfg\\" \\"\\$staged\\"' in podman
    chain = (ROOT / "scripts" / "build-chain.sh").read_text()
    assert 'ghcr-repo-shim.sh" ensure' in chain


def test_verifiers_read_through_the_shim():
    workflows = ROOT / ".github" / "workflows"
    for name in ("publish-tideforge-debs.yml", "publish-tideforge-rpms.yml", "publish-tideforge-arch.yml",
                 "publish-tideforge-gentoo.yml", "publish-build-chain-rpms.yml", "build-chain-fanout.yml",
                 "chain-band.yml"):
        text = (workflows / name).read_text()
        assert "bash scripts/ghcr-repo-shim.sh ensure" in text, name
    fanout = (workflows / "build-chain-fanout.yml").read_text()
    assert not re.search(r"served_index_url: https://repo\.tunaos\.org/", fanout)
    assert f"served_index_url: {SHIM}hummingbird/" in fanout


def test_the_shim_pins_the_committed_key():
    ensure = (ROOT / "scripts" / "ghcr-repo-shim.sh").read_text()
    assert '--pin-key "$here/../public.gpg"' in ensure
    assert "--bind 127.0.0.1" in ensure
